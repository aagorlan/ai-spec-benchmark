import unittest

from main import report


class AgingTests(unittest.TestCase):
    def test_calendar_boundaries_in_leap_year(self):
        dates = ["2024-03-02", "2024-03-01", "2024-02-29", "2024-01-31",
                 "2024-01-30", "2024-01-01", "2023-12-31"]
        invoices = [
            dict(id=str(i), client="A", issued="2023-12-01", due=due, amount=2**i)
            for i, due in enumerate(dates)
        ]
        self.assertEqual(report("2024-03-01", invoices, []), [
            dict(client="A", current=3, d1_30=12, d31_60=48, d61_plus=64, advance=0)
        ])

    def test_only_issued_invoices_count(self):
        invoices = [
            dict(id="1", client="A", issued="2027-01-01", due="2027-04-01", amount=8),
            dict(id="2", client="B", issued="2027-01-02", due="2027-01-02", amount=9),
        ]
        self.assertEqual(report("2027-01-01", invoices, []), [
            dict(client="A", current=8, d1_30=0, d31_60=0, d61_plus=0, advance=0)
        ])
