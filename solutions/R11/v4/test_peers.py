"""Exercise the CLI in persistent, separate peer directories."""

import json
import subprocess
import sys
import tempfile
import unittest

from test_main import SCRIPT
from test_events import event, snapshot
from test_versioned import add, delete, edit, record, removal


def write(key, note_id="n", **fields):
    op = {"set": fields} if fields else {"delete": True}
    return {"key": key, "id": note_id, **op}


def message(op, *seen):
    return {**op, "seen": list(seen)}


def visible(note_id="n", **fields):
    return {"id": note_id, "fields": fields}


def result(send=(), records=(), deleted=()):
    return {"records": list(records), "deleted": list(deleted), "send": list(send)}


class PeerTests(unittest.TestCase):
    def setUp(self):
        self.dirs = {}

    def request(self, device, **data):
        if device not in self.dirs:
            self.dirs[device] = self.enterContext(tempfile.TemporaryDirectory())
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPT)], cwd=self.dirs[device],
            input=json.dumps(data, ensure_ascii=False), capture_output=True,
            encoding="utf-8", check=True,
        )
        self.assertEqual(proc.stderr, "")
        return json.loads(proc.stdout)

    def sync(self, node="A", receive=(), ops=(), **kwargs):
        return self.request(node, version=4, node=node, receive=receive,
                            ops=ops, **kwargs)

    def test_example_and_restart(self):
        self.assertEqual(self.sync(), result())
        a = write("a1", title="T", text="X")
        expected = result([message(a)], [visible(title=["T"], text=["X"])])
        self.assertEqual(self.sync(ops=[a]), expected)
        self.assertEqual(self.sync(), expected)

    def test_dependencies_before_delivery(self):
        b = message(write("b", title="Б"), "a")
        other = message(write("x", "z"))
        c, d = write("c", title=""), write("d", title="Г")
        history = [b, message(c, "a", "b"), message(d, "a", "b", "c"), other]
        self.assertEqual(self.sync(receive=[other, b, b], ops=[c, d]),
                         result(history, [visible(title=["Г"])], ["z"]))
        a = message(write("a", text="А", title="А"))
        expected = result([a, *history], [visible(title=["Г"], text=["А"])], ["z"])
        self.assertEqual(self.sync(receive=[a, b]), expected)
        self.assertEqual(self.sync("B", [*reversed(history), a, a]), expected)
        self.assertEqual(self.sync("C", self.sync("B")["send"]), expected)

    def test_concurrent_equal_values_and_resolution(self):
        a = message(write("a", text="A"))
        b = message(write("b", text="B"))
        c = message(write("c", text="A"))
        d = write("d", title="T")
        history = [a, b, c, message(d, "a", "b", "c")]
        self.assertEqual(self.sync(receive=[c, a, b], ops=[d]),
                         result(history, [visible(title=["T"], text=["A", "B"])]))
        e = message(write("e", text=""), "a")
        self.assertEqual(self.sync(receive=[e]), result(
            [*history, e], [visible(title=["T"], text=["", "A", "B"])]))
        f = write("f", text="OK")
        resolved = result([*history, e, message(f, *"abcde")],
                          [visible(title=["T"], text=["OK"])])
        self.assertEqual(self.sync(ops=[f]), resolved)
        self.assertEqual(self.sync(receive=[a, c, e]), resolved)

    def test_delete_race_and_partial_revival(self):
        a, b = write("a"), write("b", title="T")
        left = self.sync(ops=[a])
        right = self.sync("B", ops=[b])
        race = result([message(a), message(b)], [visible(title=[None, "T"])])
        self.assertEqual(self.sync("B", left["send"]), race)
        self.assertEqual(self.sync(receive=right["send"]), race)
        c = write("c", text="x")
        history = [*race["send"], message(c, "a", "b")]
        self.assertEqual(self.sync(ops=[c]), result(
            history, [visible(title=[None, "T"], text=["x"])]))
        d = write("d")
        self.assertEqual(self.sync(ops=[d]), result(
            [*history, message(d, "a", "b", "c")], deleted=["n"]))

    def test_lexical_order_and_empty_strings(self):
        ops = [write("2", "2"), write("10", "10"), write("Я", "я", text="я"),
               write("a", "", title=""), write("b", "я"), write("c", "я", text="Z")]
        self.assertEqual(self.sync(receive=list(map(message, ops))), result(
            [message(ops[i]) for i in [1, 0, 3, 4, 5, 2]],
            [visible("", title=[""]), visible("я", text=[None, "Z", "я"])], ["10", "2"]))

    def v3(self, node="A", ops=(), events=(), limit=0, lose_ack=False, **kwargs):
        return self.request(node, version=3, ops=ops, events=events,
                            limit=limit, lose_ack=lose_ack, **kwargs)

    def test_empty_upgrade(self):
        self.v3()
        self.assertEqual(self.sync(), result())

    def test_final_covers_gap_and_lost_ack(self):
        self.v3(ops=[add("x")], limit=1, lose_ack=True)
        gap = self.v3(events=[event(3, removal("y", 2))])
        self.assertEqual(gap["missing"], [1, 2])
        final = snapshot(3, removal("y", 2), record("x"))
        expected = result([message(write("base/x", "x", text="x")),
                           message(write("base/y", "y"))],
                          [visible("x", text=["x"])], ["y"])
        self.assertEqual(self.sync(final=final), expected)
        self.assertEqual(self.sync(), expected)

    def test_mixed_migration(self):
        self.v3(snapshot=snapshot(5, *(record(k) for k in "abcde")))
        self.v3(ops=[edit("a", "A"), edit("b", "B"), delete("c"), delete("d"),
                     edit("e", "E"), add("f"), add("g"), delete("g")],
                events=[event(6, record("b", "other", 2))])
        final = snapshot(9, record("a"), record("b", "new", 3), record("c"),
                         record("d", "D", 2), record("e", "E", 2))
        expected = result([
            message(write("base/a", "a", text="a")),
            message(write("base/b", "b", text="new")),
            message(write("base/c", "c", text="c")),
            message(write("base/d", "d", text="D")),
            message(write("base/e", "e", text="E")),
            message(write("local/A/a", "a", text="A"), "base/a"),
            message(write("local/A/b", "b", text="B")),
            message(write("local/A/c", "c"), "base/c"),
            message(write("local/A/d", "d")),
            message(write("local/A/f", "f", text="f")),
        ], [visible("a", text=["A"]), visible("b", text=["B", "new"]),
            visible("d", text=[None, "D"]), visible("e", text=["E"]),
            visible("f", text=["f"])], ["c"])
        self.assertEqual(self.sync(final=final), expected)
        self.assertEqual(self.sync("B", expected["send"]), expected)

    def test_shared_base_before_receive_and_ops(self):
        for node in "AB":
            self.v3(node, snapshot=snapshot(1, record("n")))
            self.v3(node, ops=[edit("n", node)])
        final = snapshot(2, removal("n", 2))
        a = self.sync(final=final)
        self.assertEqual(a["records"], [visible(text=[None, "A"])])
        title = write("z", title="T")
        expected = result([
            message(write("base/n")), message(write("local/A/n", text="A")),
            message(write("local/B/n", text="B")),
            message(title, "base/n", "local/A/n", "local/B/n"),
        ], [visible(title=["T"], text=[None, "A", "B"])])
        self.assertEqual(self.sync("B", a["send"], [title], final=final), expected)
        self.assertEqual(self.sync(receive=expected["send"]), expected)
