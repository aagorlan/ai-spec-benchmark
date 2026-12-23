import json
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

    def test_empty(self):
        data = {"as_of": AS_OF, "invoices": [], "payments": []}
        self.assertEqual(self.run_report(data), [])
