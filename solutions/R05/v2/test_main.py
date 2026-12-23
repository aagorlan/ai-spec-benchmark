import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PROGRAM = Path(__file__).resolve().with_name("main.py")


def note(key, text):
    return {"id": key, "text": text}


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory())

    def step(self, *, add=(), remote=(), limit=0, lose_ack=False,
             sent=(), confirmed=(), pending=(), conflict=()):
        request = dict(add=add, remote=remote, limit=limit, lose_ack=lose_ack)
        process = subprocess.run(
            [sys.executable, PROGRAM],
            cwd=self.directory,
            input=json.dumps(request, ensure_ascii=False),
            encoding="utf-8",
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(json.loads(process.stdout), {
            "sent": list(sent),
            "confirmed": list(confirmed),
            "pending": list(pending),
            "conflict": list(conflict),
        })

    def test_example_and_duplicates(self):
        a, b = note("a", "А"), note("b", "Б")
        self.step(add=[a, b], limit=1, lose_ack=True, sent="a", pending="ab")
        self.step(remote=[a], limit=2, sent="b", confirmed="ab")
        self.step(add=[b, a, b], remote=[b, a], limit=1, lose_ack=True,
                  confirmed="ab")

    def test_conflict_recovery_and_registration_order(self):
        z, b, y, a, c = [note(k, k) for k in "zbyac"]
        other_b, other_a = note("b", "B"), note("a", "a ")
        remote = [other_a, y, other_b, note("x", "foreign")]
        self.step(add=[z, b, z, y, a, c], remote=remote, lose_ack=True,
                  confirmed="y", conflict="ba", pending="zc")
        self.step(add=[c, b], remote=remote, limit=2,
                  sent="zc", confirmed="zyc", conflict="ba")
        self.step(remote=[c, z, a, b, y], confirmed="zbyac")

    def test_last_actual_send_and_zero_limit(self):
        z, a, c = [note(k, "") for k in "zac"]
        self.step(add=[z, a, c], limit=1000, lose_ack=True,
                  sent="zac", confirmed="za", pending="c")
        self.step(remote=[a, z, c], lose_ack=True, confirmed="zac")

    def test_empty_and_unicode(self):
        self.step(remote=[note("x", "")], limit=10, lose_ack=True)
        a = note("🚀", "é")
        b = note("x", "строка\nвторая")
        self.step(add=[a, b], remote=[note("🚀", "e\u0301"), b],
                  limit=1, conflict=["🚀"], confirmed=["x"])
        self.step(remote=[b, a], confirmed=["🚀", "x"])

    def test_limit_boundary_and_typed_ids(self):
        data = [note(i, str(i)) for i in range(1000)] + [note("0", "end")]
        self.step(add=data, limit=1000, lose_ack=True, sent=range(1000),
                  confirmed=range(999), pending=[999, "0"])
        self.step(remote=data[:1000], limit=1, sent=["0"],
                  confirmed=[*range(1000), "0"])


if __name__ == "__main__":
    unittest.main()
