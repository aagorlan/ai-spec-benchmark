import unittest
from copy import deepcopy

from main import report
from test_main import AS_OF, invoice, payment, row


EARLY = "2024-02-29"
LATE = "2024-03-02"


def change(key, kind, doc, fields, effective=AS_OF, registered=AS_OF):
    return dict(id=key, kind=kind, doc=doc, set=fields,
                effective=effective, registered=registered)


class HistoryTests(unittest.TestCase):
    def test_empty_history_and_independent_document_cutoffs(self):
        old = invoice("old", "A", EARLY, 100) | dict(registered=EARLY)
        target = invoice("I", "A", AS_OF, 30) | dict(registered=LATE)
        future = invoice("f", "B", LATE, 50, LATE) | dict(registered=LATE)
        paid = payment("I", "A", 45, invoice_id="I", registered=AS_OF)
        bills = [target, old, target.copy(), future]
        payments = [payment("late", "C", 10, registered=LATE), paid, paid.copy(),
                    payment("future", "D", 10, LATE, registered=LATE)]
        self.assertEqual(report(AS_OF, bills, payments, EARLY, []),
                         [row("A", d1_30=100)])
        self.assertEqual(report(AS_OF, bills, payments, AS_OF, []),
                         [row("A", d1_30=100, advance=45)])
        self.assertEqual(report(AS_OF, bills, payments, LATE, []),
                         [row("A", d1_30=85), row("C", advance=10)])

    def test_field_order_duplicates_and_separate_id_spaces(self):
        bills = [invoice("x", "A", AS_OF, 100) | dict(registered=EARLY)]
        payments = [payment("x", "A", 5, registered=AS_OF)]
        changes = [
            change("x", "payment", "x", {"amount": 7}),
            change("z", "invoice", "x", {"amount": 20, "due": EARLY}, effective=EARLY,
                   registered=LATE),
            change("a", "invoice", "x", {"amount": 40}),
            change("B", "invoice", "x", {"amount": 30}),
            change("y", "invoice", "x", {"amount": 25}, registered=EARLY),
            change("next", "invoice", "x", {"amount": 70}, effective=LATE,
                   registered=LATE),
        ]
        changes.append(changes[1].copy())
        for history in (changes, changes[::-1]):
            self.assertEqual(report(AS_OF, bills, payments, LATE, history),
                             [row("A", d1_30=33)])
            self.assertEqual(report(AS_OF, bills, payments, AS_OF, history),
                             [row("A", current=33)])

    def test_undo_uses_both_cutoffs_and_reveals_earlier_values(self):
        bills = [invoice("a", "A", EARLY, 100) | dict(registered=EARLY)]
        undo = dict(id="u", undo="second", registered=LATE, effective=AS_OF)
        history = [
            undo, undo.copy(),
            change("second", "invoice", "a", {"amount": 70, "due": LATE},
                   effective=EARLY),
            change("first", "invoice", "a", {"amount": 50}, effective=EARLY,
                   registered=EARLY),
            change("other", "payment", "p", {"amount": 20}, effective=EARLY),
        ]
        payments = [payment("p", "A", 10, EARLY, registered=EARLY)]
        self.assertEqual(report(AS_OF, bills, payments, AS_OF, history),
                         [row("A", current=50)])
        self.assertEqual(report(EARLY, bills, payments, LATE, history),
                         [row("A", current=50)])
        self.assertEqual(report(AS_OF, bills, payments, LATE, history),
                         [row("A", d1_30=30)])

    def test_rebuild_after_retarget_cancellation_and_nulls(self):
        bills = [invoice("old", "A", EARLY, 80) | dict(registered=EARLY),
                 invoice("new", "A", AS_OF, 60) | dict(registered=AS_OF)]
        payments = [payment("p", "A", 75, registered=AS_OF, cancelled_on=AS_OF)]
        history = [
            change("1", "payment", "p", {"invoice_id": "new", "cancelled_on": None},
                   registered=LATE),
            change("2", "payment", "p", {"invoice_id": None}, registered="2024-03-03"),
            change("3", "payment", "p", {"cancelled_on": LATE}, registered="2024-03-04"),
            change("4", "payment", "p", {"cancelled_on": AS_OF}, registered="2024-03-05"),
        ]
        original = deepcopy((bills, payments, history))
        for known_at, expected in [
            (LATE, row("A", d1_30=65)),
            ("2024-03-03", row("A", d1_30=5, current=60)),
            ("2024-03-04", row("A", d1_30=5, current=60)),
            ("2024-03-05", row("A", d1_30=80, current=60)),
            (AS_OF, row("A", d1_30=80, current=60)),
        ]:
            with self.subTest(known_at=known_at):
                self.assertEqual(report(AS_OF, bills, payments, known_at, history), [expected])
        self.assertEqual((bills, payments, history), original)

    def test_corrected_due_changes_order_and_age(self):
        bills = [invoice("a", "A", AS_OF, 100) | dict(registered=EARLY),
                 invoice("b", "A", EARLY, 90) | dict(registered=EARLY)]
        payments = [payment("p", "A", 70, registered=AS_OF)]
        history = [change("c", "invoice", "a", {"due": "2023-12-31"})]
        self.assertEqual(report(AS_OF, bills, payments, AS_OF, history),
                         [row("A", d61_plus=30, d1_30=90)])


if __name__ == "__main__":
    unittest.main()
