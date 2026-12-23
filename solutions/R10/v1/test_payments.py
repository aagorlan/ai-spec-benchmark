import unittest

from main import report


def bill(number, due, amount):
    return dict(id=number, client="A", issued="2027-01-01", due=due, amount=amount)


def payment(number, day, amount):
    return dict(id=number, client="A", date=day, amount=amount)


class PaymentTests(unittest.TestCase):
    def test_example(self):
        rows = report("2027-02-01", [bill("I", "2027-01-15", 800)],
                      [payment("P", "2027-01-17", 300)])
        self.assertEqual(rows, [
            dict(client="A", current=0, d1_30=500, d31_60=0, d61_plus=0, advance=0)
        ])

    def test_prepayment_spent_in_due_order(self):
        invoices = [bill("A", "2027-03-01", 100), bill("B", "2027-01-01", 100)]
        payments = [payment("1", "2026-12-01", 80), payment("2", "2026-12-02", 40)]
        self.assertEqual(report("2027-02-01", invoices, payments), [
            dict(client="A", current=80, d1_30=0, d31_60=0, d61_plus=0, advance=0)
        ])

    def test_payment_cutoff_and_overpayment(self):
        payments = [payment("1", "2027-02-02", 10), payment("2", "2027-02-01", 150)]
        self.assertEqual(report("2027-02-01", [bill("I", "2027-01-01", 100)], payments), [
            dict(client="A", current=0, d1_30=0, d31_60=0, d61_plus=0, advance=50)
        ])

    def test_large_amounts_and_equal_due_dates(self):
        total = 10**30
        invoices = [bill("Z", "2027-01-01", 1), bill("A", "2027-01-01", total)]
        rows = report("2027-04-01", invoices, [payment("P", "2027-04-01", total)])
        self.assertEqual(rows[0]["d61_plus"], 1)
        self.assertIs(type(rows[0]["d61_plus"]), int)
