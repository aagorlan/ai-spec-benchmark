"""End-to-end tests, each step runs a new process in the scenario directory."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PROGRAM = Path(__file__).resolve().with_name("main.py")


def add(key, text):
    return {"op": "add", "id": key, "text": text}


def edit(key, text):
    return {"op": "edit", "id": key, "text": text}


def delete(key):
    return {"op": "delete", "id": key}


def resolve(key, use):
    return {"op": "resolve", "id": key, "use": use}


def record(key, text, rev):
    return {"id": key, "text": text, "rev": rev}


def removal(key, rev):
    return {"id": key, "deleted": True, "rev": rev}


class VersionTwoTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.server = {}

    def invoke(self, request):
        result = subprocess.run(
            [sys.executable, PROGRAM],
            cwd=self.directory,
            input=json.dumps(request, ensure_ascii=False),
            encoding="utf-8",
            capture_output=True,
            timeout=10,
            check=True,
        )
        return json.loads(result.stdout)

    def step(self, ops=(), *, external=(), limit=0, lose_ack=False,
             sent=(), confirmed=(), pending=(), conflict=(), deleted=()):
        for item in external:
            self.server[item["id"]] = item
        result = self.invoke(dict(version=2, ops=ops, remote=list(self.server.values()),
                                  limit=limit, lose_ack=lose_ack))
        self.assertEqual(result, dict(sent=list(sent), confirmed=list(confirmed),
                                      pending=list(pending), conflict=list(conflict),
                                      deleted=list(deleted)))
        # Every write reaches the next snapshot, even after a lost reply.
        for item in sent:
            if item.get("deleted"):
                del self.server[item["id"]]
            else:
                self.server[item["id"]] = item

    def test_v1_migrates_before_ops(self):
        old = [{"id": key, "text": key} for key in "zbac"]
        result = self.invoke(dict(add=old, remote=[{"id": "b", "text": "B"}],
                                  limit=1, lose_ack=True))
        self.assertEqual(result, dict(sent=["z"], pending=list("zac"),
                                      confirmed=[], conflict=["b"]))
        self.step([edit("z", "Ζ"), delete("a"), add("b", "B"), add("x", "X")],
                  external=[record("b", "B", 3), record("z", "z", 1)],
                  limit=2, sent=[record("z", "Ζ", 2), record("c", "c", 1)],
                  confirmed="zc", deleted="a", pending="x", conflict="b")
        self.step([resolve("b", "local")], limit=2,
                  sent=[record("b", "b", 4), record("x", "X", 1)],
                  confirmed="zbcx", deleted="a")

    def test_legacy_pairs_keep_id_types_and_order(self):
        (self.directory / ".notes-queue.json").write_text(
            '[[1,"one"],["1","two"],["",""]]', encoding="utf-8")
        self.step(limit=1, sent=[record(1, "one", 1)], confirmed=[1], pending=["1", ""])
        self.step(confirmed=[1], pending=["1", ""])

    def test_offline_changes_and_lost_replies(self):
        self.step([add("z", "А"), add("b", ""), edit("z", "Б"), add("z", "ignored"),
                   add("a", "C"), delete("a")], pending="zb", deleted="a")
        self.step([edit("b", "🍏")], limit=10, lose_ack=True,
                  sent=[record("z", "Б", 1), record("b", "🍏", 1)],
                  confirmed="z", pending="b", deleted="a")
        self.step([edit("z", "В"), edit("z", "Г")], confirmed="b", pending="z", deleted="a")
        self.step([edit("z", "")], limit=10, lose_ack=True,
                  sent=[record("z", "", 2)], confirmed="b", pending="z", deleted="a")
        self.step([edit("b", "D"), delete("b")], limit=1, lose_ack=True,
                  sent=[removal("b", 2)], confirmed="z", pending="b", deleted="a")
        self.step([add("a", "again")], limit=10, confirmed="z", deleted="ba")
        self.step([add("b", "again"), delete("z")], limit=10,
                  sent=[removal("z", 3)], deleted="zba")

    def test_collisions_convergence_and_zero_limit(self):
        self.step([add("z", "é"), add("b", "b"), add("a", "a")],
                  external=[record("b", "b", 3), record("f", "foreign", 8),
                            record("z", "e\u0301", 1)],
                  limit=1, sent=[record("a", "a", 1)], confirmed="ba", conflict="z")
        self.step([edit("a", "local")],
                  external=[record("z", "é", 2), record("b", "external", 8),
                            record("a", "local", 4)], confirmed="zba")
        self.step([edit("a", "A"), edit("b", "B"), edit("z", "Z")],
                  limit=3, sent=[record("z", "Z", 3), record("b", "B", 9),
                                 record("a", "A", 5)], confirmed="zba")

    def test_resolve_against_current_snapshot(self):
        self.step([add("a", "a"), add("b", "b")], limit=2, confirmed="ab",
                  sent=[record("a", "a", 1), record("b", "b", 1)])
        self.step([edit("a", "mine"), delete("b"), add("c", "c")],
                  external=[record("a", "a", 3), record("b", "B", 2)],
                  limit=2, sent=[record("c", "c", 1)], conflict="ab", confirmed="c")
        self.step([resolve("a", "local"), resolve("b", "remote")],
                  external=[record("a", "other", 4), record("b", "new", 5)],
                  pending="a", confirmed="bc")
        self.step([edit("b", "B")], external=[record("a", "newer", 6)],
                  limit=2, sent=[record("b", "B", 6)], conflict="a", confirmed="bc")
        self.step([resolve("a", "local")], external=[record("a", "latest", 7)],
                  limit=2, sent=[record("a", "mine", 8)], confirmed="abc")

    def test_cancel_changes_and_reconcile_past_limit(self):
        self.step([add("b", "b"), add("z", "z"), add("a", "a"), add("d", "d")],
                  external=[record("a", "a", 1), record("z", "z", 1)],
                  confirmed="za", pending="bd")
        self.step([edit("z", "Z"), edit("a", "A")], pending="bzad")
        self.step([edit("z", "z"), delete("d")],
                  external=[record("a", "other", 2)], limit=1,
                  sent=[record("b", "b", 1)], confirmed="bz", conflict="a", deleted="d")
        self.step(external=[record("a", "A", 3)], limit=1, lose_ack=True,
                  confirmed="bza", deleted="d")

    def test_pending_delete_conflicts_then_local_wins(self):
        self.step([add("x", "x")], external=[record("x", "x", 5)], confirmed="x")
        self.step([delete("x")], pending="x")
        self.step(external=[record("x", "changed", 6)], limit=1, conflict="x")
        self.step([resolve("x", "local")], external=[record("x", "again", 8)],
                  limit=1, sent=[removal("x", 9)], deleted="x")
        self.step([add("x", "new")], limit=1, deleted="x")


if __name__ == "__main__":
    unittest.main()
