import io
import json
import os
import socket
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import bench
import isolated
import relay
from measure import collect


class ControllerTests(unittest.TestCase):
    def test_schedule(self):
        sla = bench.select(SimpleNamespace(task="sla", method=None, repeat="1"))
        self.assertEqual([r["run"] for r, _ in sla], ["R02", "R03", "R04", "R12"])
        bodies = {r["method"]: t.split("## Выполнение".encode())[0] for r, t in sla}
        self.assertEqual(bodies["text"], bodies["speckit"])
        self.assertEqual(bodies["text"], bodies["openspec"])
        self.assertNotEqual(bodies["brief"], bodies["text"])
        self.assertEqual(
            len(bench.select(SimpleNamespace(task="all", method=None, repeat="all"))),
            36,
        )

    def test_reject_incomplete_usage(self):
        events = [
            b'{"type":"turn.started"}',
            b'{"type":"turn.completed","usage":{"input_tokens":10,"cached_input_tokens":4,"output_tokens":5}}',
        ]
        self.assertTrue(collect(events)["usage_complete"])
        for bad in (
            events[:1],
            events + events[:1],
            events + [b"invalid"],
            [events[0], events[1].replace(b":4", b":40")],
        ):
            self.assertIsNone(collect(bad)["input_tokens"])

    def test_unsafe_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i, filename in enumerate(
                ("../outside", "/absolute", ".git/config", "link")
            ):
                blob = io.BytesIO()
                with tarfile.open(fileobj=blob, mode="w") as archive:
                    info = tarfile.TarInfo(filename)
                    if filename == "link":
                        info.type = tarfile.SYMTYPE
                        info.linkname = "elsewhere"
                    archive.addfile(info)
                with self.assertRaises(ValueError):
                    isolated.unpack(blob.getvalue(), Path(tmp) / str(i))

    def test_spec_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp)
            for method, files in [
                (
                    "speckit",
                    ["specs/test/" + f for f in ("spec.md", "plan.md", "tasks.md")],
                ),
                (
                    "openspec",
                    [
                        "openspec/changes/test/" + f
                        for f in (
                            "proposal.md",
                            "design.md",
                            "tasks.md",
                            "specs/test/spec.md",
                        )
                    ],
                ),
            ]:
                for f in files:
                    p = app / f
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text("test")
                self.assertEqual(bench.artifact_check(app, method), "present")
                p.write_text(" ")
                self.assertEqual(bench.artifact_check(app, method), "review")

    def test_failed_tests_and_missing_documents(self):
        opts = SimpleNamespace(
            offline=False, cases=None, task="sla", method="openspec", repeat="1"
        )
        row, task = bench.select(opts)[0]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.py").write_text("print('{}')")
            with (
                patch("isolated.container") as box,
                patch("isolated.execute", return_value={"status": "ok"}),
                patch("isolated.snapshot", return_value=root),
                patch("bench.check_solution") as check,
            ):
                box.return_value.__enter__.return_value = ("name", "socket")
                for passed, expected in [(0, "failed_tests"), (8, "review")]:
                    check.return_value = {"passed": passed, "total": 8}
                    result = bench.trial(opts, row, task, root / str(passed), "image")
                    self.assertEqual(result["status"], expected)
                    self.assertEqual(result["artifact_check"], "review")

    def test_live_requires_key(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(
                sys,
                "argv",
                [
                    "bench",
                    "live",
                    "--model",
                    "example",
                    "--cases",
                    "../cases",
                    "--results",
                    "../run",
                ],
            ),
            patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            with self.assertRaises(SystemExit):
                bench.main()
            self.assertIn("OPENAI_API_KEY", err.getvalue())


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.body = {
            "model": "demo",
            "reasoning": {"effort": "medium"},
            "stream": True,
            "input": [],
        }

    def test_rejected_fields(self):
        self.assertTrue(relay.allowed(self.body, "demo", "medium"))
        for change in (
            {"model": "other"},
            {
                "input": [
                    {
                        "type": "message",
                        "content": [{"type": "input_file", "file_id": "file-test"}],
                    }
                ]
            },
            {"reasoning": {"effort": "high"}},
            {"stream": False},
            {"tools": [{"type": "web_search"}]},
            {"tools": [{"type": "namespace", "tools": [{"type": "mcp"}]}]},
            {"tools": [{"type": "tool_search", "execution": "server"}]},
        ):
            self.assertFalse(relay.allowed({**self.body, **change}, "demo", "medium"))

    def post(self, path):
        data = json.dumps(
            {**self.body, "store": True, "previous_response_id": "other"}
        ).encode()
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(3)
            sock.connect(str(path))
            sock.sendall(
                f"POST /v1/responses HTTP/1.0\r\nAuthorization: Bearer client\r\nContent-Length: {len(data)}\r\n\r\n".encode()
                + data
            )
            with sock.makefile("rb") as reply:
                return reply.read()

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-only-key"})
    @patch("relay.http.client.HTTPSConnection")
    def test_host_accounting_and_limits(self, connect):
        response = connect.return_value.getresponse.return_value
        response.status = 200
        response.__iter__.side_effect = lambda: io.BytesIO(
            b"".join(relay.offline_events(False))
        )
        for calls, tokens in ((1, 999), (10, 100)):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "test.sock"
                with relay.relay(
                    path, "demo", "medium", False, 60, calls, tokens
                ) as server:
                    reply = self.post(path)
                    self.assertIn(b"transport-ok", reply)
                    self.assertNotIn(b"test-only-key", reply)
                    self.assertIn(b"429", self.post(path))
                    self.assertEqual((server.calls, server.total), (1, 110))
                    connect.assert_called_once_with("api.openai.com", timeout=180)
                    method, route, data, headers = (
                        connect.return_value.request.call_args.args
                    )
                    self.assertEqual((method, route), ("POST", "/v1/responses"))
                    self.assertEqual(headers["Authorization"], "Bearer test-only-key")
                    self.assertEqual(json.loads(data), {**self.body, "store": False})
                    connect.reset_mock()
                self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
