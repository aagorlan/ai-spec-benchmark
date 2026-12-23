"""Integration tests with real process boundaries and isolated company folders."""

import json
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

MAIN = Path(__file__).resolve().with_name("main.py")


def run_cli(directory, request):
    result = subprocess.run(
        [sys.executable, "-B", str(MAIN)], cwd=directory,
        input=json.dumps(request), encoding="utf-8", stdout=subprocess.PIPE, check=True,
    )
    return json.loads(result.stdout)


def row(client, current=0, d1_30=0, d31_60=0, d61_plus=0, advance=0):
    return dict(client=client, current=current, d1_30=d1_30,
                d31_60=d31_60, d61_plus=d61_plus, advance=advance)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(TemporaryDirectory())

    def query(self, day, *ops):
        result = run_cli(self.directory, dict(version=4, as_of=day, ops=ops))
        self.assertEqual(set(result), {"rows", "trace"})
        self.assertEqual(result["trace"], sorted(result["trace"]))
        net = Counter()
        for _, client, delta in result["trace"]:
            net[client] += delta
        self.assertEqual([r["client"] for r in result["rows"]], sorted(net))
        for r in result["rows"]:
            debt = sum(r[k] for k in ("current", "d1_30", "d31_60", "d61_plus"))
            self.assertEqual(net[r["client"]], debt - r["advance"])
        return result

    def test_persistence_and_isolation(self):
        day = "2027-01-02"
        amount = 2 ** 80 + 13
        i = dict(op="invoice", id="I", client="A", date=day, due=day, amount=amount)
        empty = dict(rows=[], trace=[])
        self.assertEqual(self.query("2027-01-01", i, i), empty)
        expected = dict(rows=[row("A", current=amount)], trace=[["I", "A", amount]])
        self.assertEqual(self.query(day), expected)
        with TemporaryDirectory() as other:
            self.assertEqual(run_cli(other, dict(version=4, as_of=day, ops=[])), empty)
        legacy = dict(as_of=day, invoices=[], payments=[])
        self.assertEqual(run_cli(self.directory, legacy), [])
        self.assertEqual(run_cli(self.directory, legacy | dict(known_at=day, history=[])), [])
        self.assertEqual(self.query(day, i), expected)

    def test_order_and_leap_close(self):
        day = "2028-02-28"
        a = dict(op="invoice", id="A", client="X", amount=10, date=day, due=day)
        b = a | dict(id="B")
        old = self.query(day, a, dict(op="close", through=day),
                         dict(op="close", through="2028-02-27"), b, a)
        self.assertEqual(old, dict(rows=[row("X", current=10)], trace=[["A", "X", 10]]))
        leap = self.query("2028-02-29", dict(op="close", through="2028-02-29"), b)
        self.assertEqual(leap["rows"], [row("X", d1_30=20)])
        undo = dict(op="reverse", id="U", ref="A", date=day, amount=10)
        self.assertEqual(self.query("2028-02-29", undo), leap)
        self.assertEqual(self.query("2028-03-01")["rows"], [row("X", d1_30=10)])
        self.assertEqual(self.query(day), old)

    def test_reserved_for_recipient_and_reallocation(self):
        day = "2027-01-01"
        target = "2027-02-01"
        old = dict(op="invoice", id="I", client="A", date=day, due=day, amount=100)
        pay = {"op": "pay", "id": "P", "client": "B", "for": "A", "date": day,
               "amount": 130, "invoice_id": "J"}
        bill = old | dict(id="J", amount=80, date=target, due=target)
        self.assertEqual(self.query(day, old, pay, bill), dict(
            rows=[row("A", current=100, advance=130)], trace=[["I", "A", 100], ["P", "A", -130]]))
        self.assertEqual(self.query(target)["rows"], [row("A", d31_60=50)])
        change = dict(op="reverse", ref="P", date="2027-02-02", id="X", amount=90)
        self.assertEqual(self.query(change["date"], change)["rows"], [row("A", d31_60=100, d1_30=40)])
        cancel = dict(op="reverse", ref="J", date="2027-02-03", id="Y", amount=80)
        self.assertEqual(self.query(cancel["date"], cancel), dict(
            rows=[row("A", d31_60=60)],
            trace=[["I", "A", 100], ["J", "A", 80], ["P", "A", -130],
                   ["X", "A", 90], ["Y", "A", -80]]))
        self.assertEqual(self.query(target)["rows"], [row("A", d31_60=50)])

    def test_offset_and_reversals(self):
        day = "2027-02-02"
        invoice = dict(op="invoice", id="I", client="A", amount=15, date=day, due=day)
        chain = dict(op="offset", id="Z", clients=["C", "A", "B"], amount=10, date=day)
        self.assertEqual(self.query(day, invoice, chain, chain)["rows"],
                         [row("A", current=5), row("B", advance=10), row("C", advance=10)])
        r = dict(op="reverse", id="R", ref="Z", amount=3, date="2027-02-03")
        self.assertEqual(self.query(r["date"], r, r), dict(
            rows=[row("A", d1_30=8), row("B", advance=7), row("C", advance=7)],
            trace=[["I", "A", 15], ["R", "A", 3], ["R", "B", 3], ["R", "C", 3],
                   ["Z", "A", -10], ["Z", "B", -10], ["Z", "C", -10]]))
        rest = r | dict(id="S", amount=7, date="2027-02-04")
        self.assertEqual(self.query(rest["date"], rest, r)["rows"],
                         [row("A", d1_30=15), row("B"), row("C")])

    def test_zero_rows_and_staged_reversals(self):
        day = "2027-05-01"
        pay = dict(op="pay", id="Z", client="A", date=day, amount=10)
        invoice = dict(op="invoice", id="I", client="B", amount=5, date=day, due=day)
        remove = dict(op="reverse", id="R", date=day, ref="I", amount=5)
        first = dict(op="reverse", id="1", ref="Z", amount=3, date="2027-05-02")
        last = first | dict(id="2", amount=7, date="2027-05-03")
        self.assertEqual(self.query(day, invoice, pay, remove, last, first)["rows"],
                         [row("A", advance=10), row("B")])
        self.assertEqual(self.query(first["date"])["rows"], [row("A", advance=7), row("B")])
        self.assertEqual(self.query(last["date"])["rows"], [row("A"), row("B")])

    def test_example(self):
        invoice = dict(id="I", op="invoice", client="A", due="2027-01-10",
                       date="2027-01-01", amount=100)
        pay = {"id": "P", "op": "pay", "client": "B", "for": "A",
               "date": "2027-01-05", "amount": 40}
        close = dict(op="close", through="2027-01-31")
        self.assertEqual(self.query(close["through"], invoice, pay, close), dict(
            rows=[row("A", d1_30=60)], trace=[["I", "A", 100], ["P", "A", -40]]))


if __name__ == "__main__":
    unittest.main()
