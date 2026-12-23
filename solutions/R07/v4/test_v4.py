"""Cross-process exchange, causal ordering and migration scenarios."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import main
from test_v2 import add, delete, edit, removal, row
from test_v3 import event, snapshot


def write(key, note_id="n", **fields):
    return {"key": key, "id": note_id, "set": fields} if fields else {
        "key": key, "id": note_id, "delete": True
    }


def message(op, *seen):
    return dict(op, seen=list(seen))


class VersionFourTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def invoke(self, node, version=4, **request):
        cwd = self.root / node
        cwd.mkdir(exist_ok=True)
        if version == 4:
            request = dict(node=node, receive=[], ops=[]) | request
        result = subprocess.run(
            [sys.executable, "-B", Path(main.__file__).resolve()],
            cwd=cwd, input=json.dumps(dict(request, version=version), ensure_ascii=False),
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_partial_delivery_future_dependencies_and_independent_fields(self):
        first = write("z", title="Т", text="old")
        second = write("a", text="new")
        third = write("c", title="title")
        history = self.invoke("A", ops=[first, second, third])["send"]
        a, c, z = history
        self.assertEqual(history, [message(second, "z"), message(third, "a", "z"),
                                   message(first)])
        local = write("b", title="")
        result = self.invoke("B", receive=[c, c], ops=[write("d", "other"), local])
        self.assertEqual(result, dict(
            records=[dict(id="n", fields=dict(title=[""]))], deleted=["other"],
            send=[message(local, "a", "c", "z"), c, message(write("d", "other"))]))
        late = self.invoke("B", receive=[z, c])
        self.assertEqual(late["records"][0]["fields"], dict(title=[""], text=["old"]))
        full = self.invoke("B", receive=[a, z, a])
        self.assertEqual(full["records"][0]["fields"], dict(title=[""], text=["new"]))
        self.assertEqual(self.invoke("A", receive=full["send"][::-1]), full)
        self.assertEqual(self.invoke("C", receive=full["send"]), full)
        self.assertEqual(self.invoke("C"), full)

    def test_parallel_delete_equal_values_resolution_and_revival(self):
        left = self.invoke("A", ops=[write("1", title="Я", text="same")])
        right = self.invoke("B", ops=[write("2", title="A", text="same")])
        deleted = self.invoke("C", ops=[write("3")])
        merged = self.invoke("D", receive=right["send"] + deleted["send"] + left["send"])
        self.assertEqual(merged["records"], [
            dict(id="n", fields=dict(title=[None, "A", "Я"], text=[None, "same"]))])
        # Only A's copy of "same" is superseded by this write.
        changed = self.invoke("A", ops=[write("4", text="new")])
        partial = self.invoke("D", receive=changed["send"], ops=[write("5", title="OK")])
        self.assertEqual(partial["records"][0]["fields"],
                         dict(title=["OK"], text=[None, "new", "same"]))
        self.assertEqual(partial["send"][-1]["seen"], ["1", "2", "3", "4"])
        gone = self.invoke("B", receive=partial["send"], ops=[write("6"), write("7", "a")])
        self.assertEqual(gone["deleted"], ["a", "n"])
        self.assertEqual(gone["records"], [])
        revived = self.invoke("C", receive=gone["send"],
                              ops=[write("8", text=""), write("9", "b", title="B")])
        self.assertEqual(revived["records"], [dict(id="b", fields=dict(title=["B"])),
                                               dict(id="n", fields=dict(text=[""]))])
        self.assertEqual(revived["deleted"], ["a"])

    def test_final_snapshot_closes_gap_and_confirms_lost_reply(self):
        original = [row(k, k, 1) for k in "abcdef"]
        self.invoke("A", 3, snapshot=snapshot(6, *original), events=[],
                    ops=[], limit=0, lose_ack=False)
        self.invoke("A", 3, ops=[edit("a", "sent")], events=[], limit=1, lose_ack=True)
        self.invoke("A", 3, ops=[edit("b", "local"), delete("c"), edit("d", "edit"),
                                  delete("e"), edit("f", "same"), add("g", ""),
                                  add("h", "cancel"), delete("h")],
                    events=[event(9, removal("d", 2))], limit=8, lose_ack=False)
        final = snapshot(12, row("a", "later", 3), original[1], original[2],
                         removal("d", 2), row("e", "remote", 2), row("f", "same", 2),
                         removal("z", 4))
        result = self.invoke("A", final=final)
        self.assertEqual(result["send"], [
            message(write("base/a", "a", text="later")),
            message(write("base/b", "b", text="b")),
            message(write("base/c", "c", text="c")),
            message(write("base/d", "d")),
            message(write("base/e", "e", text="remote")),
            message(write("base/f", "f", text="same")),
            message(write("base/z", "z")),
            message(write("local/A/b", "b", text="local"), "base/b"),
            message(write("local/A/c", "c"), "base/c"),
            message(write("local/A/d", "d", text="edit")),
            message(write("local/A/e", "e")),
            message(write("local/A/g", "g", text="")),
        ])
        self.assertEqual(result["deleted"], ["c", "z"])
        self.assertEqual(result["records"], [
            dict(id=k, fields=dict(text=values)) for k, values in
            [("a", ["later"]), ("b", ["local"]), ("d", [None, "edit"]),
             ("e", [None, "remote"]), ("f", ["same"]), ("g", [""])]])
        self.assertEqual(self.invoke("A"), result)

    def test_two_migrations_shared_base_and_existing_conflict(self):
        final = snapshot(2, row("n", "server", 2))
        for node in "AB":
            self.invoke(node, 3, events=[], ops=[add("n", node)],
                        snapshot=final, limit=1, lose_ack=False)
        first = self.invoke("A", final=final)
        resolve = write("r", text="resolved")
        second = self.invoke("B", final=final, receive=first["send"], ops=[resolve])
        self.assertEqual(second, dict(
            records=[dict(id="n", fields=dict(text=["resolved"]))], deleted=[],
            send=[message(write("base/n", text="server")),
                  message(write("local/A/n", text="A")),
                  message(write("local/B/n", text="B")),
                  message(resolve, "base/n", "local/A/n", "local/B/n")]))
        self.assertEqual(self.invoke("A", receive=second["send"]), second)


if __name__ == "__main__":
    unittest.main()
