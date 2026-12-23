import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_main import row


MAIN = Path(__file__).resolve().with_name("main.py")
JAN = "2024-01-01"
FEB = "2024-02-28"
LEAP = "2024-02-29"
MAR = "2024-03-01"


class LedgerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = directory.name

    def request(self, data):
        proc = subprocess.run([sys.executable, MAIN], cwd=self.cwd, input=json.dumps(data),
                              capture_output=True, text=True, timeout=5, check=True)
        return json.loads(proc.stdout)

    def query(self, as_of, *ops):
        result = self.request(dict(version=4, as_of=as_of, ops=ops))
        self.assertEqual(set(result), {"rows", "trace"})
        self.assertEqual(result["trace"], sorted(result["trace"]))
        totals = {}
        for _, client, delta in result["trace"]:
            totals[client] = totals.get(client, 0) + delta
        self.assertEqual(totals, {
            r["client"]: r["current"] + r["d1_30"] + r["d31_60"] + r["d61_plus"] - r["advance"]
            for r in result["rows"]
        })
        return result

    def test_close_replay_order_and_old_mode(self):
        bill = dict(op="invoice", id="I", date=JAN, due=JAN, client="A", amount=100)
        pay = {"op": "pay", "id": "P", "date": FEB, "client": "B", "for": "A", "amount": 40}
        close = dict(op="close", through=FEB)
        late = dict(bill, id="L", amount=5)
        frozen = self.query(FEB, bill, pay, close, late)
        self.assertEqual(frozen, {"rows": [row("A", d31_60=60)],
                                  "trace": [["I", "A", 100], ["P", "A", -40]]})
        self.assertEqual(self.request(dict(as_of=FEB, invoices=[], payments=[])), [])
        undo = dict(op="reverse", id="R", date=FEB, ref="P", amount=30)
        self.assertEqual(self.query(FEB, dict(close, through=JAN), undo, pay, bill), frozen)
        self.assertEqual(self.query(LEAP, dict(close, through=LEAP), late, undo, undo), {
            "rows": [row("A", d31_60=95)],
            "trace": [["I", "A", 100], ["L", "A", 5], ["P", "A", -40], ["R", "A", 30]]
        })
        self.assertEqual(self.query(FEB), frozen)

    def test_reserve_then_reallocate_after_multiple_reversals(self):
        pay = {"op": "pay", "id": "P", "date": JAN, "client": "B", "for": "A",
               "amount": 70, "invoice_id": "N"}
        old = dict(op="invoice", id="O", client="A", date=JAN, due=JAN, amount=100)
        new = dict(old, id="N", date=FEB, due=MAR, amount=90)
        first = dict(op="reverse", id="1", date=LEAP, ref="N", amount=40)
        second = dict(first, id="2", date=MAR, amount=50)
        self.assertEqual(self.query(JAN, pay, old, new, first, second)["rows"],
                         [row("A", current=100, advance=70)])
        self.assertEqual(self.query(MAR), {
            "rows": [row("A", d31_60=30)],
            "trace": [["1", "A", -40], ["2", "A", -50], ["N", "A", 90],
                      ["O", "A", 100], ["P", "A", -70]]
        })
        self.assertEqual(self.query(FEB)["rows"], [row("A", current=20, d31_60=100)])
        self.assertEqual(self.query(LEAP)["rows"], [row("A", d31_60=80)])

    def test_offset_and_full_reversals(self):
        bill = dict(op="invoice", id="I", client="A", date=JAN, due=JAN, amount=8)
        offset = dict(op="offset", id="O", clients=["C", "A", "B"], date=FEB, amount=10)
        reverse = dict(op="reverse", id="R", ref="O", date=FEB, amount=3)
        self.assertEqual(self.query(FEB, bill, offset, offset, reverse), {
            "rows": [row("A", d31_60=1), row("B", advance=7), row("C", advance=7)],
            "trace": [["I", "A", 8], ["O", "A", -10], ["O", "B", -10], ["O", "C", -10],
                      ["R", "A", 3], ["R", "B", 3], ["R", "C", 3]]
        })
        result = self.query(MAR, dict(reverse, id="S", date=MAR, amount=7),
                            dict(reverse, id="T", date=MAR, ref="I", amount=8))
        self.assertEqual(result["rows"], [row("A"), row("B"), row("C")])

    def test_fully_reversed_reserve_and_large_integers(self):
        big = 10**80
        pay = dict(op="pay", id="P", date=JAN, client="X", amount=big, invoice_id="I")
        bill = dict(op="invoice", id="I", date=MAR, due=MAR, client="X", amount=1)
        undo = dict(op="reverse", id="R", ref="P", date=FEB, amount=big)
        self.assertEqual(self.query(JAN, pay, bill, undo)["rows"], [row("X", advance=big)])
        self.assertEqual(self.query(FEB), {"rows": [row("X")],
                                           "trace": [["P", "X", -big], ["R", "X", big]]})
        self.assertEqual(self.query("2023-12-31"), {"rows": [], "trace": []})


if __name__ == "__main__":
    unittest.main()
