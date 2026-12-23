"""End-to-end tests, each request in a fresh Python process."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from collections import defaultdict


def row(client, current=0, d1_30=0, d31_60=0, d61_plus=0, advance=0):
    return dict(client=client, current=current, d1_30=d1_30,
                d31_60=d31_60, d61_plus=d61_plus, advance=advance)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        company = tempfile.TemporaryDirectory()
        self.addCleanup(company.cleanup)
        self.directory = company.name

    def request(self, data, directory=None):
        output = subprocess.run(
            [sys.executable, Path(__file__).resolve().with_name("main.py")],
            cwd=directory or self.directory, input=json.dumps(data),
            encoding="utf-8", capture_output=True,
        )
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual(output.stderr, "")
        return json.loads(output.stdout)

    def query(self, day, *ops, directory=None):
        result = self.request(dict(version=4, as_of=day, ops=ops), directory)
        self.assertEqual(set(result), {"rows", "trace"})
        self.assertEqual(result["trace"], sorted(result["trace"]))
        changes = defaultdict(int)
        for _, client, delta in result["trace"]:
            changes[client] += delta
        self.assertEqual([r["client"] for r in result["rows"]], sorted(changes))
        for r in result["rows"]:
            debt = sum(r[k] for k in ("current", "d1_30", "d31_60", "d61_plus"))
            self.assertEqual(debt - r["advance"], changes[r["client"]])
        return result

    def test_closed_example_and_replay(self):
        invoice = dict(id="I", op="invoice", client="A", due="2027-01-10",
                       date="2027-01-01", amount=100)
        pay = {"id": "P", "op": "pay", "for": "A", "client": "B",
               "date": "2027-01-05", "amount": 40}
        close = dict(op="close", through="2027-01-31")
        january = dict(rows=[row("A", d1_30=60)], trace=[["I", "A", 100], ["P", "A", -40]])
        self.assertEqual(self.query("2027-01-31", invoice, pay, close, pay), january)
        late = dict(id="L", op="pay", client="A", date="2027-01-31", amount=20)
        earlier = dict(op="close", through="2027-01-10")
        self.assertEqual(self.query("2027-01-31", earlier, invoice, pay, late), january)
        self.assertEqual(self.query("2027-02-01", late)["rows"], [row("A", d1_30=40)])
        self.assertEqual(self.query("2027-01-31"), january)
        self.assertEqual(self.request(dict(as_of="2027-02-01", invoices=[], payments=[])), [])
        with tempfile.TemporaryDirectory() as other:
            self.assertEqual(self.query("2027-02-01", directory=other), dict(rows=[], trace=[]))

    def test_order_and_original_due(self):
        first = dict(id="1", op="invoice", date="2027-12-30", due="2027-12-30",
                     amount=2**70, client="X")
        second = dict(first, id="2", amount=1)
        result = self.query("2027-12-31", dict(op="close", through="2027-12-31"),
                            first, dict(op="close", through="2028-02-28"), second)
        self.assertEqual(result, dict(rows=[], trace=[]))
        self.assertEqual(self.query("2028-01-01")["rows"], [row("X", d1_30=2**70)])
        self.assertEqual(self.query("2028-02-28")["rows"], [row("X", d31_60=2**70)])
        self.assertEqual(self.query("2028-02-29")["rows"], [row("X", d61_plus=2**70 + 1)])

    def test_reserved_cross_payment(self):
        old = dict(id="old", op="invoice", date="2027-01-01", due="2027-01-01",
                   client="A", amount=70)
        pay = {"id": "p", "op": "pay", "for": "A", "client": "B",
               "date": "2027-01-01", "amount": 50, "invoice_id": "new"}
        close = dict(op="close", through="2027-01-31")
        new = dict(old, id="new", amount=30, due="2027-03-10")
        result = self.query("2027-01-31", pay, old, close, new)
        self.assertEqual(result["rows"], [row("A", d1_30=70, advance=50)])
        self.assertEqual(self.query("2027-02-01")["rows"], [row("A", d31_60=50)])

    def test_offset_chain(self):
        act = dict(id="o", op="offset", clients=["C", "A", "B"],
                   amount=10, date="2027-01-01")
        bill = dict(id="i", op="invoice", due="2027-01-01", date="2027-01-01",
                    amount=14, client="C")
        result = self.query("2027-01-01", act, act, bill)
        self.assertEqual(result["rows"], [row("A", advance=10), row("B", advance=10),
                                          row("C", current=4)])
        self.assertEqual(result["trace"], [["i", "C", 14], ["o", "A", -10],
                                           ["o", "B", -10], ["o", "C", -10]])

    def test_partial_and_full_offset_reversal(self):
        act = dict(id="z", op="offset", clients=["C", "A", "B"],
                   amount=10, date="2027-01-01")
        first = dict(id="10", op="reverse", ref="z", amount=3, date="2027-01-02")
        final = dict(first, id="2", amount=7)
        close = dict(op="close", through="2027-01-02")
        original = self.query("2027-01-01", act, first, close, first, final)
        self.assertEqual(original["rows"], [row(c, advance=10) for c in "ABC"])
        current = self.query("2027-01-03", final)
        self.assertEqual(current["rows"], [row(c) for c in "ABC"])
        self.assertEqual(current["trace"], [[key, c, change]
                                            for key, change in [("10", 3), ("2", 7), ("z", -10)]
                                            for c in "ABC"])
        self.assertEqual(self.query("2027-01-02")["rows"], [row(c, advance=7) for c in "ABC"])

    def test_reverse_target_and_payment(self):
        old = dict(id="old", op="invoice", date="2027-01-01", due="2027-01-01",
                   client="A", amount=70)
        new = dict(old, id="target", amount=50, due="2027-04-01")
        pay = {"id": "p", "op": "pay", "for": "A", "client": "B",
               "date": "2027-01-01", "amount": 50, "invoice_id": "target"}
        remove = dict(id="r", op="reverse", ref="target", amount=50, date="2027-02-02")
        refund = dict(remove, id="s", ref="p", date="2027-02-03")
        self.assertEqual(self.query("2027-02-02", old, pay, new, remove, refund)["rows"],
                         [row("A", d31_60=20)])
        before = self.query("2027-02-01")
        self.assertEqual(before["rows"], [row("A", d31_60=70)])
        after = self.query("2027-02-03")
        self.assertEqual(after["rows"], before["rows"])
        self.assertEqual(after["trace"], [["old", "A", 70], ["p", "A", -50],
                                          ["r", "A", -50], ["s", "A", 50],
                                          ["target", "A", 50]])

    def test_zero_invoice_and_payment(self):
        bill = dict(id="i", op="invoice", date="2027-01-01", due="2027-01-01",
                    client="A", amount=3)
        pay = dict(id="p", op="pay", client="B", amount=3, date="2027-01-01")
        reverse = dict(id="r", op="reverse", ref="i", amount=3, date="2027-01-01")
        result = self.query("2027-01-01", bill, pay, reverse, dict(reverse, id="s", ref="p"))
        self.assertEqual(result["rows"], [row("A"), row("B")])
