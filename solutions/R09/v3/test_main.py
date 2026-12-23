"""End-to-end tests, with a fresh process for every request."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


MAIN = Path(__file__).resolve().with_name("main.py")


def note(key, text):
    return {"id": key, "text": text}


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.cwd = self.enterContext(tempfile.TemporaryDirectory())

    def sync(self, add=(), remote=(), limit=10, lose_ack=False, *, cwd=None):
        request = dict(add=add, remote=remote, limit=limit, lose_ack=lose_ack)
        result = subprocess.run(
            [sys.executable, MAIN],
            cwd=cwd or self.cwd,
            input=json.dumps(request, ensure_ascii=False),
            encoding="utf-8",
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_resume(self):
        a, b = note("a", "А"), note("b", "Б")
        self.assertEqual(
            self.sync([a, b], limit=1, lose_ack=True),
            dict(sent=["a"], confirmed=[], pending=["a", "b"], conflict=[]),
        )
        self.assertEqual(
            self.sync(remote=[a], limit=2),
            dict(sent=["b"], confirmed=["a", "b"], pending=[], conflict=[]),
        )

    def test_batch(self):
        batch = [note(key, key) for key in "cab"]
        self.assertEqual(
            self.sync(batch, limit=2, lose_ack=True),
            dict(sent=["c", "a"], confirmed=["c"], pending=["a", "b"], conflict=[]),
        )
        self.assertEqual(
            self.sync(remote=batch[1::-1], limit=0, lose_ack=True),
            dict(sent=[], confirmed=["c", "a"], pending=["b"], conflict=[]),
        )

    def test_conflict_and_repair(self):
        a, b, c = note("a", "А"), note("b", "Б"), note("c", "В")
        remote = [note("x", "foreign"), b, note("a", "А ")]
        self.assertEqual(
            self.sync([a, b, c], remote, limit=1),
            dict(sent=["c"], confirmed=["b", "c"], pending=[], conflict=["a"]),
        )
        self.assertEqual(
            self.sync(remote=[c, b, a], limit=0, lose_ack=True),
            dict(sent=[], confirmed=["a", "b", "c"], pending=[], conflict=[]),
        )

    def test_zero_limit_and_empty_text(self):
        a, b, c = note("я💡", ""), note("Б", " "), note("a", "a\nb")
        self.assertEqual(
            self.sync([a, b, c], [note("Б", ""), a], limit=0),
            dict(sent=[], confirmed=["я💡"], pending=["a"], conflict=["Б"]),
        )

    def test_last_actual_send(self):
        local = [note(key, key) for key in "bacyz"]
        remote = [note("z", "Z"), local[1], note("c", "C")]
        self.assertEqual(
            self.sync(local, remote, limit=10, lose_ack=True),
            dict(sent=["b", "y"], confirmed=["b", "a"], pending=["y"], conflict=["c", "z"]),
        )

    def test_foreign_only(self):
        self.assertEqual(
            self.sync(remote=[note("other", "x")], lose_ack=True),
            dict(sent=[], confirmed=[], pending=[], conflict=[]),
        )

    def test_duplicates_and_order(self):
        z, a, b = note("z", "z"), note("a", "a"), note("b", "b")
        self.assertEqual(
            self.sync([z, a, z], limit=0),
            dict(sent=[], confirmed=[], pending=["z", "a"], conflict=[]),
        )
        self.assertEqual(
            self.sync([a, b], limit=1),
            dict(sent=["z"], confirmed=["z"], pending=["a", "b"], conflict=[]),
        )
        self.assertEqual(
            self.sync([a, b, z, z], remote=[z]),
            dict(sent=["a", "b"], confirmed=["z", "a", "b"], pending=[], conflict=[]),
        )

    def test_isolated_directories(self):
        self.sync([note(7, "x"), note("7", "y")], limit=0)
        with tempfile.TemporaryDirectory() as other:
            self.assertEqual(
                self.sync(cwd=other),
                dict(sent=[], confirmed=[], pending=[], conflict=[]),
            )
        self.assertEqual(
            self.sync(remote=[note("7", "y")]),
            dict(sent=[7], confirmed=[7, "7"], pending=[], conflict=[]),
        )

    def test_maximum_limit(self):
        ids = [str(n) for n in range(1001)]
        batch = [note(key, "") for key in ids]
        self.assertEqual(
            self.sync(batch, limit=1000),
            dict(sent=ids[:1000], confirmed=ids[:1000], pending=["1000"], conflict=[]),
        )
        self.assertEqual(
            self.sync(remote=batch[:1000], limit=1000),
            dict(sent=["1000"], confirmed=ids, pending=[], conflict=[]),
        )

    def test_repeat_does_not_rewrite_state(self):
        a = note("a", "текст")
        self.sync([a])
        state = Path(self.cwd) / ".notes.json"
        os.utime(state, (1, 1))
        self.assertEqual(
            self.sync([a], remote=[a], lose_ack=True),
            dict(sent=[], confirmed=["a"], pending=[], conflict=[]),
        )
        self.assertEqual(state.stat().st_mtime, 1)


if __name__ == "__main__":
    unittest.main()
