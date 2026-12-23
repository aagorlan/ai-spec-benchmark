import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from main import report


AS_OF = "2024-03-01"


def invoice(key, client, due, amount, issued="2023-01-01"):
    return dict(id=key, client=client, issued=issued, due=due, amount=amount)


def payment(key, client, amount, date=AS_OF):
    return dict(id=key, client=client, date=date, amount=amount)


def row(client, current=0, d1_30=0, d31_60=0, d61_plus=0, advance=0):
    return dict(client=client, current=current, d1_30=d1_30, d31_60=d31_60,
                d61_plus=d61_plus, advance=advance)


class ReportTests(unittest.TestCase):
    def test_example_from_empty_directory(self):
        data = {
            "as_of": "2027-02-01",
            "invoices": [invoice("I", "A", "2027-01-15", 800, "2027-01-01")],
            "payments": [payment("P", "A", 300, "2027-01-17")],
        }
        with tempfile.TemporaryDirectory() as cwd:
            proc = subprocess.run(
                [sys.executable, Path(__file__).resolve().with_name("main.py")],
                cwd=cwd, input=json.dumps(data), text=True, capture_output=True,
                check=True, timeout=5,
            )
        self.assertEqual(json.loads(proc.stdout), [row("A", d1_30=500)])

    def test_empty_and_future_only(self):
        self.assertEqual(report(AS_OF, [], []), [])
        self.assertEqual(report(
            AS_OF, [invoice("1", "A", "2024-03-02", 1, "2024-03-02")],
            [payment("1", "B", 2, "2024-03-02")],
        ), [])

    def test_calendar_boundaries(self):
        dates = ["2024-03-02", AS_OF, "2024-02-29", "2024-01-31",
                 "2024-01-30", "2024-01-01", "2023-12-31"]
        bills = [invoice(str(i), "A", due, 1 << i) for i, due in enumerate(dates)]
        self.assertEqual(report(AS_OF, bills, []), [
            row("A", current=3, d1_30=12, d31_60=48, d61_plus=64)
        ])

    def test_advance_pays_earliest_due_first(self):
        bills = [
            invoice("a", "C", "2024-04-01", 100, AS_OF),
            invoice("b", "C", "2024-02-29", 200),
            invoice("d", "C", "2023-12-31", 400, "2023-12-30"),
            invoice("c", "C", "2024-02-29", 300),
        ]
        payments = [payment("p", "C", 250), payment("q", "C", 330, "2022-01-01"),
                    payment("r", "C", 500, "2024-03-02")]
        self.assertEqual(report(AS_OF, bills, payments), [row("C", current=100, d1_30=320)])

    def test_duplicates_and_shared_id(self):
        bill = invoice("same", "x", AS_OF, 90, AS_OF)
        paid = payment("same", "x", 50)
        self.assertEqual(report(AS_OF, [bill, bill.copy()], [paid, paid.copy()]),
                         [row("x", current=40)])

    def test_client_isolation_ascii_order_and_zero_balance(self):
        large = 10**50
        bills = [invoice("1", "A", "2024-04-30", large, AS_OF),
                 invoice("2", "10", AS_OF, 17), invoice("3", "a", AS_OF, 35)]
        payments = [payment("3", "a", 35), payment("1", "A", large + 1, "2022-04-01"),
                    payment("2", "2", large + 3)]
        self.assertEqual(report(AS_OF, bills, payments), [
            row("10", current=17), row("2", advance=large + 3),
            row("A", advance=1), row("a"),
        ])


if __name__ == "__main__":
    unittest.main()
