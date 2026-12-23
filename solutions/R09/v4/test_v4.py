"""Run each request in a fresh CLI process, with a directory per node."""

import tempfile
import unittest

import test_v2
from test_v2 import add, delete, edit, row
from test_v3 import event, snapshot, tomb


def write(key, note="n", **fields):
    return dict(key=key, id=note, set=fields)


def remove(key, note="n"):
    return dict(key=key, id=note, delete=True)


def record(note="n", **fields):
    return dict(id=note, fields=fields)


class PeerTest(unittest.TestCase):
    request = test_v2.SyncTests.request

    def setUp(self):
        self.nodes = {name: self.enterContext(tempfile.TemporaryDirectory())
                      for name in "ABC"}
        self.cwd = self.nodes["A"]

    def run_peer(self, node="A", receive=(), ops=(), **extra):
        self.cwd = self.nodes[node]
        return self.request(version=4, node=node, receive=receive, ops=ops, **extra)


class ExchangeTests(PeerTest):
    def test_example_and_restart(self):
        op = write("a1", title="T", text="X")
        expected = dict(records=[record(title=["T"], text=["X"])],
                        deleted=[], send=[dict(op, seen=[])])
        self.assertEqual(self.run_peer(ops=[op]), expected)
        self.assertEqual(self.run_peer(), expected)
        self.assertEqual(self.run_peer("B"), dict(records=[], deleted=[], send=[]))

    def test_partial_delivery_and_relay(self):
        old = write("z", title="雪", text="old")
        update = write("b", text="new")
        messages = self.run_peer(ops=[old, update])["send"]
        self.assertEqual(messages, [dict(update, seen=["z"]), dict(old, seen=[])])
        partial = self.run_peer("B", [messages[0]])
        self.assertEqual(partial["records"], [record(text=["new"])])
        other = write("a", "m", title="M")
        local = write("c", text="")
        later = write("d", text="last")
        relay = self.run_peer("B", ops=[other, local, later])
        self.assertEqual(relay["send"], [
            dict(other, seen=[]), messages[0], dict(local, seen=["b", "z"]),
            dict(later, seen=["b", "c", "z"])])
        full = self.run_peer("B", messages * 2)
        self.assertEqual(full["records"],
                         [record("m", title=["M"]), record(title=["雪"], text=["last"])])
        self.assertEqual(full["send"], relay["send"] + [messages[1]])
        self.assertEqual(self.run_peer("C", full["send"][::-1]), full)
        self.assertEqual(self.run_peer("A", full["send"]), full)


class FieldTests(PeerTest):
    def test_equal_writes_keep_both_keys(self):
        a = dict(write("a", text="x", title="雪"), seen=[])
        b = dict(write("b", text="x", title="A"), seen=[])
        c = dict(write("c", text=""), seen=["a"])
        result = self.run_peer(receive=[b, a, c, b])
        self.assertEqual(result["records"], [record(title=["A", "雪"], text=["", "x"])])
        chosen = write("e", title="T")
        final = self.run_peer(ops=[chosen])
        self.assertEqual(final, dict(
            records=[record(title=["T"], text=["", "x"])], deleted=[],
            send=[a, b, c, dict(chosen, seen=["a", "b", "c"])]))

    def test_concurrent_delete_and_restore(self):
        initial = self.run_peer(ops=[write("a", text="T", title="H")])["send"]
        updates = self.run_peer("B", initial, [write("b", text="")])
        self.run_peer(ops=[remove("d"), remove("e", "z"), remove("f", "a")])
        merged = self.run_peer(receive=updates["send"])
        self.assertEqual(merged["deleted"], ["a", "z"])
        self.assertEqual(merged["records"], [record(text=[None, ""])])
        self.assertEqual(self.run_peer("B", merged["send"]), merged)
        clean = self.run_peer(ops=[remove("g")])
        self.assertEqual(clean["records"], [])
        self.assertEqual(clean["deleted"], ["a", "n", "z"])
        self.assertIn(dict(remove("g"), seen=["a", "b", "d"]), clean["send"])
        revived = self.run_peer(ops=[write("h", title="back")])
        self.assertEqual(revived["records"], [record(title=["back"])])
        self.assertEqual(self.run_peer("C", revived["send"][::-1]), revived)

    def test_late_delete_reaches_only_unwritten_field(self):
        later = dict(write("b", title="t"), seen=["a"])
        parallel = dict(write("c", text="X", title="C"), seen=[])
        self.run_peer(receive=[later, parallel])
        result = self.run_peer(receive=[dict(remove("a"), seen=[])])
        self.assertEqual(result["records"], [record(text=[None, "X"], title=["C", "t"])])
        resolved = self.run_peer(ops=[write("d", text="X")])
        self.assertEqual(resolved["records"], [record(text=["X"], title=["C", "t"])])


class MigrationTests(PeerTest):
    def v3(self, ops=(), events=(), **options):
        request = dict(version=3, ops=ops, events=events, limit=0, lose_ack=False)
        return self.request(**(request | options))

    def test_final_snapshot_closes_gap_and_preserves_intentions(self):
        original = [row(k, "old", 1) for k in "abcde"]
        self.v3(snapshot=snapshot(5, *original))
        queued = self.v3(
            [edit("a", "A"), delete("b"), delete("c"), edit("d", "D"),
             add("x", ""), add("y", "cancel"), delete("y")],
            [event(7, tomb("d", 2))])
        self.assertEqual(queued["missing"], [6])
        final = snapshot(8, *original[:2], row("c", "C", 2), tomb("d", 2),
                         original[4], tomb("f", 1))
        result = self.run_peer(final=final)
        self.assertEqual(result, dict(
            records=[record("a", text=["A"]), record("c", text=[None, "C"]),
                     record("d", text=[None, "D"]), record("e", text=["old"]),
                     record("x", text=[""])],
            deleted=["b", "f"],
            send=[dict(write("base/a", "a", text="old"), seen=[]),
                  dict(write("base/b", "b", text="old"), seen=[]),
                  dict(write("base/c", "c", text="C"), seen=[]),
                  dict(remove("base/d", "d"), seen=[]),
                  dict(write("base/e", "e", text="old"), seen=[]),
                  dict(remove("base/f", "f"), seen=[]),
                  dict(write("local/A/a", "a", text="A"), seen=["base/a"]),
                  dict(remove("local/A/b", "b"), seen=["base/b"]),
                  dict(remove("local/A/c", "c"), seen=[]),
                  dict(write("local/A/d", "d", text="D"), seen=[]),
                  dict(write("local/A/x", "x", text=""), seen=[])]))
        self.assertEqual(self.run_peer(), result)
        self.assertEqual(self.run_peer("B", result["send"]), result)

    def test_lost_ack_and_common_base_before_receive_and_ops(self):
        old = row("n", "old", 1)
        self.v3([add("n", "old")], limit=1, lose_ack=True)
        final = snapshot(2, row("n", "new", 2))
        peer = dict(write("local/B/n", text="B"), seen=["base/n"])
        own = write("z", title="T")
        result = self.run_peer(receive=[peer], ops=[own], final=final)
        self.assertEqual(result, dict(
            records=[record(title=["T"], text=["B"])], deleted=[],
            send=[dict(write("base/n", text="new"), seen=[]), peer,
                  dict(own, seen=["base/n", "local/B/n"])]))
        self.cwd = self.nodes["B"]
        self.v3(snapshot=snapshot(1, old))
        self.v3(events=[event(2, row("n", "new", 2))])
        self.v3([edit("n", "B")])
        self.assertEqual(self.run_peer("B", result["send"], final=final), result)

    def test_prior_conflict_can_disappear(self):
        self.v3(snapshot=snapshot(1, row("n", "start", 1)))
        conflict = self.v3([edit("n", "local")], [event(2, row("n", "other", 2))])
        self.assertEqual(conflict["conflict"], ["n"])
        result = self.run_peer(final=snapshot(3, row("n", "local", 3)))
        self.assertEqual(result["send"], [dict(write("base/n", text="local"), seen=[])])


if __name__ == "__main__":
    unittest.main()
