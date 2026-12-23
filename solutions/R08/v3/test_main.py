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


def payment(key, client, amount, date=AS_OF, **fields):
    return dict(id=key, client=client, date=date, amount=amount, **fields)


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


class PaymentRulesTests(unittest.TestCase):
    def test_partial_payments_target_later_due_date_and_ignore_copies(self):
        target = invoice("new", "A", AS_OF, 90)
        bills = [target, invoice("old", "A", "2023-12-31", 100), target.copy()]
        partial = payment("new", "A", 35, invoice_id="new")
        payments = [payment("free", "A", 45), partial, partial.copy(),
                    payment("other", "A", 25, invoice_id="new"),
                    payment("later", "A", 15, "2024-03-02", invoice_id="new")]
        expected = [row("A", current=30, d61_plus=55)]
        self.assertEqual(report(AS_OF, bills, payments), expected)
        self.assertEqual(report(AS_OF, bills[::-1], payments[::-1]), expected)

    def test_excess_from_later_invoice_covers_oldest_debt_first(self):
        bills = [invoice("old", "A", "2023-12-31", 100),
                 invoice("mid", "A", "2024-02-29", 70),
                 invoice("new", "A", AS_OF, 60)]
        payments = [payment("free", "A", 10),
                    payment("first", "A", 50, invoice_id="new"),
                    payment("second", "A", 35, invoice_id="new")]
        self.assertEqual(report(AS_OF, bills, payments), [row("A", d61_plus=65, d1_30=70)])

    def test_reservation_released_on_issue_date_then_payment_cancelled(self):
        bills = [invoice("old", "A", "2024-02-29", 100),
                 invoice("new", "A", "2024-04-01", 60, "2024-03-02")]
        payments = [payment("free", "A", 20),
                    payment("p", "A", 90, invoice_id="new", cancelled_on="2024-03-03")]
        self.assertEqual(report(AS_OF, bills, payments), [row("A", d1_30=80, advance=90)])
        self.assertEqual(report("2024-03-02", bills, payments), [row("A", d1_30=50)])
        self.assertEqual(report("2024-03-03", bills, payments), [row("A", current=60, d1_30=80)])

    def test_reserve_and_free_balance_are_both_in_advance(self):
        bills = [invoice("a", "A", "2024-04-01", 1, "2024-03-02"),
                 invoice("b", "B", "2024-04-01", 3, "2024-03-02"),
                 invoice("issued", "B", AS_OF, 10),
                 invoice("unpaid", "C", AS_OF, 50)]
        payments = [payment("p", "A", 50, invoice_id="a"),
                    payment("q", "B", 25, invoice_id="b"),
                    payment("r", "B", 15, invoice_id="issued")]
        self.assertEqual(report(AS_OF, bills, payments), [
            row("A", advance=50), row("B", advance=30), row("C", current=50)
        ])

    def test_cancellation_redirects_free_money_to_reopened_debt(self):
        bills = [invoice("old", "A", "2023-12-31", 100),
                 invoice("new", "A", "2024-04-01", 60)]
        payments = [payment("free", "A", 60),
                    payment("p", "A", 100, invoice_id="old", cancelled_on="2024-03-02")]
        self.assertEqual(report(AS_OF, bills, payments), [row("A")])
        self.assertEqual(report("2024-03-02", bills, payments),
                         [row("A", current=60, d61_plus=40)])

    def test_cancelled_documents_do_not_create_rows_or_reduce_debt(self):
        bills = [invoice("later", "A", "2024-04-01", 100, "2024-03-03"),
                 invoice("now", "C", AS_OF, 10)]
        payments = [payment("p", "A", 50, invoice_id="later", cancelled_on=AS_OF),
                    payment("q", "B", 20, "2024-01-01", cancelled_on="2024-02-29"),
                    payment("r", "C", 10, "2024-01-01", cancelled_on=AS_OF),
                    payment("s", "D", 25, cancelled_on="2024-03-02")]
        self.assertEqual(report(AS_OF, bills, payments), [row("C", current=10), row("D", advance=25)])


if __name__ == "__main__":
    unittest.main()
