import json
from itertools import permutations
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import main


AS_OF = "2024-03-01"


def invoice(id_, client, amount, due=AS_OF, issued="2023-01-01"):
    return dict(id=id_, client=client, amount=amount, due=due, issued=issued)


def payment(id_, client, amount, date=AS_OF):
    return dict(id=id_, client=client, amount=amount, date=date)


class DocumentTests(unittest.TestCase):
    def test_inclusive_cutoff_and_distinct_id_spaces(self):
        bill = invoice("X", "A", 800, issued=AS_OF)
        paid = payment("X", "A", 300)
        tomorrow = "2024-03-02"
        bills = [bill, invoice("Y", "A", 200, tomorrow, tomorrow), bill.copy()]
        payments = [paid, payment("Z", "A", 100, tomorrow), paid.copy()]
        self.assertEqual(list(main.eligible(bills, "issued", AS_OF)), [bill])
        self.assertEqual(list(main.eligible(payments, "date", AS_OF)), [paid])
        self.assertEqual(main.report(AS_OF, bills, payments), [row("A", current=500)])


def row(client, current=0, d1_30=0, d31_60=0, d61_plus=0, advance=0):
    return dict(client=client, current=current, d1_30=d1_30, d31_60=d31_60,
                d61_plus=d61_plus, advance=advance)


class ReportTests(unittest.TestCase):
    def test_calendar_boundaries_over_leap_day(self):
        dates = ["2024-03-02", "2024-03-01", "2024-02-29", "2024-01-31",
                 "2024-01-30", "2024-01-01", "2023-12-31"]
        bills = [invoice(d, "A", 1, d) for d in dates]
        self.assertEqual(main.report(AS_OF, bills, []), [row("A", 2, 2, 2, 1)])

    def test_advance_pays_earliest_due_first(self):
        bills = [invoice("B", "X", 50, "2024-02-29"),
                 invoice("A", "X", 30, "2024-02-29"),
                 invoice("Z", "X", 100, "2023-12-31", "2023-12-01")]
        payments = [payment("P", "X", 45, "2022-10-01"),
                    payment("Q", "X", 75, "2022-09-01")]
        for order in (bills, bills[::-1]):
            self.assertEqual(main.report(AS_OF, order, payments), [row("X", d1_30=60)])

    def test_clients_are_independent(self):
        bills = [invoice("B1", "B", 70), invoice("A1", "A", 30)]
        payments = [payment("P", "A", 100)]
        self.assertEqual(main.report(AS_OF, bills, payments),
                         [row("A", advance=70), row("B", current=70)])

    def test_paid_in_full_payment_only_and_future_only(self):
        bills = [invoice("A1", "A", 42),
                 invoice("C1", "C", 70, "2025-01-01", "2025-01-01")]
        payments = [payment("P", "b", 45), payment("Q", "A", 42),
                    payment("R", "C", 1, "2024-03-02")]
        self.assertEqual(main.report(AS_OF, bills, payments),
                         [row("A"), row("b", advance=45)])

    def test_large_amounts(self):
        bills = [invoice("I", "A", 2**53 + 1)]
        payments = [payment("P", "A", 2**53)]
        self.assertEqual(main.report(AS_OF, bills, payments), [row("A", current=1)])


class CommandTests(unittest.TestCase):
    def run_report(self, data):
        script = Path(main.__file__).resolve()
        with tempfile.TemporaryDirectory() as workdir:
            result = subprocess.run(
                [sys.executable, str(script)], cwd=workdir,
                input=json.dumps(data), capture_output=True, check=True,
                encoding="utf-8",
            )
            self.assertEqual(result.stderr, "")
            return json.loads(result.stdout)

    def test_example(self):
        data = {
            "as_of": "2027-02-01",
            "invoices": [invoice("I", "A", 800, "2027-01-15", "2027-01-01")],
            "payments": [payment("P", "A", 300, "2027-01-17")],
        }
        self.assertEqual(self.run_report(data), [row("A", d1_30=500)])

    def test_reserved_and_free_advance(self):
        tomorrow = "2024-03-02"
        data = {
            "as_of": AS_OF,
            "invoices": [invoice("I", "A", 20, tomorrow, tomorrow),
                         invoice("J", "B", 50)],
            "payments": [dict(payment("Q", "B", 50), invoice_id="J", cancelled_on=AS_OF),
                         dict(payment("P", "A", 25), invoice_id="I"),
                         payment("R", "A", 10)],
        }
        self.assertEqual(self.run_report(data),
                         [row("A", advance=35), row("B", current=50)])

    def test_empty(self):
        data = {"as_of": AS_OF, "invoices": [], "payments": []}
        self.assertEqual(self.run_report(data), [])


class CancellationTests(unittest.TestCase):
    def test_only_payment_before_on_and_after_cancellation(self):
        paid = dict(payment("P", "A", 50), cancelled_on="2024-03-02")
        payments = [paid, paid.copy()]
        self.assertEqual(main.report("2024-03-02", [], payments), [])
        self.assertEqual(main.report("2024-03-03", [], payments), [])
        self.assertEqual(main.report(AS_OF, [], payments), [row("A", advance=50)])

    def test_same_day_cancellation_keeps_only_invoiced_client(self):
        payments = [dict(payment("P", "A", 80), cancelled_on=AS_OF),
                    dict(payment("Q", "B", 50), cancelled_on=AS_OF)]
        bills = [invoice("I", "B", 50)]
        self.assertEqual(main.report(AS_OF, bills, payments), [row("B", current=50)])


class TargetedPaymentTests(unittest.TestCase):
    def test_partial_payments_and_copies_in_any_order(self):
        bills = [invoice("Old", "A", 100, "2023-12-01"),
                 invoice("New", "A", 100)]
        first = dict(payment("New", "A", 30), invoice_id="New")
        payments = [first, dict(payment("P", "A", 20), invoice_id="New"),
                    payment("Q", "A", 40)]
        for invoice_order in permutations(bills):
            for payment_order in permutations(payments):
                result = main.report(AS_OF, [*invoice_order, bills[1].copy()],
                                     [*payment_order, first.copy()])
                self.assertEqual(result, [row("A", current=50, d61_plus=60)])

    def test_reserve_until_issue_then_release_excess(self):
        tomorrow = "2024-03-02"
        bills = [invoice("Old", "A", 100, "2023-12-01"),
                 invoice("New", "A", 80, tomorrow, tomorrow)]
        payments = [dict(payment("P", "A", 70), invoice_id="New"),
                    dict(payment("Q", "A", 60), invoice_id="New")]
        self.assertEqual(main.report(AS_OF, bills, payments),
                         [row("A", d61_plus=100, advance=130)])
        self.assertEqual(main.report(tomorrow, bills, payments),
                         [row("A", d61_plus=50)])

    def test_cancel_target_and_reallocate_free_money(self):
        tomorrow = "2024-03-02"
        bills = [invoice("Old", "A", 100, "2023-12-01"),
                 invoice("New", "A", 100, tomorrow)]
        paid = dict(payment("P", "A", 120), invoice_id="Old", cancelled_on=tomorrow)
        payments = [paid, payment("Q", "A", 40)]
        self.assertEqual(main.report(AS_OF, bills, payments), [row("A", current=40)])
        self.assertEqual(main.report(tomorrow, bills, payments),
                         [row("A", current=100, d61_plus=60)])

    def test_cancel_reserve_before_issue(self):
        issue = "2024-03-03"
        bills = [invoice("I", "A", 100, issue, issue)]
        payments = [dict(payment("P", "A", 50), invoice_id="I",
                         cancelled_on="2024-03-02")]
        self.assertEqual(main.report(AS_OF, bills, payments), [row("A", advance=50)])
        self.assertEqual(main.report("2024-03-02", bills, payments), [])
        self.assertEqual(main.report(issue, bills, payments), [row("A", current=100)])

    def test_multiple_targets_excess_pays_oldest_first(self):
        bills = [invoice("Old", "A", 80, "2023-12-01"),
                 invoice("Mid", "A", 70, "2024-01-15"),
                 invoice("New", "A", 50)]
        payments = [dict(payment("P", "A", 130), invoice_id="New"),
                    dict(payment("Q", "A", 20), invoice_id="Mid"),
                    payment("R", "A", 15)]
        self.assertEqual(main.report(AS_OF, bills, payments), [row("A", d31_60=35)])
