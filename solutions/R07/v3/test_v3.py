"""Exercise the v3 feed across process boundaries and older queue formats."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import main
from test_v2 import add, delete, edit, removal, resolve, row


def event(seq, record):
    return dict(seq=seq, eid=f"e{seq}", **record)


def snapshot(cursor, *records):
    return dict(cursor=cursor, records=records)


class VersionThreeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)

    def invoke(self, **request):
        result = subprocess.run(
            [sys.executable, "-B", Path(main.__file__).resolve()],
            cwd=self.cwd, input=json.dumps(request, ensure_ascii=False),
            capture_output=True, encoding="utf-8", timeout=5,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def step(self, cursor, *, events=(), ops=(), limit=5, lose_ack=False,
             missing=(), sent=(), confirmed=(), pending=(), conflict=(), deleted=(), **extra):
        result = self.invoke(version=3, events=events, ops=ops, limit=limit,
                             lose_ack=lose_ack, **extra)
        self.assertEqual(result, dict(cursor=cursor, missing=list(missing), sent=list(sent),
                                      confirmed=list(confirmed), pending=list(pending),
                                      conflict=list(conflict), deleted=list(deleted)))

    def test_partial_prefix_duplicate_and_multiple_gaps(self):
        a = event(2, row("a", "А", 1))
        z = event(7, removal("z", 8))
        b = event(4, row("b", "Б", 1))
        self.step(0, events=[a], missing=[1])
        self.step(0, events=[z, b, a, b], ops=[add("x", "")],
                  missing=[1, 3, 5, 6], pending=["x"])
        self.step(2, events=[event(1, row("d", "Д", 3))], missing=[3, 5, 6],
                  confirmed=["d", "a"], pending=["x"])
        self.step(2, ops=[edit("x", "🦉"), edit("a", "АА")], missing=[3, 5, 6],
                  pending=["x", "a"], confirmed=["d"])
        self.step(7, events=[event(6, removal("d", 5)), a, z, event(5, row("b", "B", 2)),
                             event(3, row("a", "АА", 2))],
                  sent=[row("x", "🦉", 1)], confirmed=["x", "a", "b"], deleted=["d", "z"])
        self.step(7, events=[a, b], ops=[edit("b", "new")],
                  sent=[row("b", "new", 3)], confirmed=["x", "a", "b"], deleted=["d", "z"])

    def test_snapshot_replaces_prefix_preserves_order_and_pending(self):
        self.step(0, ops=[add("x", "one")],
                  events=[event(2, row("a", "old", 1)), event(5, row("c", "c", 1)),
                          event(7, row("d", "d", 1))], missing=[1, 3, 4, 6], pending=["x"])
        self.step(5, snapshot=snapshot(3, row("b", "b", 1), row("a", "x", 2)),
                  ops=[add("y", "y"), add("a", "x")],
                  events=[event(4, row("f", "f", 1))], missing=[6],
                  pending=["x", "y"], confirmed=["a", "b", "f", "c"])
        self.step(7, events=[event(6, row("x", "one", 1))], sent=[row("y", "y", 1)],
                  confirmed=["x", "y", "a", "b", "f", "c", "d"])

    def test_merge_final_records_after_local_ops_and_resolve_on_latest(self):
        self.step(20, snapshot=snapshot(20, row("a", "a", 9), row("b", "b", 3)),
                  confirmed=["a", "b"])
        self.step(22, ops=[edit("a", "mine"), delete("b")], limit=0,
                  events=[event(22, row("a", "theirs", 11)), event(21, row("a", "mine", 10))],
                  conflict=["a"], pending=["b"])
        self.step(23, ops=[resolve("a", "local")], events=[event(23, removal("a", 12))],
                  limit=0, pending=["a", "b"])
        self.step(24, events=[event(24, removal("b", 8))], sent=[row("a", "mine", 13)],
                  confirmed=["a"], deleted=["b"])
        self.step(26, events=[event(25, removal("a", 14)), event(26, row("b", "back", 9))],
                  ops=[edit("a", "lost"), add("b", "ignored")], conflict=["a"], confirmed=["b"])
        self.step(26, ops=[resolve("a", "remote")], deleted=["a"], confirmed=["b"])
        self.step(27, events=[event(27, row("a", "", 16))], confirmed=["a", "b"])

    def test_acks_ahead_of_cursor_and_lost_replies_do_not_repeat(self):
        a, b = row("a", "a", 1), row("b", "b", 1)
        self.step(0, ops=[add(k, k) for k in "abc"], limit=2, lose_ack=True, sent=[a, b],
                  confirmed=["a"], pending=["b", "c"])
        a2 = row("a", "aa", 2)
        self.step(0, ops=[edit("a", "aa")], sent=[a2, row("c", "c", 1)], lose_ack=True,
                  confirmed=["a"], pending=["b", "c"])
        self.step(1, events=[event(1, a)], ops=[delete("a")], sent=[removal("a", 3)],
                  deleted=["a"], pending=["b", "c"])
        self.step(1, events=[event(3, a2)], missing=[2], deleted=["a"], pending=["b", "c"])
        self.step(3, events=[event(2, b)], confirmed=["b"], deleted=["a"], pending=["c"])
        self.step(9, snapshot=snapshot(9, row("c", "c", 1), b, removal("a", 3)),
                  ops=[delete("b")], lose_ack=True, sent=[removal("b", 2)],
                  confirmed=["c"], pending=["b"], deleted=["a"])
        self.step(9, confirmed=["c"], pending=["b"], deleted=["a"])
        self.step(10, events=[event(10, removal("b", 2))], confirmed=["c"], deleted=["a", "b"])

    def test_migrate_v1_before_ops_and_handle_tombstone_collision(self):
        self.invoke(add=[dict(id=k, text=k) for k in "zba"], remote=[], limit=2, lose_ack=True)
        self.step(12, snapshot=snapshot(11, removal("b", 3), row("f", "", 2), row("z", "z", 6)),
                  ops=[edit("z", "new"), add("x", "x")], events=[event(12, row("z", "Z", 7))],
                  sent=[row("a", "a", 1), row("x", "x", 1)], confirmed=["a", "x", "f"],
                  conflict=["z", "b"])
        self.step(12, ops=[resolve("z", "remote"), resolve("b", "local")],
                  sent=[row("b", "b", 4)], confirmed=["z", "b", "a", "x", "f"])

    def test_migrate_v2_conflicts_pending_edits_and_deletions(self):
        previous = [row(k, k, 3) for k in "dcba"]
        self.invoke(version=2, ops=[add(k, k) for k in "dcba"],
                    remote=previous, limit=5, lose_ack=False)
        self.invoke(version=2, ops=[delete("d"), edit("c", "cc"), delete("b"),
                                    edit("a", "new"), add("x", ""), delete("x")],
                    remote=[previous[0], row("c", "C", 4), *previous[2:]],
                    limit=1, lose_ack=False)
        self.step(50, snapshot=snapshot(50, removal("d", 4), row("a", "A", 4),
                                        row("b", "b", 3), row("c", "other", 7), removal("u", 2)),
                  ops=[resolve("c", "local"), add("x", "again")],
                  sent=[row("c", "cc", 8), removal("b", 4)], confirmed=["c"],
                  conflict=["a"], deleted=["d", "b", "x", "u"])

    def test_independent_devices_exchange_writes_through_the_feed(self):
        first = self.cwd
        original, revised = row("a", "initial", 1), row("a", "revised", 2)
        self.step(0, ops=[add("a", "initial")], sent=[original], confirmed=["a"])
        with tempfile.TemporaryDirectory() as second:
            self.cwd = Path(second)
            self.step(1, events=[event(1, original)], confirmed=["a"])
            self.step(1, ops=[edit("a", "revised")], sent=[revised],
                      lose_ack=True, pending=["a"])
            self.cwd = first
            self.step(2, ops=[delete("a")], events=[event(2, revised), event(1, original)],
                      conflict=["a"])
            deleted = removal("a", 3)
            self.step(2, ops=[resolve("a", "local")], sent=[deleted], deleted=["a"])
            self.cwd = Path(second)
            self.step(1, events=[event(3, deleted)], missing=[2], pending=["a"])
            self.step(3, events=[event(2, revised)], deleted=["a"])
        self.cwd = first
        self.step(3, events=[event(3, deleted)], deleted=["a"])

    def test_lost_v2_reply_confirmed_on_migration(self):
        self.invoke(version=2, ops=[add("a", "a")], remote=[], limit=1, lose_ack=True)
        self.step(1, snapshot=snapshot(1, row("a", "a", 1)), confirmed=["a"])


if __name__ == "__main__":
    unittest.main()
