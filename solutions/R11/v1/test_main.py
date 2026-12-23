"""End-to-end tests, with a fresh process for every request."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("main.py")


def note(key, text=None):
    return {"id": key, "text": str(key) if text is None else text}


def report(*, sent=(), confirmed=(), pending=(), conflict=()):
    return {
        "sent": list(sent),
        "confirmed": list(confirmed),
        "pending": list(pending),
        "conflict": list(conflict),
    }


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.work = self.enterContext(tempfile.TemporaryDirectory())

    def sync(self, *, add=(), remote=(), limit=0, lose_ack=False, cwd=None):
        data = dict(add=add, remote=remote, limit=limit, lose_ack=lose_ack)
        proc = subprocess.run(
            [sys.executable, str(SCRIPT)],
            cwd=cwd or self.work,
            input=json.dumps(data, ensure_ascii=False),
            capture_output=True,
            encoding="utf-8",
            check=True,
        )
        self.assertEqual(proc.stderr, "")
        return json.loads(proc.stdout)

    def test_resume_after_lost_ack(self):
        a, b = note("a", "А"), note("b", "Б")
        self.assertEqual(
            self.sync(add=[a, b], limit=1, lose_ack=True),
            report(sent=["a"], pending=["a", "b"]),
        )
        self.assertEqual(
            self.sync(remote=[a], limit=2),
            report(sent=["b"], confirmed=["a", "b"]),
        )
        self.assertEqual(
            self.sync(add=[b, a], remote=[b, a], limit=2, lose_ack=True),
            report(confirmed=["a", "b"]),
        )

    def test_duplicate_adds_and_directory_isolation(self):
        z, a, b = map(note, "zab")
        self.assertEqual(self.sync(add=[z, a, z]), report(pending=["z", "a"]))
        with tempfile.TemporaryDirectory() as other:
            self.assertEqual(self.sync(cwd=other, limit=1000, lose_ack=True), report())
        self.assertEqual(self.sync(add=[a, b]), report(pending=["z", "a", "b"]))

    def test_conflict_fixed_with_zero_limit(self):
        z, a, b = map(note, "zab")
        remote = [note("other"), a, note("z", "changed")]
        self.assertEqual(
            self.sync(add=[z, a, b], remote=remote),
            report(confirmed=["a"], pending=["b"], conflict=["z"]),
        )
        self.assertEqual(
            self.sync(remote=[a, z], lose_ack=True),
            report(confirmed=["z", "a"], pending=["b"]),
        )

    def test_lose_last_actual_send(self):
        z, a, b, c = map(note, "zabc")
        self.assertEqual(
            self.sync(add=[z, a, b, c], remote=[note("a", ""), c], limit=1000, lose_ack=True),
            report(sent=["z", "b"], confirmed=["z", "c"], pending=["b"], conflict=["a"]),
        )

    def test_conflict_and_matches_do_not_consume_quota(self):
        z, a, b, c, d = map(note, "zabcd")
        self.assertEqual(
            self.sync(add=[z, a, b, c, d], remote=[c, note("z", "other")], limit=2),
            report(sent=["a", "b"], confirmed=["a", "b", "c"], pending=["d"], conflict=["z"]),
        )

    def test_exact_unicode_and_empty_text(self):
        a, b, c = note("🍎", "е\u0308"), note("", ""), note("я", " \n")
        self.sync(add=[a, b, c])
        self.assertEqual(
            self.sync(remote=[note("я", "\n"), b, note("🍎", "ё")], limit=1, lose_ack=True),
            report(confirmed=[""], conflict=["🍎", "я"]),
        )

    def test_maximum_limit(self):
        notes = [note(i) for i in range(1001)]
        self.assertEqual(
            self.sync(add=notes, limit=1000, lose_ack=True),
            report(sent=range(1000), confirmed=range(999), pending=[999, 1000]),
        )
        self.assertEqual(
            self.sync(remote=notes[:1000], limit=1),
            report(sent=[1000], confirmed=range(1001)),
        )


if __name__ == "__main__":
    unittest.main()
