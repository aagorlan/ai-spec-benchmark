from copy import deepcopy
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from main import report


START = "2027-01-01"
DAY = "2027-02-01"
NEXT = "2027-02-02"
LATE = "2027-02-10"
BILL = dict(id="I", client="A", issued=START, registered=START, due=START, amount=100)
PAY = dict(id="P", client="A", date=DAY, registered=DAY, amount=30)


def row(**fields):
    return dict(client="A", current=0, d1_30=0, d31_60=0, d61_plus=0, advance=0) | fields


class LegacyTests(unittest.TestCase):
    def test_registration_ignored_without_known_at(self):
        self.assertEqual(report(DAY, [BILL], [dict(PAY, registered=LATE)]),
                         [row(d31_60=70)])


class VisibilityTests(unittest.TestCase):
    def test_reserve_until_target_registered_cli(self):
        target = dict(BILL, id="T", amount=60, issued=DAY, due=NEXT, registered=NEXT)
        payment = dict(PAY, amount=90, invoice_id="T")
        for known, expected in [(DAY, row(current=100, advance=90)), (NEXT, row(current=70))]:
            request = dict(as_of=DAY, known_at=known, history=[],
                           invoices=[dict(BILL, due=DAY), target], payments=[payment])
            with self.subTest(known=known), tempfile.TemporaryDirectory() as workdir:
                process = subprocess.run(
                    [sys.executable, str(Path(__file__).with_name("main.py").resolve())],
                    input=json.dumps(request), encoding="utf-8", cwd=workdir,
                    check=True, capture_output=True,
                )
                self.assertEqual(process.stderr, "")
                self.assertEqual(json.loads(process.stdout), [expected])
                self.assertEqual(list(Path(workdir).iterdir()), [])

    def test_both_cutoffs_for_both_kinds(self):
        invoices = [dict(BILL, issued=DAY, due=DAY, registered=NEXT)]
        payments = [dict(PAY, client="B", registered=NEXT)]
        for as_of, known in [(START, NEXT), (DAY, DAY)]:
            self.assertEqual(report(as_of, invoices, payments, known, []), [])
        self.assertEqual(report(DAY, invoices, payments, NEXT, []),
                         [row(current=100), row(client="B", advance=30)])

    def test_known_at_before_as_of(self):
        self.assertEqual(report(DAY, [BILL], [PAY], START, []), [row(d31_60=100)])


def change(key, kind="invoice", doc="I", *, effective=DAY, registered=DAY, **fields):
    return dict(id=key, kind=kind, doc=doc, registered=registered,
                effective=effective, set=fields)


class CorrectionTests(unittest.TestCase):
    def test_inclusive_dates_and_hidden_documents(self):
        history = [change("c", registered=LATE, amount=130, due=DAY)]
        self.assertEqual(report(DAY, [BILL], [PAY], NEXT, history), [row(d31_60=70)])
        self.assertEqual(report(DAY, [BILL], [PAY], LATE, history), [row(current=100)])
        self.assertEqual(report(START, [BILL], [PAY], LATE, history), [row(current=100)])
        self.assertEqual(report(DAY, [dict(BILL, registered="2027-02-11")], [], LATE,
                                history), [])

    def test_precedence_and_partial_updates(self):
        history = [
            change("2", registered=NEXT, amount=80),
            change("10", registered=NEXT, amount=90),
            change("z", amount=110, due=DAY),
            change("y", effective=START, registered=LATE, amount=120),
        ]
        for order in [history, history[::-1]]:
            self.assertEqual(report(DAY, [BILL], [], LATE, order), [row(current=80)])

    def test_due_change_reorders_debts(self):
        other = dict(BILL, id="B", due="2027-01-15")
        history = [change("c", due=NEXT)]
        self.assertEqual(report(DAY, [BILL, other], [PAY], DAY, history),
                         [row(current=100, d1_30=70)])

    def test_same_id_and_reassignment_then_release(self):
        invoices = [BILL, dict(BILL, id="T", due=DAY, amount=60)]
        payments = [dict(PAY, id="I", invoice_id="I")]
        history = [
            change("I", amount=120),
            change("p", "payment", "I", amount=50, invoice_id="T"),
            change("r", "payment", "I", registered=NEXT, invoice_id=None),
        ]
        self.assertEqual(report(DAY, invoices, payments, DAY, history),
                         [row(current=10, d31_60=120)])
        self.assertEqual(report(DAY, invoices, payments, NEXT, history),
                         [row(current=60, d31_60=70)])

    def test_restored_cancellation_compared_to_as_of(self):
        payments = [dict(PAY, cancelled_on=DAY)]
        history = [
            change("c", "payment", "P", registered=NEXT, cancelled_on=NEXT),
            change("r", "payment", "P", registered=LATE, cancelled_on=None),
        ]
        self.assertEqual(report(DAY, [], payments, NEXT, history), [row(advance=30)])
        self.assertEqual(report(NEXT, [], payments, NEXT, history), [])
        self.assertEqual(report(NEXT, [], payments, LATE, history), [row(advance=30)])


class UndoTests(unittest.TestCase):
    def test_selective_undo_and_independent_requests(self):
        history = [
            dict(id="u", undo="c", registered=LATE, effective=DAY),
            change("c", amount=130, due=DAY),
            change("d", registered=NEXT, amount=90),
        ]
        data = dict(invoices=[dict(BILL)], payments=[], history=history)
        original = deepcopy(data)
        for known, expected in [(NEXT, row(current=90)), (LATE, row(d31_60=90)),
                                (DAY, row(current=130)), (NEXT, row(current=90))]:
            self.assertEqual(report(as_of=DAY, known_at=known, **data), [expected])
            self.assertEqual(data, original)

    def test_undo_reveals_previous_payment_fields_on_effective_day(self):
        history = [
            change("a", "payment", "P", amount=20),
            change("b", "payment", "P", registered=NEXT, amount=50, cancelled_on=DAY),
            dict(id="u", undo="b", registered=LATE, effective=NEXT),
        ]
        self.assertEqual(report(DAY, [], [PAY], LATE, history), [])
        self.assertEqual(report(NEXT, [], [PAY], NEXT, history), [])
        self.assertEqual(report(NEXT, [], [PAY], LATE, history), [row(advance=20)])

    def test_duplicates_and_permutations(self):
        invoices = [BILL, dict(BILL, id="T", amount=20, registered=LATE)]
        payments = [PAY, dict(PAY, id="Q", client="B")]
        history = [
            change("c", "payment", "P", amount=70, invoice_id="T"),
            change("d", "payment", "P", registered=NEXT, invoice_id=None),
            dict(id="u", undo="d", registered=NEXT, effective=START),
            change("e", amount=120),
            change("f", "payment", "Q", amount=10**30),
        ]
        rng = random.Random(23)
        for _ in range(50):
            for records in invoices, payments, history:
                rng.shuffle(records)
            result = report(DAY, invoices * 2, payments * 2, NEXT, history * 2)
            self.assertEqual(result, [row(d31_60=120, advance=70),
                                      row(client="B", advance=10**30)])
