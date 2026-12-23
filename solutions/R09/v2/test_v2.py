"""CLI scenarios. Each request starts a new process in the same directory."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


MAIN = Path(__file__).resolve().with_name("main.py")


def row(key, text, rev):
    return dict(id=key, text=text, rev=rev)


def add(key, text):
    return dict(op="add", id=key, text=text)


def edit(key, text):
    return dict(op="edit", id=key, text=text)


def delete(key):
    return dict(op="delete", id=key)


def resolve(key, use):
    return dict(op="resolve", id=key, use=use)


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.cwd = self.enterContext(tempfile.TemporaryDirectory())

    def request(self, **payload):
        result = subprocess.run(
            [sys.executable, MAIN], cwd=self.cwd,
            input=json.dumps(payload, ensure_ascii=False),
            encoding="utf-8", capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def check(self, ops=(), remote=(), limit=10, lose_ack=False, *,
              sent=(), confirmed=(), pending=(), conflict=(), deleted=()):
        actual = self.request(version=2, ops=ops, remote=remote, limit=limit,
                              lose_ack=lose_ack)
        self.assertEqual(actual, dict(
            sent=list(sent), confirmed=list(confirmed), pending=list(pending),
            conflict=list(conflict), deleted=list(deleted),
        ))

    def test_migrate(self):
        old = [dict(id=k, text=k) for k in "zbac"]
        self.assertEqual(
            self.request(add=old, remote=[old[2]], limit=1, lose_ack=True),
            dict(sent=["z"], confirmed=["a"], pending=["z", "b", "c"], conflict=[]),
        )
        snapshot = [row("a", "a", 9), row("b", "B", 2),
                    row("x", "x", 5), row("z", "z", 1)]
        self.check(remote=snapshot, limit=0, confirmed="za", pending="c", conflict="b")
        self.check(remote=snapshot, limit=0, confirmed="za", pending="c", conflict="b")

    def test_migration_precedes_operations(self):
        old = [dict(id=k, text=k) for k in "bac"]
        self.request(add=old, remote=old[:1], limit=0, lose_ack=False)
        server = [row("a", "other", 2), row("b", "b", 7)]
        self.check([edit("b", "B"), delete("a"), edit("c", "C")], server,
                   sent=[row("b", "B", 8), row("c", "C", 1)],
                   confirmed="bc", conflict="a")

    def test_migrate_distinct_legacy_keys(self):
        self.request(add=[dict(id=k, text=str(k)) for k in [7, "7"]],
                     remote=[], limit=0, lose_ack=False)
        self.check(remote=[row("7", "7", 3)], limit=0, confirmed=["7"], pending=[7])
        self.check(remote=[row("7", "7", 3)], sent=[row(7, "7", 1)], confirmed=[7, "7"])

    def test_example(self):
        self.check([add("a", "А"), edit("a", "Б")], limit=1,
                   sent=[row("a", "Б", 1)], confirmed="a")

    def test_coalesce_and_cancel(self):
        self.check([add("z", "z"), add("a", "0"), add("b", ""), add("z", "ignore"),
                    delete("z"), add("z", "ignore"), edit("a", "1")],
                   limit=0, lose_ack=True, pending="ab", deleted="z")
        a = row("a", "雪\n💡", 1)
        self.check([edit("b", " "), edit("a", ""), edit("a", a["text"])],
                   limit=1, sent=[a], confirmed="a", pending="b", deleted="z")
        self.check([delete("b"), add("z", "ignore"), add("b", "ignore")],
                   [a], confirmed="a", deleted="zb")

    def test_resume_all_send_types(self):
        first = [row("z", "", 1), row("a", "a", 1)]
        self.check([add("z", ""), add("a", "a"), add("b", "b")],
                   limit=2, lose_ack=True, sent=first, confirmed="z", pending="ab")
        self.check(remote=first, limit=0, confirmed="za", pending="b")
        changes = [row("z", " ", 2), row("a", "A", 2)]
        self.check([edit("a", "A"), edit("z", " ")], first, limit=2,
                   lose_ack=True, sent=changes, confirmed="z", pending="ab")
        self.check([delete("z"), delete("b")], changes, limit=0,
                   confirmed="a", pending="z", deleted="b")
        self.check(remote=changes, lose_ack=True,
                   sent=[dict(id="z", deleted=True, rev=3)],
                   confirmed="a", pending="z", deleted="b")
        self.check(remote=changes[1:], confirmed="a", deleted="zb")
        self.check([add("z", "again"), delete("a")], changes[1:],
                   sent=[dict(id="a", deleted=True, rev=3)], deleted="zab")
        self.check([add("a", "again")], deleted="zab")

    def test_maximum_limit(self):
        keys = [str(i) for i in range(1001)]
        batch = [row(k, "", 1) for k in keys[:-1]]
        self.check([add(k, "") for k in keys], limit=1000, sent=batch,
                   confirmed=keys[:-1], pending=keys[-1:])

    def test_conflict_does_not_consume_limit(self):
        snapshot = [row("a", "theirs", 3), row("b", "b", 9)]
        self.check([add("a", "ours"), add("z", "z"), add("b", "b")], snapshot,
                   limit=1, sent=[row("z", "z", 1)], confirmed="zb", conflict="a")
        snapshot = [row("b", "new", 10), row("z", "z", 1), row("a", "updated", 5)]
        self.check([edit("a", "clobber"), delete("a"), add("a", "ignore")], snapshot,
                   limit=0, confirmed="zb", conflict="a")
        self.check([resolve("a", "local"), edit("b", "local")], snapshot,
                   sent=[row("a", "ours", 6), row("b", "local", 11)], confirmed="azb")

    def test_resolve_against_current_snapshot(self):
        initial = [row(k, k, 1) for k in "bacd"]
        self.check([add(k, k) for k in "bacd"], sent=initial, confirmed="bacd")
        ops = [delete("d"), edit("a", "local A"), delete("b"), edit("c", "local C")]
        self.check(ops, initial, limit=0, pending="bacd")
        changed = [row(k, k.upper(), 5) for k in "abcd"]
        self.check(remote=changed, limit=0, conflict="bacd")
        current = [row(k, k + "!", 7) for k in "dcab"]
        choices = [resolve("a", "remote"), resolve("b", "local"),
                   resolve("c", "local"), resolve("d", "remote")]
        self.check(choices, current,
                   sent=[dict(id="b", deleted=True, rev=8), row("c", "local C", 8)],
                   confirmed="acd", deleted="b")
        after = [row("a", "a!", 7), row("c", "local C", 8), row("d", "d!", 7)]
        self.check([edit("d", "new D"), edit("a", "new A")], after,
                   sent=[row("a", "new A", 8), row("d", "new D", 8)],
                   confirmed="acd", deleted="b")

    def test_delayed_local_resolution(self):
        remote = [row("a", "A", 4)]
        self.check([add("a", "mine")], remote, conflict="a")
        self.check([resolve("a", "local")], remote, limit=0, pending="a")
        latest = [row("a", "B", 6)]
        self.check(remote=latest, conflict="a")
        self.check([resolve("a", "local")], latest, limit=0, pending="a")
        self.check(remote=latest, sent=[row("a", "mine", 7)], confirmed="a")

    def test_auto_convergence_and_clean_refresh(self):
        remote = [row("a", "A", 2), row("b", "b", 3), row("c", "c", 1)]
        self.check([add(k, k) for k in "cab"], remote, confirmed="cb", conflict="a")
        newer = [row("a", "a", 9), row("b", "B", 8), row("c", "C", 6)]
        self.check([edit("b", "B")], newer, limit=0, lose_ack=True, confirmed="cab")
        self.check([edit(k, "next") for k in "abc"], newer, confirmed="cab",
                   sent=[row("c", "next", 7), row("a", "next", 10), row("b", "next", 9)])

    def test_revision_changed_even_if_server_text_returned(self):
        self.check([add("a", "same")], sent=[row("a", "same", 1)], confirmed="a")
        self.check([edit("a", "mine")], [row("a", "same", 3)], conflict="a")
        self.check(remote=[row("a", "mine", 4)], confirmed="a")

    def test_cancel_pending_edit(self):
        first = [row("a", "A", 4)]
        self.check([add("a", "A")], first, confirmed="a")
        self.check([edit("a", "")], first, limit=0, pending="a")
        self.check([edit("a", "A")], first, confirmed="a")
        self.check(remote=[row("a", "B", 5)], confirmed="a")

    def test_only_foreign(self):
        self.check(remote=[row("foreign", "ignore", 1)], lose_ack=True)


if __name__ == "__main__":
    unittest.main()
