"""Multi-process scenarios using the same on-disk queue across calls."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import main


def add(key, text):
    return dict(op="add", id=key, text=text)


def edit(key, text):
    return dict(op="edit", id=key, text=text)


def delete(key):
    return dict(op="delete", id=key)


def resolve(key, use):
    return dict(op="resolve", id=key, use=use)


def row(key, text, rev):
    return dict(id=key, text=text, rev=rev)


def removal(key, rev):
    return dict(id=key, deleted=True, rev=rev)


class VersionTwoTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)

    def invoke(self, request):
        result = subprocess.run(
            [sys.executable, "-B", Path(main.__file__).resolve()],
            cwd=self.cwd,
            input=json.dumps(request, ensure_ascii=False),
            capture_output=True,
            encoding="utf-8",
            timeout=5,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def step(self, ops=(), remote=(), limit=10, lose_ack=False, *,
             sent=(), confirmed=(), pending=(), conflict=(), deleted=()):
        result = self.invoke(dict(version=2, ops=ops, remote=remote, limit=limit,
                                  lose_ack=lose_ack))
        self.assertEqual(result, dict(sent=list(sent), confirmed=list(confirmed),
                                      pending=list(pending), conflict=list(conflict),
                                      deleted=list(deleted)))

    def test_create_edit_cancel_and_protect_deleted_id(self):
        a = row("a", "Б", 1)
        self.step([add("a", "А"), edit("a", "Б")], sent=[a], confirmed=["a"])
        self.step([add("z", "z"), add("z", "ignored"), delete("z"),
                   add("z", "again"), add("a", "ignored"), add("b", "")],
                  [a], limit=0, confirmed=["a"], pending=["b"], deleted=["z"])
        b = row("b", "🦉\n", 1)
        self.step([edit("b", "b"), edit("b", b["text"]), add("z", "again")],
                  [a], sent=[b], confirmed=["a", "b"], deleted=["z"])

    def test_reconcile_every_id_before_spending_limit(self):
        a, b = row("a", "server", 12), row("b", "b", 9)
        self.step([add(k, k) for k in "zabx"], [b, a, row("other", "", 4)], limit=0,
                  confirmed=["b"], pending=["z", "x"], conflict=["a"])
        z = row("z", "z", 1)
        self.step(remote=[a, b], limit=1, sent=[z], confirmed=["z", "b"],
                  pending=["x"], conflict=["a"])
        newer = row("a", "a", 16)
        self.step(remote=[b, newer, z], limit=0, lose_ack=True,
                  confirmed=["z", "a", "b"], pending=["x"])

    def test_adopt_clean_changes_then_compare_revisions(self):
        first = row("a", "А", 1)
        self.step([add("a", "А")], sent=[first], confirmed=["a"])
        changed = row("a", "Б", 8)
        self.step(remote=[changed], limit=0, confirmed=["a"])
        self.step([edit("a", "В")], [changed], limit=0, pending=["a"])
        self.step(remote=[row("a", "Б", 10)], conflict=["a"])
        converged = row("a", "В", 11)
        self.step(remote=[converged], limit=0, confirmed=["a"])
        self.step([edit("a", "")], [converged], sent=[row("a", "", 12)], confirmed=["a"])

    def test_resolution_uses_current_version_and_can_conflict_again(self):
        self.step([add("a", "ours"), add("b", "b")],
                  [row("a", "A", 2), row("b", "B", 3)], conflict=["a", "b"])
        a, b = row("a", "A2", 4), row("b", "B2", 5)
        self.step([resolve("a", "local"), resolve("b", "remote")],
                  [a, b], limit=0, pending=["a"], confirmed=["b"])
        a = row("a", "A3", 7)
        b_new = row("b", "mine", 6)
        self.step([edit("b", "mine")], [b, a], sent=[b_new], confirmed=["b"], conflict=["a"])
        self.step([resolve("a", "local")], [b_new, row("a", "A4", 9)],
                  sent=[row("a", "ours", 10)], confirmed=["a", "b"])

    def test_delete_conflict_resolve_both_ways_and_lose_reply(self):
        self.step([add("x", "x"), add("a", "a")],
                  [row("a", "a", 4), row("x", "x", 5)], confirmed=["x", "a"])
        self.step([delete("x"), edit("a", "edited"), delete("a")],
                  [row("x", "X", 6), row("a", "A", 5)], limit=0, conflict=["x", "a"])
        x = row("x", "X2", 10)
        self.step([resolve("a", "local"), resolve("x", "remote")],
                  [row("a", "A2", 8), x], lose_ack=True,
                  sent=[removal("a", 9)], confirmed=["x"], pending=["a"])
        self.step(remote=[x], limit=0, confirmed=["x"], deleted=["a"])
        self.step([delete("x"), add("a", "again")], [x],
                  sent=[removal("x", 11)], deleted=["x", "a"])
        self.step([add("x", "again")], deleted=["x", "a"])

    def test_ack_loss_only_on_last_actual_send(self):
        z, b = row("z", "z", 1), row("b", "b", 1)
        self.step([add(k, k) for k in "zba"], limit=2, lose_ack=True,
                  sent=[z, b], confirmed=["z"], pending=["b", "a"])
        update = row("z", "new", 2)
        self.step([edit("z", "new")], [b, z], limit=1, lose_ack=True,
                  sent=[update], confirmed=["b"], pending=["z", "a"])
        self.step(remote=[update, b], sent=[row("a", "a", 1)], confirmed=["z", "b", "a"])

    def test_migrate_delivered_missing_conflicting_and_pending_before_ops(self):
        items = [dict(id=k, text=k) for k in "zbac"]
        old = self.invoke(dict(add=items, remote=[], limit=3, lose_ack=True))
        self.assertEqual(old, dict(sent=["z", "b", "a"], confirmed=["z", "b"],
                                   pending=["a", "c"], conflict=[]))
        z, a = row("z", "z", 8), row("a", "a", 1)
        c = row("c", "server", 20)
        self.step([edit("z", "Z"), delete("a"), add("d", "D")],
                  [c, a, z, row("foreign", "", 9)], limit=0,
                  pending=["z", "b", "a", "d"], conflict=["c"])
        self.step(remote=[z, a, c], sent=[row("z", "Z", 9), row("b", "b", 1),
                                       removal("a", 2), row("d", "D", 1)],
                  confirmed=["z", "b", "d"], conflict=["c"], deleted=["a"])

    def test_preserve_legacy_id_types_and_alternative_texts(self):
        old = self.invoke(dict(add=[dict(id=1, text="original"), dict(id=1, text="other"),
                                    dict(id="1", text="")],
                               remote=[], limit=0, lose_ack=False))
        self.assertEqual(old["conflict"], [1])
        self.step(remote=[row("1", "", 8)], sent=[row(1, "original", 1)], confirmed=[1, "1"])
        state = json.loads((self.cwd / main.STATE).read_text(encoding="utf-8"))
        self.assertEqual(state["notes"][0]["alternatives"], ["other"])


if __name__ == "__main__":
    unittest.main()
