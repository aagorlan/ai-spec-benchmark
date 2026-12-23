import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from main import report


AS_OF = date(2024, 3, 1)


def invoice(client, days, amount, issued="2023-01-01"):
    due = (AS_OF - timedelta(days=days)).isoformat()
    return dict(id=f"I-{client}-{days}", client=client, issued=issued, due=due, amount=amount)


def payment(client, amount, day="2024-03-01"):
    return dict(id=f"P-{client}-{day}", client=client, date=day, amount=amount)


def data(invoices, payments):
    return dict(as_of=AS_OF.isoformat(), invoices=invoices, payments=payments)


def row(client, current=0, d1_30=0, d31_60=0, d61_plus=0, advance=0):
    return dict(client=client, current=current, d1_30=d1_30, d31_60=d31_60,
                d61_plus=d61_plus, advance=advance)


class ReportTests(unittest.TestCase):
    def test_example_from_empty_directory(self):
        example = {
            "as_of": "2027-02-01",
            "invoices": [{"id": "I", "client": "A", "issued": "2027-01-01",
                          "due": "2027-01-15", "amount": 800}],
            "payments": [{"id": "P", "client": "A", "date": "2027-01-17", "amount": 300}],
        }
        with tempfile.TemporaryDirectory() as cwd:
            proc = subprocess.run(
                [sys.executable, Path(__file__).resolve().with_name("main.py")],
                cwd=cwd, input=json.dumps(example), encoding="utf-8",
                capture_output=True, check=True,
            )
        self.assertEqual(json.loads(proc.stdout), [row("A", d1_30=500)])

    def test_empty(self):
        self.assertEqual(report(data([], [])), [])

    def test_boundaries_and_leap_day(self):
        invoices = [invoice("A", days, 2**i)
                    for i, days in enumerate([-1, 0, 1, 30, 31, 60, 61])]
        self.assertEqual(report(data(invoices, [])), [row("A", 3, 12, 48, 64)])

    def test_oldest_first_and_partial_payment(self):
        invoices = [invoice("A", d, 100) for d in [0, 15, 70, 32, 54]]
        payments = [payment("A", 115), payment("A", 42, "2024-02-28")]
        self.assertEqual(report(data(invoices, payments)), [row("A", 100, 100, 143)])

    def test_cutoff_independent_clients_and_order(self):
        invoices = [invoice("a", -5, 250, "2024-03-01"), invoice("B", 2, 60),
                    invoice("C", -2, 80, "2024-03-02"), invoice("A", 32, 50)]
        payments = [payment("A", 50), payment("B", 60, "2024-03-02"),
                    payment("a", 300, "2024-01-31"), payment("0", 10**20),
                    payment("D", 10, "2024-03-02")]
        self.assertEqual(report(data(invoices, payments)), [
            row("0", advance=10**20), row("A"), row("B", d1_30=60), row("a", advance=50)
        ])

    def test_partial_targets_and_surplus_before_oldest_first(self):
        newest = invoice("A", -1, 100)
        recent = invoice("A", 10, 50)
        invoices = [invoice("A", 75, 50), newest, invoice("A", 40, 100), recent]
        payments = [
            dict(payment("A", 40, "2024-02-27"), invoice_id=newest["id"]),
            dict(payment("A", 80, "2024-02-28"), invoice_id=recent["id"]),
            dict(payment("A", 35, "2024-02-29"), invoice_id=newest["id"]),
            payment("A", 40),
        ]
        for bills in (invoices, invoices[::-1]):
            for receipts in (payments, payments[::-1]):
                self.assertEqual(report(data(bills, receipts)), [row("A", current=25, d31_60=80)])

    def test_reserve_then_release_on_issue_date(self):
        future = invoice("A", -10, 60, issued="2024-03-02")
        other = invoice("B", -5, 80, issued="2024-03-04")
        documents = data([invoice("A", 70, 100), future, other], [
            dict(payment("A", 120), invoice_id=future["id"]),
            payment("A", 15, "2024-02-29"),
            dict(payment("B", 50), invoice_id=other["id"]),
            payment("B", 10, "2024-02-28"),
        ])
        self.assertEqual(report(documents), [
            row("A", d61_plus=85, advance=120), row("B", advance=60)
        ])
        documents["as_of"] = "2024-03-02"
        self.assertEqual(report(documents), [row("A", d61_plus=25), row("B", advance=60)])

    def test_cancellation_removes_target_and_its_surplus(self):
        target = invoice("A", 5, 80)
        documents = data([target, invoice("A", 70, 100)], [
            dict(payment("A", 140), invoice_id=target["id"], cancelled_on="2024-03-02"),
            dict(payment("A", 25, "2024-02-29"), invoice_id=target["id"]),
            payment("A", 30, "2024-02-28"),
        ])
        self.assertEqual(report(documents), [row("A", advance=15)])
        documents["as_of"] = "2024-03-02"
        self.assertEqual(report(documents), [row("A", d1_30=55, d61_plus=70)])

    def test_cancelled_and_future_payments_create_no_rows(self):
        future = invoice("B", -10, 20, issued="2024-03-05")
        documents = data([future, invoice("C", 10, 75)], [
            dict(payment("A", 10), cancelled_on="2024-03-01"),
            dict(payment("B", 15, "2024-02-25"), invoice_id=future["id"],
                 cancelled_on="2024-02-28"),
            dict(payment("B", 20, "2024-03-02"), invoice_id=future["id"]),
            dict(payment("C", 25, "2024-02-29"), cancelled_on="2024-03-01"),
        ])
        self.assertEqual(report(documents), [row("C", d1_30=75)])


if __name__ == "__main__":
    unittest.main()
