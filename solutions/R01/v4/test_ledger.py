"""Проверки версии 4 между независимыми запусками программы."""

import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from test_main import row


def bill(key, client, amount, day, due):
    return dict(id=key, op="invoice", client=client, date=day, due=due, amount=amount)


def reverse(key, ref, amount, day):
    return dict(id=key, op="reverse", ref=ref, date=day, amount=amount)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.cwd = self.enterContext(tempfile.TemporaryDirectory())

    def request(self, data, cwd=None):
        proc = subprocess.run(
            [sys.executable, Path(__file__).resolve().with_name("main.py")],
            cwd=cwd or self.cwd, input=json.dumps(data), encoding="utf-8",
            capture_output=True, check=True,
        )
        return json.loads(proc.stdout)

    def query(self, day, *ops, cwd=None):
        result = self.request(dict(version=4, as_of=day, ops=ops), cwd)
        net = Counter()
        for _, client, delta in result["trace"]:
            net[client] += delta
        self.assertEqual(result["trace"], sorted(result["trace"]))
        self.assertEqual([r["client"] for r in result["rows"]], sorted(net))
        for r in result["rows"]:
            debt = sum(r[b] for b in ("current", "d1_30", "d31_60", "d61_plus"))
            self.assertEqual(debt - r["advance"], net[r["client"]])
        return result

    def test_example_replay_and_directory_isolation(self):
        ops = [
            bill("I", "A", 100, "2027-01-01", "2027-01-10"),
            {"id": "P", "op": "pay", "client": "B", "for": "A", "date": "2027-01-05", "amount": 40},
            dict(op="close", through="2027-01-31"),
        ]
        expected = dict(rows=[row("A", d1_30=60)], trace=[["I", "A", 100], ["P", "A", -40]])
        self.assertEqual(self.query("2027-01-31", *ops), expected)
        self.assertEqual(self.request(dict(as_of="2027-01-31", invoices=[], payments=[])), [])
        with tempfile.TemporaryDirectory() as other:
            self.assertEqual(self.query("2027-01-31", cwd=other), dict(rows=[], trace=[]))
        self.assertEqual(self.query("2027-01-31", *ops), expected)
        self.assertEqual(self.query("2027-02-01"), expected)
        self.assertEqual(self.query("2027-01-04")["rows"], [row("A", current=100)])

    def test_closures_leap_day_multiple_cutoffs_and_late_reversal(self):
        a = bill("a", "A", 10, "2024-02-28", "2024-02-28")
        b = bill("b", "B", 20, "2024-01-01", "2024-01-01")
        close = dict(op="close", through="2024-02-29")
        self.assertEqual(self.query("2024-02-27", a, dict(op="close", through="2024-02-28"),
                                    b, b, close), dict(rows=[], trace=[]))
        r = reverse("r", "a", 10, "2024-02-28")
        feb = self.query("2024-02-29", dict(op="close", through="2024-02-01"), r, a)
        self.assertEqual(feb["rows"], [row("A", d1_30=10), row("B", d31_60=20)])
        self.assertEqual(self.query("2024-03-01", close, r), dict(
            rows=[row("A"), row("B", d31_60=20)],
            trace=[["a", "A", 10], ["b", "B", 20], ["r", "A", -10]],
        ))
        self.assertEqual(self.query("2024-02-28")["rows"], [row("A", current=10)])
        self.assertEqual(self.query("2024-02-29"), feb)

    def test_future_target_and_reallocation_after_reversals(self):
        pay = {"id": "p", "op": "pay", "client": "X", "for": "A", "date": "2027-03-01",
               "invoice_id": "new", "amount": 80}
        old = bill("old", "A", 100, "2027-01-01", "2027-01-01")
        new = bill("new", "A", 60, "2027-03-02", "2027-04-01")
        first = self.query("2027-03-01", pay, old, new)
        self.assertEqual(first["rows"], [row("A", d31_60=100, advance=80)])
        r = reverse("r", "p", 30, "2027-03-03")
        self.assertEqual(self.query("2027-03-02", r)["rows"], [row("A", d31_60=80)])
        self.assertEqual(self.query("2027-03-03", reverse("s", "new", 60, "2027-03-04"))["rows"],
                         [row("A", current=10, d61_plus=100)])
        self.assertEqual(self.query("2027-03-04"), dict(
            rows=[row("A", d61_plus=50)],
            trace=[["new", "A", 60], ["old", "A", 100], ["p", "A", -80],
                   ["r", "A", 30], ["s", "A", -60]],
        ))
        self.assertEqual(self.query("2027-03-05", reverse("t", "p", 50, "2027-03-05"))["rows"],
                         [row("A", d61_plus=100)])
        self.assertEqual(self.query("2027-03-01"), first)

    def test_chain_and_several_reversals(self):
        day = "2027-04-01"
        offset = dict(id="o", op="offset", date=day, clients=["C", "A", "B"], amount=10)
        a = bill("a", "A", 20, day, day)
        b = bill("b", "B", 4, day, day)
        r = reverse("r", "o", 3, day)
        self.assertEqual(self.query(day, offset, r, a, b, offset, r), dict(
            rows=[row("A", current=13), row("B", advance=3), row("C", advance=7)],
            trace=[["a", "A", 20], ["b", "B", 4], ["o", "A", -10], ["o", "B", -10],
                   ["o", "C", -10], ["r", "A", 3], ["r", "B", 3], ["r", "C", 3]],
        ))
        self.assertEqual(self.query("2027-04-02", reverse("s", "o", 7, "2027-04-02"))["rows"],
                         [row("A", d1_30=20), row("B", d1_30=4), row("C")])

    def test_large_payment_fully_reversed(self):
        day = "2027-04-01"
        payment = dict(id="p", op="pay", client="A", amount=10**22, date=day)
        self.assertEqual(self.query(day, payment, reverse("a", "p", 10**22, day)), dict(
            rows=[row("A")], trace=[["a", "A", 10**22], ["p", "A", -(10**22)]],
        ))


if __name__ == "__main__":
    unittest.main()
