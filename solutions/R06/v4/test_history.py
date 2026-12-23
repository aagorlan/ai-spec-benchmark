from copy import deepcopy
import unittest

import main
import test_main
from test_main import AS_OF, invoice, payment, row


EARLY = "2024-02-28"
YESTERDAY = "2024-02-29"
LATE = "2024-03-02"


def change(id_, kind, doc, registered=AS_OF, effective=AS_OF, **fields):
    return dict(id=id_, kind=kind, doc=doc, registered=registered,
                effective=effective, set=fields)


class HistoryTests(unittest.TestCase):
    def test_document_cutoffs(self):
        bills = [dict(invoice("I", "A", 100, issued=AS_OF), registered=LATE),
                 dict(invoice("J", "B", 50), registered="2024-03-03"),
                 dict(invoice("K", "C", 80, LATE, LATE), registered=LATE)]
        paid = [dict(payment("P", "A", 5, LATE), registered=LATE),
                dict(payment("Q", "B", 20), registered="2024-03-03")]
        self.assertEqual(main.report(AS_OF, bills, paid, LATE, []),
                         [row("A", current=100)])
        self.assertEqual(main.report(AS_OF, bills, paid, AS_OF, []), [])

    def test_independent_queries_and_correction_cutoffs(self):
        bill = dict(invoice("I", "A", 100), registered=EARLY)
        history = [change("a", "invoice", "I", registered=AS_OF, amount=150),
                   change("b", "invoice", "I", effective=LATE, amount=70)]
        original = deepcopy((bill, history))
        for known, amount in [(LATE, 150), (YESTERDAY, 100), (AS_OF, 150)]:
            self.assertEqual(main.report(AS_OF, [bill], [], known, history),
                             [row("A", current=amount)])
        self.assertEqual(main.report(LATE, [bill], [], AS_OF, history),
                         [row("A", d1_30=70)])
        self.assertEqual((bill, history), original)

    def test_order_and_partial_updates(self):
        bill = dict(invoice("I", "A", 100), registered=EARLY)
        history = [
            change("Z", "invoice", "I", registered=LATE, effective=EARLY, amount=90),
            change("Y", "invoice", "I", registered=YESTERDAY, amount=95),
            change("A", "invoice", "I", amount=120, due=YESTERDAY),
            change("B", "invoice", "I", amount=150),
        ]
        for order in (history, history[::-1]):
            self.assertEqual(main.report(AS_OF, [bill], [], LATE, order + [history[2]]),
                             [row("A", d1_30=150)])

    def test_undo_requires_both_cutoffs_and_leaves_other_changes(self):
        bill = dict(invoice("I", "A", 100), registered=EARLY)
        undo = dict(id="u", undo="c", registered=LATE, effective=AS_OF)
        history = [undo, change("d", "invoice", "I", YESTERDAY, YESTERDAY, amount=170),
                   change("c", "invoice", "I", EARLY, EARLY, amount=110, due=EARLY),
                   undo.copy()]
        self.assertEqual(main.report(AS_OF, [bill], [], AS_OF, history),
                         [row("A", d1_30=170)])
        self.assertEqual(main.report(YESTERDAY, [bill], [], LATE, history),
                         [row("A", d1_30=170)])
        self.assertEqual(main.report(AS_OF, [bill], [], LATE, history),
                         [row("A", current=170)])

    def test_undo_reveals_earlier_value(self):
        bill = dict(invoice("I", "A", 100), registered=EARLY)
        history = [change("a", "invoice", "I", amount=200),
                   change("b", "invoice", "I", amount=300, due=EARLY),
                   dict(id="u", undo="b", registered=LATE, effective=AS_OF)]
        self.assertEqual(main.report(AS_OF, [bill], [], LATE, history),
                         [row("A", current=200)])

    def test_matching_ids_and_copies(self):
        bill = dict(invoice("X", "A", 100), registered=AS_OF)
        paid = dict(payment("X", "A", 5), registered=AS_OF)
        history = [change("X", "invoice", "X", amount=200),
                   change("Y", "payment", "X", amount=60)]
        self.assertEqual(main.report(AS_OF, [bill, bill.copy()], [paid, paid.copy()],
                                     AS_OF, history * 2), [row("A", current=140)])


class SnapshotTests(unittest.TestCase):
    def test_reserve_until_known_then_release_excess(self):
        bills = [dict(invoice("Old", "A", 100, EARLY), registered=EARLY),
                 dict(invoice("New", "A", 80), registered=LATE)]
        paid = [dict(payment("P", "A", 130), invoice_id="New", registered=AS_OF)]
        self.assertEqual(main.report(AS_OF, bills, paid, AS_OF, []),
                         [row("A", d1_30=100, advance=130)])
        self.assertEqual(main.report(AS_OF, bills, paid, LATE, []),
                         [row("A", d1_30=50)])

    def test_invisible_document_cannot_be_created_by_history(self):
        bills = [dict(invoice("New", "A", 80, LATE, LATE), registered=AS_OF)]
        paid = [dict(payment("P", "A", 10), registered=AS_OF),
                dict(payment("Q", "B", 50), registered=LATE)]
        history = [change("a", "payment", "P", invoice_id="New", amount=40),
                   change("b", "invoice", "New", amount=20),
                   change("c", "payment", "Q", amount=80)]
        self.assertEqual(main.report(AS_OF, bills, paid, AS_OF, history),
                         [row("A", advance=40)])
        self.assertEqual(main.report(LATE, bills, paid, LATE, history),
                         [row("A", advance=20), row("B", advance=80)])

    def test_null_restores_payment_and_removes_target_via_cli(self):
        bills = [dict(invoice("Old", "A", 100, EARLY), registered=EARLY),
                 dict(invoice("New", "A", 80, LATE, LATE), registered=LATE)]
        paid = [dict(payment("P", "A", 70), registered=AS_OF,
                     invoice_id="New", cancelled_on=AS_OF)]
        history = [change("a", "payment", "P", invoice_id=None, cancelled_on=None)]
        data = dict(as_of=AS_OF, known_at=LATE, history=history,
                    invoices=bills, payments=paid)
        self.assertEqual(test_main.CommandTests().run_report(data),
                         [row("A", d1_30=30)])

    def test_corrected_cancellation_uses_report_date(self):
        paid = [dict(payment("P", "A", 40, EARLY), registered=EARLY)]
        history = [change("a", "payment", "P", registered=LATE,
                          effective=EARLY, cancelled_on=AS_OF)]
        self.assertEqual(main.report(YESTERDAY, [], paid, LATE, history),
                         [row("A", advance=40)])
        self.assertEqual(main.report(AS_OF, [], paid, LATE, history), [])
        self.assertEqual(main.report(AS_OF, [], paid, AS_OF, history),
                         [row("A", advance=40)])

    def test_reassign_payment_and_reorder_by_changed_due(self):
        bills = [dict(invoice("Old", "A", 100, "2023-12-01"), registered=EARLY),
                 dict(invoice("Mid", "A", 100, "2024-01-30"), registered=EARLY),
                 dict(invoice("New", "A", 100), registered=EARLY)]
        paid = [dict(payment("P", "A", 80), registered=AS_OF, invoice_id="Old"),
                dict(payment("Q", "A", 50), registered=AS_OF)]
        history = [change("a", "payment", "P", invoice_id="New"),
                   change("b", "invoice", "Old", due=YESTERDAY)]
        self.assertEqual(main.report(AS_OF, bills, paid, AS_OF, history),
                         [row("A", current=20, d1_30=100, d31_60=50)])

    def test_fully_paid_after_correction(self):
        bills = [dict(invoice("I", "A", 2**53 + 1), registered=EARLY)]
        paid = [dict(payment("P", "A", 1), registered=AS_OF)]
        history = [change("c", "payment", "P", amount=2**53 + 1)]
        self.assertEqual(main.report(AS_OF, bills, paid, AS_OF, history), [row("A")])

    def test_history_ignored_without_known_at(self):
        bills = [invoice("I", "A", 100)]
        history = [change("c", "invoice", "I", amount=10)]
        self.assertEqual(main.report(AS_OF, bills, [], history=history),
                         [row("A", current=100)])
