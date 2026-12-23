"""Public CLI and persistence tests for the one-way protocol upgrade."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_main import SCRIPT, note, report


def add(key, text=None):
    return {"op": "add", **note(key, text)}


def edit(key, text):
    return {"op": "edit", **note(key, text)}


def delete(key):
    return {"op": "delete", "id": key}


def resolve(key, side):
    return {"op": "resolve", "id": key, "use": side}


def record(key, text=None, rev=1):
    return {**note(key, text), "rev": rev}


def removal(key, rev):
    return {"id": key, "deleted": True, "rev": rev}


def groups(*, deleted=(), **kwargs):
    return {**report(**kwargs), "deleted": list(deleted)}


class VersionedTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def request(self, data):
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPT)],
            cwd=self.work,
            input=json.dumps(data, ensure_ascii=False),
            capture_output=True,
            encoding="utf-8",
            check=True,
        )
        self.assertEqual(proc.stderr, "")
        return json.loads(proc.stdout)

    def sync(self, ops=(), remote=(), limit=0, lose_ack=False):
        return self.request(dict(version=2, ops=ops, remote=remote, limit=limit, lose_ack=lose_ack))

    def test_change_example(self):
        self.assertEqual(
            self.sync([add("a", "А"), edit("a", "Б")], limit=1),
            groups(sent=[record("a", "Б")], confirmed=["a"]),
        )

    def test_upgrade_v1_after_lost_ack(self):
        v1 = dict(add=[note(k) for k in "zab"], remote=[note("a", "x")], limit=1, lose_ack=True)
        self.assertEqual(
            self.request(v1),
            report(sent=["z"], pending=["z", "b"], conflict=["a"]),
        )
        remote = [record("other"), record("a", "x", 3), record("z", "z", 7)]
        self.assertEqual(
            self.sync([edit("z", "Z"), edit("a", "ignored"), add("c")], remote, 1),
            groups(sent=[record("z", "Z", 8)], confirmed=["z"], conflict=["a"], pending=["b", "c"]),
        )
        self.assertEqual(
            self.sync([resolve("a", "local")], [record("z", "Z", 8), record("a", "y", 4)], 3),
            groups(sent=[record("a", "a", 5), record("b"), record("c")], confirmed=list("zabc")),
        )

    def test_upgrade_original_file_with_distinct_keys(self):
        path = self.work / ".notes.json"
        path.write_text('[[1,"число"],["1","строка"],["",""]]', encoding="utf-8")
        self.assertEqual(
            self.sync([delete("1")], [record("", "")], 3),
            groups(sent=[record(1, "число")], confirmed=[1, ""], deleted=["1"]),
        )
        self.assertEqual(
            self.sync([add("1")], [record("", ""), record(1, "число")], 1),
            groups(confirmed=[1, ""], deleted=["1"]),
        )

    def test_offline_edits_cancelled_creations_and_duplicates(self):
        ops = [add("a"), add("b"), edit("a", "1"), edit("a", "2"), delete("b"), add("b")]
        self.assertEqual(self.sync(ops), groups(pending=["a"], deleted=["b"]))
        self.assertEqual(
            self.sync([add("a", "ignored"), add("b"), add("x")], limit=1),
            groups(sent=[record("a", "2")], confirmed=["a"], pending=["x"], deleted=["b"]),
        )
        self.assertEqual(
            self.sync([delete("x"), edit("a", "3")], [record("a", "2")]),
            groups(pending=["a"], deleted=["b", "x"]),
        )
        self.assertEqual(
            self.sync([edit("a", "")], [record("a", "2")], 1),
            groups(sent=[record("a", "", 2)], confirmed=["a"], deleted=["b", "x"]),
        )

    def test_reconcile_clean_and_concurrent_delete(self):
        self.sync([add("a"), add("b")], limit=2)
        remote = [record("b", "Б", 3), record("a", "А", 7)]
        self.assertEqual(self.sync([delete("b")], remote), groups(confirmed=["a"], conflict=["b"]))
        self.assertEqual(
            self.sync([edit("a", "new")], remote, 1),
            groups(sent=[record("a", "new", 8)], confirmed=["a"], conflict=["b"]),
        )
        self.assertEqual(
            self.sync([resolve("b", "remote")], [record("a", "new", 8), record("b", "new", 4)], 2),
            groups(confirmed=["a", "b"]),
        )

    def test_resolve_against_current_snapshot(self):
        self.sync([add("a"), add("b")], limit=2)
        self.assertEqual(
            self.sync([edit("a", "mine"), delete("b")], [record("a"), record("b")]),
            groups(pending=["a", "b"]),
        )
        self.assertEqual(
            self.sync([], [record("a", "x", 2), record("b", "y", 2)], 2),
            groups(conflict=["a", "b"]),
        )
        self.assertEqual(
            self.sync([resolve("a", "remote"), resolve("b", "local")],
                      [record("a", "x2", 5), record("b", "y2", 6)], 2),
            groups(sent=[removal("b", 7)], confirmed=["a"], deleted=["b"]),
        )
        self.assertEqual(
            self.sync([edit("a", "new"), add("b")], [record("a", "x2", 5)], 2),
            groups(sent=[record("a", "new", 6)], confirmed=["a"], deleted=["b"]),
        )

    def test_local_resolution_expires_on_another_external_edit(self):
        self.sync([add("a")], limit=1)
        self.assertEqual(
            self.sync([edit("a", "mine")], [record("a", "x", 2)], 1), groups(conflict=["a"]),
        )
        self.assertEqual(
            self.sync([resolve("a", "local")], [record("a", "y", 3)]), groups(pending=["a"]),
        )
        self.assertEqual(self.sync([], [record("a", "z", 5)], 1), groups(conflict=["a"]))
        self.assertEqual(
            self.sync([resolve("a", "local")], [record("a", "z", 5)], 1),
            groups(sent=[record("a", "mine", 6)], confirmed=["a"]),
        )

    def test_matching_local_and_remote_edits_and_collision(self):
        self.sync([add("a")], limit=1)
        ops = [edit("a", "new"), add("🍎", "е\u0308")]
        self.assertEqual(
            self.sync(ops, [record("a", "new", 4), record("🍎", "ё", 5)], 2),
            groups(confirmed=["a"], conflict=["🍎"]),
        )
        remote = [record("a", "new", 4), record("🍎", "е\u0308", 6)]
        self.assertEqual(self.sync([], remote, lose_ack=True), groups(confirmed=["a", "🍎"]))
        self.assertEqual(
            self.sync([delete("🍎"), delete("a")], remote, 2),
            groups(sent=[removal("a", 5), removal("🍎", 7)], deleted=["a", "🍎"]),
        )

    def test_mixed_groups_and_cancelled_collision(self):
        ops = [add(k) for k in "zbacd"] + [delete("c")]
        remote = [record("c", "external", 5), record("d"), record("b", "x")]
        self.assertEqual(
            self.sync(ops, remote, 1),
            groups(sent=[record("z")], confirmed=["z", "d"], pending=["a"],
                   conflict=["b"], deleted=["c"]),
        )
        remote.append(record("z"))
        self.assertEqual(
            self.sync([add("c"), delete("b")], remote, 1),
            groups(sent=[record("a")], confirmed=["z", "a", "d"], conflict=["b"], deleted=["c"]),
        )

    def test_pending_delete_conflicts_on_revision_change_even_with_same_text(self):
        self.sync([add("a")], limit=1)
        self.assertEqual(self.sync([delete("a")], [record("a")]), groups(pending=["a"]))
        self.assertEqual(
            self.sync([], [record("a", "a", 3)], 1), groups(conflict=["a"]),
        )
        self.assertEqual(
            self.sync([resolve("a", "local")], [record("a", "b", 4)]), groups(pending=["a"]),
        )
        self.assertEqual(
            self.sync([], [record("a", "b", 4)], 1), groups(sent=[removal("a", 5)], deleted=["a"]),
        )

    def test_order_and_lost_create_update_delete(self):
        ops = [add(k) for k in "zbacd"] + [delete("c")]
        remote = [record("d"), record("b", "x")]
        self.assertEqual(
            self.sync(ops, remote, 1, True),
            groups(sent=[record("z")], confirmed=["d"], pending=["z", "a"], conflict=["b"], deleted=["c"]),
        )
        remote.append(record("z"))
        self.assertEqual(
            self.sync([], remote, 0), groups(confirmed=["z", "d"], pending=["a"], conflict=["b"], deleted=["c"]),
        )
        self.assertEqual(
            self.sync([delete("d")], remote, 10, True),
            groups(sent=[record("a"), removal("d", 2)], confirmed=["z", "a"],
                   pending=["d"], conflict=["b"], deleted=["c"]),
        )
        remote = [record("a"), record("z"), record("b", "x")]
        self.assertEqual(
            self.sync([edit("z", "Z")], remote, 10, True),
            groups(sent=[record("z", "Z", 2)], confirmed=["a"], pending=["z"],
                   conflict=["b"], deleted=["c", "d"]),
        )
        remote[1] = record("z", "Z", 2)
        self.assertEqual(
            self.sync([], remote, 10, True),
            groups(confirmed=["z", "a"], conflict=["b"], deleted=["c", "d"]),
        )


if __name__ == "__main__":
    unittest.main()
