"""Integration tests with a new process per request and persistent device state."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_v2 import PROGRAM, add, delete, edit, record, removal, resolve


def event(seq, change):
    return {"seq": seq, "eid": f"e{seq}", **change}


def snapshot(cursor, *records):
    return {"cursor": cursor, "records": records}


class VersionThreeTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def invoke(self, **request):
        process = subprocess.run(
            [sys.executable, PROGRAM],
            cwd=self.directory,
            input=json.dumps(request, ensure_ascii=False),
            encoding="utf-8",
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        return json.loads(process.stdout)

    def step(self, cursor, *, events=(), ops=(), snap=None, limit=0, lose_ack=False,
             missing=(), sent=(), confirmed=(), pending=(), conflict=(), deleted=()):
        request = dict(version=3, ops=ops, events=events, limit=limit, lose_ack=lose_ack)
        if snap is not None:
            request["snapshot"] = snap
        self.assertEqual(self.invoke(**request), dict(
            cursor=cursor, missing=list(missing), sent=list(sent), confirmed=list(confirmed),
            pending=list(pending), conflict=list(conflict), deleted=list(deleted)))

    def test_out_of_order_across_restarts(self):
        first = event(1, record("z", "Ζ", 1))
        second = event(2, record("a", "А", 1))
        sixth = event(6, record("t", "Т", 1))
        self.step(0, events=[second], limit=5, missing=[1])
        self.step(0, ops=[add("x", ""), add("b", "b")], events=[sixth, second, sixth],
                  limit=5, missing=[1, 3, 4, 5], pending="xb")
        self.step(2, events=[first, first], ops=[edit("x", "Х")],
                  missing=[3, 4, 5], limit=5, pending="xb", confirmed="za")
        self.step(2, events=[event(5, removal("y", 3)), second],
                  missing=[3, 4], pending="xb", confirmed="za")
        self.step(6, events=[event(4, record("k", "К", 1)), event(3, removal("a", 2))],
                  limit=1, sent=[record("x", "Х", 1)], confirmed="xzkt", pending="b",
                  deleted="ay")
        self.step(6, events=[first, second, sixth], limit=5,
                  sent=[record("b", "b", 1)], confirmed="xbzkt", deleted="ay")

    def test_snapshot_replaces_prefix_only(self):
        self.step(0, events=[event(6, record("f", "F", 1)), event(2, record("a", "A", 1)),
                             event(8, record("a", "again", 3))],
                  missing=[1, 3, 4, 5, 7], ops=[add("q", "Q")], pending="q")
        self.step(6, snap=snapshot(5, record("z", "Z", 1), removal("a", 2)),
                  events=[event(1, record("z", "Z", 1))], missing=[7],
                  ops=[add("x", "X")], limit=5, pending="qx", confirmed="zf", deleted="a")
        self.step(8, events=[event(7, record("y", "Y", 1))], limit=5,
                  sent=[record("q", "Q", 1), record("x", "X", 1)], confirmed="qxzafy")

    def test_lost_acks_wait_independently_for_event_and_snapshot(self):
        a, b = record("a", "A", 1), record("b", "B", 1)
        self.step(0, ops=[add("a", "A"), add("b", "B")], limit=9,
                  lose_ack=True, sent=[a, b], confirmed="a", pending="b")
        self.step(0, ops=[delete("a")], limit=9, lose_ack=True,
                  sent=[removal("a", 2)], pending="ab")
        self.step(0, limit=9, pending="ab")
        self.step(0, events=[event(2, b)], limit=9, pending="ab", missing=[1])
        self.step(2, events=[event(1, a)], limit=9, pending="a", confirmed="b")
        self.step(3, snap=snapshot(3, b, removal("a", 2)), limit=9, deleted="a", confirmed="b")

    def test_old_echoes_do_not_roll_back_acknowledged_revision(self):
        a = record("a", "a", 1)
        b = record("a", "b", 2)
        self.step(0, ops=[add("a", "a")], limit=1, sent=[a], confirmed="a")
        self.step(0, ops=[edit("a", "b")], limit=1, sent=[b], confirmed="a")
        self.step(1, events=[event(1, a)], ops=[delete("a")], limit=1,
                  sent=[removal("a", 3)], deleted="a")
        self.step(2, events=[event(2, b)], ops=[add("a", "ignore")], deleted="a")
        self.step(4, events=[event(4, record("a", "back", 4)), event(3, removal("a", 3))],
                  confirmed="a")
        self.step(4, ops=[edit("a", "")], limit=1, sent=[record("a", "", 5)], confirmed="a")

    def test_lost_edit_does_not_consume_limit_while_waiting(self):
        self.step(5, snap=snapshot(5, record("a", "A", 5)), confirmed="a")
        update = record("a", "new", 6)
        self.step(5, ops=[edit("a", "new")], limit=1, lose_ack=True, sent=[update], pending="a")
        self.step(5, ops=[add("b", "B")], limit=1, sent=[record("b", "B", 1)],
                  confirmed="b", pending="a")
        self.step(6, events=[event(6, update), event(8, removal("c", 2))],
                  limit=1, confirmed="ab", missing=[7])
        self.step(8, events=[event(7, record("b", "B", 1))], confirmed="ab", deleted="c")

    def test_external_removal_restore_and_delete_conflict(self):
        self.step(4, snap=snapshot(4, *(record(k, k, 1) for k in "xyzd")), confirmed="xyzd")
        self.step(8, ops=[edit("x", "X"), edit("y", "Y"), delete("z"), delete("d")],
                  events=[event(8, record("d", "other", 2)), event(7, removal("z", 2)),
                          event(5, removal("x", 2)), event(6, removal("y", 2))],
                  conflict="xyd", deleted="z")
        self.step(12, ops=[resolve("x", "local"), resolve("y", "remote"),
                           resolve("d", "local"), add("z", "ignore")],
                  events=[event(9, record("x", "back", 3)), event(10, removal("x", 4)),
                          event(11, record("z", "new", 3)), event(12, record("d", "D", 3))],
                  limit=9, sent=[record("x", "X", 5), removal("d", 4)],
                  confirmed="xz", deleted="yd")
        self.step(12, limit=9, confirmed="xz", deleted="yd")

    def test_compare_final_values_and_recheck_deferred_resolution(self):
        self.step(1, events=[event(1, record("a", "A", 1))], confirmed="a")
        self.step(4, ops=[edit("a", "mine"), add("b", "B")],
                  events=[event(2, record("a", "mine", 2)), event(3, record("a", "A", 3)),
                          event(4, removal("b", 2))], conflict="ab")
        self.step(5, ops=[resolve("a", "local")],
                  events=[event(5, record("b", "B", 3))], confirmed="b", pending="a")
        self.step(6, events=[event(6, removal("a", 4))], limit=9, conflict="a", confirmed="b")
        self.step(7, ops=[resolve("a", "remote")], events=[event(7, record("a", "R", 5))],
                  confirmed="ab")
        self.step(7, ops=[edit("a", "changed"), edit("a", "R"), add("c", "C"), delete("c")],
                  limit=3, lose_ack=True, confirmed="ab", deleted="c")

    def test_v1_migration_uses_snapshot_before_tail(self):
        self.invoke(add=[{"id": k, "text": k} for k in "zabc"], remote=[],
                    limit=1, lose_ack=True)
        self.step(11, snap=snapshot(10, record("q", "Q", 1), removal("b", 2),
                                    record("z", "z", 1), record("f", "F", 1), record("a", "a", 2)),
                  ops=[edit("z", "local"), edit("a", "new"), add("x", "x")],
                  events=[event(11, record("z", "remote", 2))],
                  confirmed="qf", conflict="zb", pending="acx")
        self.step(11, ops=[resolve("z", "local"), resolve("b", "remote")], limit=10,
                  sent=[record("z", "local", 3), record("a", "new", 3),
                        record("c", "c", 1), record("x", "x", 1)],
                  confirmed="zacxqf", deleted="b")

    def test_v2_migration_preserves_dirty_bases_and_conflicts(self):
        original = [record(k, k, 2) for k in "dzab"]
        self.invoke(version=2, ops=[add(k, k) for k in "dzabp"], remote=original,
                    limit=0, lose_ack=False)
        prior = self.invoke(version=2, ops=[delete("d"), edit("z", "Z"), edit("a", "A"),
                                           delete("b"), add("y", "Y"), delete("y")],
                            remote=[original[0], record("z", "z4", 4), *original[2:]],
                            limit=1, lose_ack=True)
        self.assertEqual(prior["sent"], [removal("d", 3)])
        self.assertEqual(prior["conflict"], ["z"])
        self.step(20, snap=snapshot(20, removal("r", 1), record("q", "q", 1), removal("d", 3),
                                    record("b", "other", 3), record("z", "z5", 5), original[2]),
                  ops=[add("x", "x"), add("d", "ignored")],
                  confirmed="q", pending="apx", deleted="dyr", conflict="zb")
        self.step(21, ops=[resolve("z", "local"), resolve("b", "remote")],
                  events=[event(21, record("z", "z6", 6))], limit=10,
                  sent=[record("z", "Z", 7), record("a", "A", 3),
                        record("p", "p", 1), record("x", "x", 1)],
                  confirmed="zabpxq", deleted="dyr")


if __name__ == "__main__":
    unittest.main()
