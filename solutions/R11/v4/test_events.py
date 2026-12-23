"""One real CLI process per request. Each test is an independent device."""

import json
import subprocess
import sys
import tempfile
import unittest

from test_main import SCRIPT, note
from test_versioned import add, delete, edit, groups, record, removal, resolve


def event(seq, change):
    return {"seq": seq, "eid": f"e{seq}", **change}


def snapshot(cursor, *records):
    return {"cursor": cursor, "records": records}


def result(cursor, missing=(), **kwargs):
    return {"cursor": cursor, "missing": list(missing), **groups(**kwargs)}


class EventTests(unittest.TestCase):
    def setUp(self):
        self.work = self.enterContext(tempfile.TemporaryDirectory())

    def request(self, **payload):
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPT)], cwd=self.work,
            input=json.dumps(payload, ensure_ascii=False),
            capture_output=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        return json.loads(proc.stdout)

    def sync(self, ops=(), events=(), limit=5, lose_ack=False, **kwargs):
        return self.request(version=3, ops=ops, events=events, limit=limit,
                            lose_ack=lose_ack, **kwargs)

    def test_next_example(self):
        second = event(2, record("a", "А"))
        self.assertEqual(self.sync(events=[second]), result(0, [1]))
        self.assertEqual(self.sync(events=[second]), result(0, [1]))
        self.assertEqual(self.sync(events=[event(1, removal("b", 3))]),
                         result(2, confirmed=["a"], deleted=["b"]))

    def test_gaps_duplicates_and_local_work(self):
        a, b, c, d, e = [event(i, record(k)) for i, k in enumerate("abcde", 1)]
        blocked = result(2, [3, 4], confirmed=["a", "b"], pending=["z"])
        self.assertEqual(self.sync([add("z")], [e, b, b, a]), blocked)
        self.assertEqual(self.sync([edit("z", "1"), edit("z", "2")]), blocked)
        self.assertEqual(self.sync(events=[d, c, a]),
                         result(5, sent=[record("z", "2")], confirmed=list("zabcde")))
        self.assertEqual(self.sync(events=[b, d, a]), result(5, confirmed=list("zabcde")))

    def test_snapshot_replaces_prefix_and_joins_tail(self):
        third = event(3, record("old"))
        seventh = event(7, record("end"))
        self.assertEqual(self.sync([add("local")], [seventh, third]),
                         result(0, [1, 2, 4, 5, 6], pending=["local"]))
        snap = snapshot(5, record("z"), removal("old", 2), record("a"))
        self.assertEqual(
            self.sync([add("new")], [third, event(6, record("six"))], snapshot=snap),
            result(7, sent=[record("local"), record("new")], deleted=["old"],
                   confirmed=["local", "new", "z", "a", "six", "end"]),
        )
        self.assertEqual(
            self.sync([edit("old", "ignored")], [event(8, record("old", "back", 3))]),
            result(8, confirmed=["local", "new", "z", "old", "a", "six", "end"]),
        )

    def test_prefix_reconciles_but_gap_blocks_sends(self):
        self.sync(events=[event(1, record("a"))])
        events = [event(4, record("c")), event(2, removal("a", 2)), event(7, record("d"))]
        self.assertEqual(self.sync([edit("a", "A"), add("z")], events),
                         result(2, [3, 5, 6], conflict=["a"], pending=["z"]))
        self.assertEqual(
            self.sync([resolve("a", "local")], snapshot=snapshot(3, removal("a", 2))),
            result(4, [5, 6], pending=["a", "z"], confirmed=["c"]),
        )
        self.assertEqual(
            self.sync(events=[event(6, record("a", "other", 3)), event(5, record("b"))]),
            result(7, conflict=["a"], sent=[record("z")], confirmed=list("zcbd")),
        )

    def test_from_v1_order_and_initial_reconciliation(self):
        self.request(add=[note(k) for k in "zab"], remote=[], limit=1, lose_ack=True)
        snap = snapshot(10, record("c"), record("a", "other", 2), record("z", "z", 7))
        self.assertEqual(
            self.sync([edit("z", "Z"), add("d")], [event(11, record("e"))], snapshot=snap),
            result(11, sent=[record("z", "Z", 8), record("b"), record("d")],
                   confirmed=list("zbdce"), conflict=["a"]),
        )

    def test_from_v1_tombstone_and_event_after_snapshot(self):
        self.request(add=[note(1), note("1"), note("")], remote=[], limit=0, lose_ack=False)
        snap = snapshot(2, record(1), removal("1", 2))
        self.assertEqual(
            self.sync([edit(1, "mine")], [event(3, record(1, "other", 3))], snapshot=snap),
            result(3, conflict=[1, "1"], confirmed=[""], sent=[record("")]),
        )
        self.assertEqual(
            self.sync([resolve("1", "local"), resolve(1, "remote")]),
            result(3, confirmed=[1, "1", ""], sent=[record("1", "1", 3)]),
        )

    def test_from_v2_dirty_deleted_and_conflict(self):
        self.request(version=2, ops=[add(k) for k in "zbac"], remote=[record("a", "x")],
                     limit=3, lose_ack=False)
        remote = [record("a", "x"), record("z"), record("b"), record("c")]
        self.assertEqual(
            self.request(version=2, ops=[delete("c"), add("d")], remote=remote,
                         limit=1, lose_ack=False),
            groups(sent=[removal("c", 2)], confirmed=["z", "b"], pending=["d"],
                   conflict=["a"], deleted=["c"]),
        )
        self.request(version=2, ops=[edit("z", "Z"), delete("b")], remote=remote[:-1],
                     limit=0, lose_ack=False)
        snap = snapshot(9, removal("c", 2), record("new"), *remote[:-1])
        self.assertEqual(
            self.sync([add("c"), add("e")], snapshot=snap, limit=0),
            result(9, confirmed=["new"], pending=list("zbde"), conflict=["a"], deleted=["c"]),
        )
        self.assertEqual(
            self.sync([resolve("a", "local")], [event(10, record("a", "latest", 7))]),
            result(10, sent=[record("z", "Z", 2), removal("b", 2), record("a", "a", 8),
                             record("d"), record("e")],
                   confirmed=["z", "a", "d", "e", "new"], deleted=["b", "c"]),
        )

    def test_from_v2_lost_delete_ack_and_restore(self):
        self.request(version=2, ops=[add("x")], remote=[], limit=1, lose_ack=False)
        self.request(version=2, ops=[delete("x")], remote=[record("x")], limit=1, lose_ack=True)
        self.assertEqual(self.sync(snapshot=snapshot(2, removal("x", 2))),
                         result(2, deleted=["x"]))
        self.assertEqual(self.sync(events=[event(3, record("x", "restored", 3))]),
                         result(3, confirmed=["x"]))

    def test_only_final_server_value_can_confirm(self):
        self.sync(events=[event(1, record("a"))])
        self.assertEqual(
            self.sync([edit("a", "X")], [event(3, record("a", "Y", 3)),
                                         event(2, record("a", "X", 2))], limit=0),
            result(3, conflict=["a"]),
        )
        self.assertEqual(self.sync(events=[event(4, record("a", "X", 4))], limit=0),
                         result(4, confirmed=["a"]))
        self.assertEqual(self.sync([delete("a")], [event(5, removal("a", 5))]),
                         result(5, deleted=["a"]))
        self.assertEqual(self.sync([add("a")], [event(6, record("a", "restored", 6))]),
                         result(6, confirmed=["a"]))
        self.assertEqual(self.sync([edit("a", "")]),
                         result(6, confirmed=["a"], sent=[record("a", "", 7)]))

    def test_resolve_against_current_server_deletions(self):
        self.sync(snapshot=snapshot(3, record("a"), record("b"), record("c")))
        self.assertEqual(
            self.sync([edit("a", "A"), edit("b", "B"), delete("c")], limit=0),
            result(3, pending=list("abc")),
        )
        self.assertEqual(
            self.sync(events=[event(4, removal("a", 2)), event(5, removal("b", 2)),
                              event(6, record("c", "C", 2))]),
            result(6, conflict=list("abc")),
        )
        self.assertEqual(
            self.sync([resolve("a", "remote"), resolve("b", "local"), resolve("c", "local")],
                      [event(7, record("b", "back", 3)), event(8, removal("b", 4)),
                       event(9, record("c", "new", 5))]),
            result(9, sent=[record("b", "B", 5), removal("c", 6)],
                   confirmed=["b"], deleted=["a", "c"]),
        )

    def test_cancelled_add_and_collision(self):
        self.assertEqual(
            self.sync([add("x"), delete("x"), add("x"), add("y"), add("z")],
                      [event(1, removal("y", 2)), event(2, record("z"))]),
            result(2, deleted=["x"], conflict=["y"], confirmed=["z"]),
        )
        self.assertEqual(self.sync([resolve("y", "remote")]),
                         result(2, deleted=["x", "y"], confirmed=["z"]))

    def test_multiple_lost_acks_and_gapped_echo(self):
        self.assertEqual(
            self.sync([add("a"), add("b")], lose_ack=True),
            result(0, sent=[record("a"), record("b")], confirmed=["a"], pending=["b"]),
        )
        self.assertEqual(self.sync([add("c")], lose_ack=True, limit=1),
                         result(0, sent=[record("c")], confirmed=["a"], pending=["b", "c"]))
        self.assertEqual(self.sync(events=[event(2, record("b"))]),
                         result(0, [1], confirmed=["a"], pending=["b", "c"]))
        self.assertEqual(self.sync(events=[event(1, record("a"))]),
                         result(2, confirmed=["a", "b"], pending=["c"]))
        self.assertEqual(self.sync(snapshot=snapshot(3, record("c"), record("b"), record("a"))),
                         result(3, confirmed=list("abc")))

    def test_lost_update_and_delete(self):
        self.sync(snapshot=snapshot(8, record("a", "x", 5)))
        change = record("a", "mine", 6)
        self.assertEqual(self.sync([edit("a", "mine")], lose_ack=True),
                         result(8, sent=[change], pending=["a"]))
        self.assertEqual(self.sync(), result(8, pending=["a"]))
        self.assertEqual(self.sync(events=[event(9, change)], limit=0), result(9, confirmed=["a"]))
        self.assertEqual(self.sync([delete("a")], lose_ack=True),
                         result(9, sent=[removal("a", 7)], pending=["a"]))
        self.assertEqual(self.sync(events=[event(9, change)]), result(9, pending=["a"]))
        self.assertEqual(self.sync(snapshot=snapshot(10, removal("a", 7))),
                         result(10, deleted=["a"]))

    def test_stale_echo_after_ack_and_while_waiting(self):
        first, second = record("a"), record("a", "A", 2)
        self.assertEqual(self.sync([add("a")]), result(0, sent=[first], confirmed=["a"]))
        self.assertEqual(self.sync([edit("a", "A")]), result(0, sent=[second], confirmed=["a"]))
        self.assertEqual(self.sync(events=[event(1, first)]), result(1, confirmed=["a"]))
        self.assertEqual(self.sync([delete("a")], lose_ack=True),
                         result(1, sent=[removal("a", 3)], pending=["a"]))
        self.assertEqual(self.sync(events=[event(2, second)]), result(2, pending=["a"]))
        self.assertEqual(self.sync(events=[event(3, removal("a", 3))]), result(3, deleted=["a"]))

    def test_confirmed_delete_survives_older_text_echo(self):
        self.sync([add("a")])
        self.assertEqual(self.sync([delete("a")]), result(0, sent=[removal("a", 2)], deleted=["a"]))
        self.assertEqual(self.sync(events=[event(1, record("a"))]), result(1, deleted=["a"]))
        self.assertEqual(self.sync(events=[event(2, removal("a", 2))]), result(2, deleted=["a"]))


if __name__ == "__main__":
    unittest.main()
