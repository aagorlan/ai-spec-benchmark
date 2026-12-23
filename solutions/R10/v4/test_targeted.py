import random
import unittest

from main import report


DAY = "2027-02-01"
OLD = dict(id="old", client="A", issued="2027-01-01", due="2027-01-01", amount=100)
CURRENT = dict(id="new", client="A", issued=DAY, due="2027-03-01", amount=80)


def payment(number, amount, **fields):
    return dict(id=number, client="A", date=DAY, amount=amount) | fields


def row(**fields):
    return dict(client="A", current=0, d1_30=0, d31_60=0, d61_plus=0, advance=0) | fields


class TargetTests(unittest.TestCase):
    def test_partial_targets_before_free_money(self):
        payments = [
            payment("free", 10),
            payment("new", 20, invoice_id="new"),
            payment("extra", 30, invoice_id="new"),
            payment("future", 500, date="2027-02-02", invoice_id="old"),
        ]
        self.assertEqual(report(DAY, [OLD, CURRENT], payments),
                         [row(current=30, d31_60=90)])

    def test_multiple_payments_to_one_target(self):
        for amount, expected in [(110, row(d31_60=70)), (180, row()), (200, row(advance=20))]:
            with self.subTest(amount=amount):
                payments = [payment("a", 80, invoice_id="new"),
                            payment("b", amount - 80, invoice_id="new")]
                self.assertEqual(report(DAY, [CURRENT, OLD], payments), [expected])

    def test_late_invoice_surplus_is_available_for_oldest_debt(self):
        middle = dict(OLD, id="middle", due="2027-01-31")
        payments = [payment("a", 150, invoice_id="new"),
                    payment("b", 50, invoice_id="old")]
        self.assertEqual(report(DAY, [OLD, middle, CURRENT], payments), [row(d1_30=80)])


FUTURE = dict(CURRENT, id="future", issued="2027-02-02", amount=60)


class ReserveTests(unittest.TestCase):
    def test_full_reserve_until_issue_then_release_surplus(self):
        payments = [payment("a", 70, invoice_id="future"),
                    payment("b", 20, invoice_id="future")]
        self.assertEqual(report(DAY, [FUTURE, OLD], payments), [row(d31_60=100, advance=90)])
        self.assertEqual(report("2027-02-02", [FUTURE, OLD], payments), [row(d31_60=70)])

    def test_reserve_alone_and_with_free_advance(self):
        payments = [payment("a", 90, invoice_id="future")]
        self.assertEqual(report(DAY, [FUTURE], payments), [row(advance=90)])
        payments.append(payment("b", 20))
        self.assertEqual(report(DAY, [FUTURE], payments), [row(advance=110)])


class CancellationTests(unittest.TestCase):
    def test_only_payment_disappears_on_cancellation(self):
        payments = [payment("a", 50, cancelled_on="2027-02-02")]
        self.assertEqual(report(DAY, [], payments), [row(advance=50)])
        self.assertEqual(report("2027-02-02", [], payments), [])
        self.assertEqual(report("2027-02-03", [], payments), [])

    def test_same_day_cancellation_of_reserve(self):
        payments = [payment("a", 90, invoice_id="future", cancelled_on=DAY)]
        self.assertEqual(report(DAY, [FUTURE], payments), [])
        self.assertEqual(report("2027-02-02", [FUTURE], payments), [row(current=60)])

    def test_cancellation_reallocates_free_money(self):
        invoices = [OLD, dict(CURRENT, amount=100)]
        payments = [payment("a", 100),
                    payment("b", 130, invoice_id="old", cancelled_on="2027-02-02")]
        self.assertEqual(report(DAY, invoices, payments), [row(advance=30)])
        self.assertEqual(report("2027-02-02", invoices, payments), [row(current=100)])
        self.assertEqual(report(DAY, invoices, payments), [row(advance=30)])


class MixedTests(unittest.TestCase):
    def test_client_balances_under_permutations_and_copies(self):
        invoices = [OLD, CURRENT, FUTURE, dict(OLD, id="B1", client="B")]
        payments = [
            payment("new", 40, invoice_id="new"),
            payment("P", 25),
            payment("Q", 90, invoice_id="future"),
            payment("R", 500, invoice_id="old", cancelled_on=DAY),
            payment("S", 130, invoice_id="B1", client="B", cancelled_on="2027-02-02"),
            payment("T", 10, client="C", cancelled_on=DAY),
        ]
        expected = [row(current=40, d31_60=75, advance=90), row(client="B", advance=30)]
        rng = random.Random(42)
        for _ in range(50):
            rng.shuffle(invoices)
            rng.shuffle(payments)
            actual = report(DAY, invoices + invoices[:2], payments + payments[:3])
            self.assertEqual(actual, expected)
            for result, net in zip(actual, [180 - (40 + 25 + 90), 100 - 130]):
                debt = sum(result[k] for k in ("current", "d1_30", "d31_60", "d61_plus"))
                self.assertEqual(debt - result["advance"], net)
