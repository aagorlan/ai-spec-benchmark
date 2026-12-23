"""Peer exchange via the CLI, using one persistent directory per node."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_v2 import PROGRAM, add, delete, edit, record, removal
from test_v3 import event, snapshot


def write(key, ident, **fields):
    return {"key": key, "id": ident, "set": fields}


def erase(key, ident):
    return {"key": key, "id": ident, "delete": True}


def message(op, *seen):
    return {**op, "seen": list(seen)}


def live(ident, **fields):
    return {"id": ident, "fields": fields}


class PeerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def invoke(self, device, **request):
        directory = self.root / device
        directory.mkdir(exist_ok=True)
        result = subprocess.run(
            [sys.executable, PROGRAM], cwd=directory, check=True, timeout=10,
            input=json.dumps(request, ensure_ascii=False), capture_output=True,
            encoding="utf-8",
        )
        return json.loads(result.stdout)

    def peer(self, node, receive=(), ops=(), **kwargs):
        return self.invoke(node, version=4, node=node, ops=ops, receive=receive, **kwargs)

    def test_partial_delivery_and_unseen_dependencies(self):
        first = write("z", "n", text="old", title="Т")
        second = write("a", "n", text="new")
        other = erase("d", "x")
        source = self.peer("A", ops=[first, other, second])
        self.assertEqual(source, dict(
            records=[live("n", text=["new"], title=["Т"])], deleted=["x"],
            send=[message(second, "z"), message(other), message(first)]))
        part = source["send"][:2]
        partial = self.peer("B", part + part)
        self.assertEqual(partial, dict(
            records=[live("n", text=["new"])], deleted=["x"], send=part))
        third = write("b", "n", text="")
        b = self.peer("B", ops=[third])
        self.assertEqual(b["send"][1], message(third, "a", "z"))
        c = self.peer("C", [b["send"][1]], [write("c", "n", text="end")])
        self.assertEqual(c["send"][1]["seen"], ["a", "b", "z"])
        merged = self.peer("C", source["send"][::-1])
        self.assertEqual(merged["records"], [live("n", title=["Т"], text=["end"])])
        self.assertEqual(self.peer("A", merged["send"]), merged)
        self.assertEqual(self.peer("B", merged["send"] * 2), merged)

    def test_concurrent_equal_writes_keep_separate_keys(self):
        a = self.peer("A", ops=[write("1", "x", title="A", text="b")])
        b = self.peer("B", ops=[write("2", "x", title="A", text="a")])
        self.assertEqual(self.peer("C", a["send"] + b["send"])["records"],
                         [live("x", title=["A"], text=["a", "b"])])
        removed = self.peer("A", ops=[erase("3", "x")])
        conflict = self.peer("C", removed["send"])
        self.assertEqual(conflict["records"],
                         [live("x", title=[None, "A"], text=[None, "a"])])
        resolved = self.peer("B", conflict["send"], [write("4", "x", title="B")])
        self.assertEqual(resolved["records"], [live("x", title=["B"], text=[None, "a"])])
        gone = self.peer("A", resolved["send"], [erase("5", "x")])
        self.assertEqual(gone["deleted"], ["x"])
        again = self.peer("C", gone["send"], [write("6", "x", text="")])
        self.assertEqual(again["records"], [live("x", text=[""])])
        self.assertEqual(again["send"][-1]["seen"], list("12345"))
        self.assertEqual(self.peer("B", again["send"]), again)

    def test_migration_with_gap_lost_ack_and_conflicts(self):
        originals = [record(k, k, 1) for k in "abcdef"]
        self.invoke("A", version=3, snapshot=snapshot(6, *originals), ops=[],
                    events=[], limit=0, lose_ack=False)
        prior = self.invoke("A", version=3, ops=[
            delete("a"), edit("b", "B"), edit("c", "C"), delete("d"),
            edit("e", "E"), delete("f"), add("g", ""), add("h", "H"), delete("h")
        ], events=[], limit=1, lose_ack=True)
        self.assertEqual(prior["sent"], [removal("a", 2)])
        pending = self.invoke("A", version=3, ops=[], limit=5, lose_ack=False,
                              events=[event(9, record("d", "R", 2))])
        self.assertEqual(pending["missing"], [7, 8])
        final = snapshot(11, removal("a", 2), originals[1], removal("c", 2),
                         record("d", "R", 2), record("e", "E", 2), originals[5],
                         removal("i", 2))
        migrated = self.peer("A", final=final)
        self.assertEqual(migrated, dict(
            records=[live("b", text=["B"]), live("c", text=[None, "C"]),
                     live("d", text=[None, "R"]), live("e", text=["E"]),
                     live("g", text=[""])],
            deleted=["a", "f", "i"],
            send=[
                message(erase("base/a", "a")), message(write("base/b", "b", text="b")),
                message(erase("base/c", "c")), message(write("base/d", "d", text="R")),
                message(write("base/e", "e", text="E")), message(write("base/f", "f", text="f")),
                message(erase("base/i", "i")),
                message(write("local/A/b", "b", text="B"), "base/b"),
                message(write("local/A/c", "c", text="C")), message(erase("local/A/d", "d")),
                message(erase("local/A/f", "f"), "base/f"),
                message(write("local/A/g", "g", text="")),
            ]))
        self.assertEqual(self.peer("A"), migrated)
        self.invoke("B", version=3, snapshot=snapshot(6, *originals),
                    ops=[add("b", "own")], events=[], limit=0, lose_ack=False)
        joined = self.peer("B", migrated["send"], [write("new", "b", text="ok")], final=final)
        self.assertEqual(joined["send"][-1]["seen"], ["base/b", "local/A/b", "local/B/b"])
        self.assertEqual(joined["records"][0], live("b", text=["ok"]))
        self.assertEqual(self.peer("A", joined["send"]), joined)


if __name__ == "__main__":
    unittest.main()
