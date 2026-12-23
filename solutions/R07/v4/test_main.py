"""CLI tests that run every step of a scenario in a fresh process."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import main

MAIN = Path(__file__).resolve().with_name("main.py")


def note(key, text=None):
    return {"id": key, "text": str(key) if text is None else text}


class QueueTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = directory.name

    def step(self, *, add=(), remote=(), limit=10, lose_ack=False,
             sent=(), confirmed=(), pending=(), conflict=()):
        request = dict(add=add, remote=remote, limit=limit, lose_ack=lose_ack)
        result = subprocess.run(
            [sys.executable, MAIN],
            cwd=self.cwd,
            input=json.dumps(request, ensure_ascii=False),
            capture_output=True,
            encoding="utf-8",
            timeout=5,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "sent": list(sent),
            "confirmed": list(confirmed),
            "pending": list(pending),
            "conflict": list(conflict),
        })

    def test_interrupted_save_preserves_previous_queue(self):
        self.step(add=[note("a")], limit=0, pending=["a"])
        state = Path(self.cwd) / main.STATE
        with patch.object(main, "STATE", state), patch("os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                main.save_notes({"b": main.Note("b", "b")})
        self.assertEqual(list(state.parent.iterdir()), [state])
        self.step(sent=["a"], confirmed=["a"])

    def test_example_and_replay(self):
        a, b = note("a", "А"), note("b", "Б")
        self.step(add=[a, b], limit=1, lose_ack=True, sent=["a"], pending=["a", "b"])
        self.step(remote=[a], limit=2, sent=["b"], confirmed=["a", "b"])
        self.step(remote=[a, b])
        self.step(add=[a, b])

    def test_retry_missing_ack_fifo(self):
        a, b, c, d = map(note, "abcd")
        self.step(add=[b, a, c], limit=2, lose_ack=True,
                  sent=["b", "a"], confirmed=["b"], pending=["a", "c"])
        self.step(add=[d, a], limit=1, lose_ack=True,
                  sent=["a"], pending=["a", "c", "d"])
        self.step(sent=["a", "c", "d"], confirmed=["a", "c", "d"])

    def test_reconcile_at_zero_limit(self):
        a, b, c = map(note, "abc")
        self.step(add=[a, b, c], limit=0, pending=["a", "b", "c"])
        self.step(remote=[note("unknown"), c, a], limit=0, lose_ack=True,
                  confirmed=["a", "c"], pending=["b"])
        self.step(remote=[b], lose_ack=True, confirmed=["b"])

    def test_conflicts_and_matches_do_not_consume_limit(self):
        a, b, c, d, e = map(note, "abcde")
        changed = note("a", "edited")
        self.step(add=[a, b, c, d, e], remote=[d, changed, c], limit=1,
                  sent=["b"], confirmed=["c", "d", "b"], pending=["e"], conflict=["a"])
        self.step(remote=[changed], sent=["e"], confirmed=["e"], conflict=["a"])
        self.step(remote=[a], confirmed=["a"])

    def test_remote_change_after_ack_loss(self):
        a = note("id", "строка\n🦉")
        self.step(add=[a, a], lose_ack=True, sent=["id"], pending=["id"])
        self.step(remote=[note("id", "строка\n🦉 ")], conflict=["id"])
        self.step(remote=[a, a], confirmed=["id"])

    def test_local_duplicates(self):
        a, b, c = map(note, "abc")
        self.step(add=[a, a, b], limit=0, pending=["a", "b"])
        self.step(add=[note("b", "other"), a, c, c], conflict=["b"],
                  sent=["a", "c"], confirmed=["a", "c"])
        self.step(remote=[b], conflict=["b"])

    def test_delivery_id_cannot_be_reused(self):
        self.step(add=[note("a")], sent=["a"], confirmed=["a"])
        self.step(add=[note("a", "other")], conflict=["a"])

    def test_divergent_remote_duplicates(self):
        a = note("a")
        self.step(add=[a], remote=[a, note("a", "")], conflict=["a"])
        self.step(sent=["a"], confirmed=["a"])

    def test_empty_and_independent_directories(self):
        self.step(lose_ack=True)
        self.step(add=[note("a")], limit=0, pending=["a"])
        original = self.cwd
        with tempfile.TemporaryDirectory() as self.cwd:
            self.step()
            self.step(add=[note("a")], sent=["a"], confirmed=["a"])
        self.cwd = original
        self.step(sent=["a"], confirmed=["a"])

    def test_distinct_id_types_and_exact_text(self):
        self.step(add=[note(1, ""), note("1", "é")], limit=0, pending=[1, "1"])
        self.step(remote=[note(1, ""), note("1", "e\u0301")],
                  confirmed=[1], conflict=["1"])


if __name__ == "__main__":
    unittest.main()
