import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from main import report


class ReportTests(unittest.TestCase):
    def run_cli(self, invoices, payments):
        request = dict(as_of="2027-02-01", invoices=invoices, payments=payments)
        with tempfile.TemporaryDirectory() as workdir:
            process = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("main.py").resolve())],
                input=json.dumps(request), encoding="utf-8", cwd=workdir,
                check=True, capture_output=True,
            )
            self.assertEqual(process.stderr, "")
            self.assertEqual(list(Path(workdir).iterdir()), [])
            return json.loads(process.stdout)

    def test_empty_and_future_only(self):
        self.assertEqual(self.run_cli([], []), [])
        future = dict(id="1", client="Y", date="2027-02-02", amount=8)
        self.assertEqual(self.run_cli([], [future]), [])

    def test_copies_across_kinds_and_settled_accounts(self):
        bill = dict(id="1", client="A", issued="2027-01-01", due="2027-01-05", amount=10)
        a = dict(id="1", client="A", date="2027-02-01", amount=10)
        b = dict(id="2", client="B", date="2027-02-01", amount=9)
        expected = [
            dict(client="A", current=0, d1_30=0, d31_60=0, d61_plus=0, advance=0),
            dict(client="B", current=0, d1_30=0, d31_60=0, d61_plus=0, advance=9),
        ]
        self.assertEqual(self.run_cli([bill, bill], [b, a, b]), expected)
        self.assertEqual(self.run_cli([bill], [a, b, a]), expected)

    def test_ascii_order_and_isolation(self):
        invoices = [dict(id="I", client="a", issued="2027-01-01",
                         due="2027-02-01", amount=5)]
        payments = [dict(id=c, client=c, date="2027-02-01", amount=10)
                    for c in ("2", "A", "10")]
        rows = self.run_cli(invoices, payments)
        self.assertEqual([r["client"] for r in rows], ["10", "2", "A", "a"])
        self.assertEqual([r["advance"] for r in rows], [10, 10, 10, 0])
        self.assertEqual(rows[-1]["current"], 5)

    def test_balances_under_permutations_and_copies(self):
        rng = random.Random(123)
        clients = ["A", "B", "C", "D"]
        for _ in range(100):
            invoices = [dict(id=str(i), client=rng.choice(clients), issued="2026-01-01",
                             due=rng.choice(["2026-02-01", "2026-12-31", "2027-01-11",
                                             "2027-02-02"]), amount=rng.randint(1, 1000))
                        for i in range(20)]
            payments = [dict(id=str(i), client=rng.choice(clients), date="2027-02-01",
                             amount=rng.randint(1, 1000)) for i in range(20)]
            rows = report("2027-02-01", invoices, payments)
            for row in rows:
                client = row["client"]
                debt = sum(row[k] for k in ("current", "d1_30", "d31_60", "d61_plus"))
                billed = sum(i["amount"] for i in invoices if i["client"] == client)
                paid = sum(p["amount"] for p in payments if p["client"] == client)
                self.assertEqual(debt, max(0, billed - paid))
                self.assertEqual(row["advance"], max(0, paid - billed))
            invoices.extend(invoices[:5])
            payments.extend(payments[-3:])
            rng.shuffle(invoices)
            rng.shuffle(payments)
            self.assertEqual(report("2027-02-01", invoices, payments), rows)
