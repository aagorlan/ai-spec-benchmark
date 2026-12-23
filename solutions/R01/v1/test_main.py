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


if __name__ == "__main__":
    unittest.main()
