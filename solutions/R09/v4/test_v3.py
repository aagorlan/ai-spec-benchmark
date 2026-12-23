"""One real CLI process per request. A directory represents one device."""

import tempfile
import unittest

import test_v2
from test_v2 import add, delete, edit, resolve, row


def tomb(key, rev):
    return dict(id=key, deleted=True, rev=rev)


def event(seq, record):
    return dict(seq=seq, eid=f"e{seq}", **record)


def snapshot(cursor, *records):
    return dict(cursor=cursor, records=records)


class DeviceTest(unittest.TestCase):
    request = test_v2.SyncTests.request

    def setUp(self):
        self.cwd = self.enterContext(tempfile.TemporaryDirectory())

    def check(self, cursor, events=(), ops=(), limit=10, lose_ack=False, *,
              snap=None, missing=(), sent=(), confirmed=(), pending=(),
              conflict=(), deleted=()):
        payload = dict(version=3, ops=ops, events=events, limit=limit,
                       lose_ack=lose_ack)
        if snap is not None:
            payload["snapshot"] = snap
        self.assertEqual(self.request(**payload), dict(
            cursor=cursor, missing=list(missing), sent=list(sent),
            confirmed=list(confirmed), pending=list(pending),
            conflict=list(conflict), deleted=list(deleted),
        ))


class StreamTests(DeviceTest):
    def test_example_and_empty_delivery(self):
        second = event(2, row("a", "А", 1))
        self.check(0, [second], missing=[1])
        self.check(0, missing=[1])
        self.check(2, [second, event(1, row("z", "", 4))], confirmed="za")
        self.check(2, confirmed="za")

    def test_gaps_duplicates_and_partial_progress(self):
        a, b, c, d = [event(i, row(k, k, 1)) for i, k in enumerate("abcd", 1)]
        self.check(0, [d, b, b], [add("z", "")], missing=[1, 3], pending="z")
        self.check(2, [b, a], [edit("z", "雪")], missing=[3],
                   confirmed="ab", pending="z")
        self.check(4, [a, c, c], [add("y", "Y")], limit=1,
                   sent=[row("z", "雪", 1)], confirmed="zabcd", pending="y")
        self.check(4, [d, a], sent=[row("y", "Y", 1)], confirmed="zabycd")

    def test_snapshot_replaces_prefix_and_keeps_suffix(self):
        events = [event(i, row(k, k, 1)) for i, k in [(2, "p"), (4, "a"), (6, "b")]]
        self.check(0, events, [add("z", "z")], missing=[1, 3, 5], pending="z")
        snap = snapshot(3, row("x", "x", 1), row("p", "P", 4))
        self.check(4, events[:1], [add("y", "y")], snap=snap,
                   missing=[5], confirmed="xpa", pending="zy")
        self.check(6, [event(5, row("c", "c", 1))], confirmed="zyxpacb",
                   sent=[row("z", "z", 1), row("y", "y", 1)])

    def test_registration_order_and_final_version(self):
        self.check(0, ops=[add("q", "q")], limit=0, pending="q")
        self.check(9, [event(9, row("b", "b", 1)), event(8, row("a", "a", 9))],
                   [add("a", "a"), add("z", "z")],
                   snap=snapshot(7, row("x", "x", 1), row("a", "old", 2)),
                   sent=[row("q", "q", 1), row("z", "z", 1)], confirmed="qazxb")


class ReconciliationTests(DeviceTest):
    def test_external_delete_local_restore_and_remote_choice(self):
        self.check(2, snap=snapshot(2, row("a", "a", 1), row("b", "b", 1)),
                   confirmed="ab")
        self.check(5, [event(5, tomb("c", 2)), event(4, tomb("b", 2)),
                       event(3, tomb("a", 5))],
                   [edit("a", ""), edit("b", "B")], limit=0,
                   conflict="ab", deleted="c")
        self.check(7, [event(6, row("a", "x", 6)), event(7, tomb("a", 9))],
                   [resolve("a", "local"), resolve("b", "remote"), add("c", "no")],
                   sent=[row("a", "", 10)], confirmed="a", deleted="bc")
        self.check(8, [event(8, row("b", "back", 9))],
                   [add("b", "no")], confirmed="ab", deleted="c")

    def test_concurrent_delete_and_clean_changes(self):
        self.check(2, snap=snapshot(2, row("z", "z", 1), row("a", "a", 2)),
                   confirmed="za")
        self.check(4, [event(3, tomb("a", 3)), event(4, tomb("z", 4))],
                   [delete("z"), add("b", "b"), delete("b")], deleted="zab")
        self.check(5, [event(5, row("a", "restored", 4))],
                   [add("z", "no"), add("b", "no")], confirmed="a", deleted="zb")
        self.check(6, [event(6, row("a", "new", 5))],
                   [delete("a")], conflict="a", deleted="zb")
        self.check(7, [event(7, row("a", "newer", 6))],
                   [resolve("a", "local")], sent=[tomb("a", 7)], deleted="zab")

    def test_resolution_at_zero_limit_can_conflict_again(self):
        self.check(1, [event(1, tomb("a", 3))], [add("a", "A")], conflict="a")
        self.check(1, ops=[resolve("a", "local")], limit=0, pending="a")
        self.check(2, [event(2, row("a", "other", 5))], conflict="a")
        self.check(3, [event(3, row("a", "A", 6))], limit=0, confirmed="a")
        self.check(3, ops=[edit("a", "X")], sent=[row("a", "X", 7)], confirmed="a")

    def test_remote_resolve_reads_current_version(self):
        self.check(1, [event(1, row("a", "X", 1))], [add("a", "A")], conflict="a")
        self.check(2, [event(2, tomb("a", 2))], [resolve("a", "remote")],
                   deleted="a")
        self.check(3, [event(3, row("a", "new", 3))], confirmed="a")
        self.check(5, [event(4, row("a", "ours", 4)), event(5, row("a", "new", 5))],
                   [edit("a", "ours")], conflict="a")
        self.check(6, [event(6, row("a", "current", 6))],
                   [resolve("a", "remote"), edit("a", "after")],
                   sent=[row("a", "after", 7)], confirmed="a")

    def test_delayed_echo_cannot_undo_acknowledged_versions(self):
        a1, a2, a3 = row("a", "a", 1), row("a", "A", 2), tomb("a", 3)
        self.check(0, ops=[add("a", "a")], sent=[a1], confirmed="a")
        self.check(0, ops=[edit("a", "A")], sent=[a2], confirmed="a")
        self.check(1, [event(1, a1)], [delete("a")], sent=[a3], deleted="a")
        self.check(2, [event(2, a2)], deleted="a")
        self.check(3, [event(3, a3)], deleted="a")
        self.check(4, [event(4, row("a", "restored", 4))], confirmed="a")

    def test_multiple_unacknowledged_sends_and_gap(self):
        a, b, c = [row(k, k, 1) for k in "abc"]
        self.check(0, ops=[add(k, k) for k in "abc"], limit=2, lose_ack=True,
                   sent=[a, b], confirmed="a", pending="bc")
        self.check(0, lose_ack=True, sent=[c], confirmed="a", pending="bc")
        self.check(0, confirmed="a", pending="bc")
        self.check(1, [event(1, a), event(3, c)], missing=[2],
                   confirmed="a", pending="bc")
        self.check(3, [event(2, b)], confirmed="abc")
        self.check(3, ops=[delete("c")], lose_ack=True, sent=[tomb("c", 2)],
                   confirmed="ab", pending="c")
        self.check(3, confirmed="ab", pending="c")
        self.check(4, snap=snapshot(4, a, b, tomb("c", 2)),
                   confirmed="ab", deleted="c")

    def test_lost_edit_ignores_old_echo_then_accepts_latest(self):
        self.check(0, ops=[add("a", "a")], sent=[row("a", "a", 1)], confirmed="a")
        self.check(0, ops=[edit("a", "A")], sent=[row("a", "A", 2)],
                   lose_ack=True, pending="a")
        self.check(1, [event(1, row("a", "a", 1))], pending="a")
        self.check(3, [event(2, row("a", "A", 2)), event(3, tomb("a", 3))],
                   deleted="a")


class MigrationTests(DeviceTest):
    def test_v1_baseline_before_ops_then_events(self):
        old = [dict(id=k, text=str(k)) for k in ["b", "a", "c", 7, "7", "t"]]
        self.request(add=old, remote=old[:1], limit=0, lose_ack=False)
        snap = snapshot(12, row("x", "x", 1), row("b", "b", 9),
                        row("a", "other", 1), row("7", "7", 1), tomb("t", 7))
        self.check(14, [event(14, row("y", "y", 1)), event(13, row("b", "new", 10))],
                   [edit("b", "B"), edit("c", ""), add("z", "z")],
                   snap=snap, limit=0, confirmed=["7", "x", "y"],
                   pending=["c", 7, "z"], conflict="bat")
        self.check(14, ops=[resolve("a", "remote"), resolve("t", "local")],
                   sent=[row("c", "", 1), row(7, "7", 1), row("t", "t", 8),
                         row("z", "z", 1)],
                   confirmed=["a", "c", 7, "7", "t", "z", "x", "y"], conflict="b")

    def test_v2_preserves_bases_conflicts_and_deletions(self):
        first = [row(k, k, 1) for k in "bacd"]
        self.request(version=2, ops=[add(k, k) for k in "bacdf"], limit=1,
                     lose_ack=False, remote=first + [row("f", "F", 3)])
        self.request(version=2, ops=[delete("b"), delete("d"), edit("c", "C"),
                                     edit("a", "A"), add("z", "")],
                     remote=first + [row("f", "F", 3)], limit=1, lose_ack=False)
        snap = snapshot(8, tomb("b", 2), row("c", "c", 1), row("a", "new", 4),
                        row("f", "latest", 7), row("d", "d", 3), tomb("x", 6))
        self.check(8, ops=[add("b", "no"), resolve("f", "local"), add("n", "n")],
                   snap=snap, limit=0, pending="cfzn", conflict="ad", deleted="bx")
        self.check(9, [event(9, row("b", "restored", 3))],
                   [resolve("d", "local"), resolve("a", "remote")],
                   sent=[row("c", "C", 2), tomb("d", 4), row("f", "f", 8),
                         row("z", "", 1), row("n", "n", 1)],
                   confirmed="bacfzn", deleted="dx")

    def test_v2_lost_delete_confirmed_by_snapshot(self):
        a = row("a", "a", 1)
        self.request(version=2, ops=[add("a", "a")], remote=[], limit=1, lose_ack=False)
        self.request(version=2, ops=[delete("a")], remote=[a], limit=1, lose_ack=True)
        self.check(2, snap=snapshot(2, tomb("a", 2)), deleted="a")
        self.check(2, ops=[add("a", "ignored")], deleted="a")


if __name__ == "__main__":
    unittest.main()
