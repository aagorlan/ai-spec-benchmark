import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import subscription


class SubscriptionTests(unittest.TestCase):
    def test_api_auth_rejected(self):
        client = subscription.Client(None)
        client.call = Mock(side_effect=[{}, {"account": {"type": "apiKey"}}])
        client.send = Mock()
        with self.assertRaisesRegex(RuntimeError, "Sign in"):
            client.prepare("demo", "medium")
        self.assertEqual(client.call.call_count, 2)

    def test_invalid_login_blocks_turn(self):
        client = subscription.Client(None)
        client.call = Mock(side_effect=RuntimeError("401 Unauthorized"))
        with self.assertRaisesRegex(RuntimeError, "authorization"):
            client.quota()

    def test_quota_in_percent(self):
        self.assertEqual(
            subscription.remaining(
                {
                    "primary": {
                        "usedPercent": 65,
                        "windowDurationMins": 300,
                        "resetsAt": 456,
                    },
                    "secondary": None,
                }
            ),
            {"primary": {"remaining_percent": 35, "minutes": 300, "reset": 456}},
        )

    def test_no_arbitrary_tools(self):
        with self.assertRaises(RuntimeError):
            subscription.command("sample", {"tool": "local_shell"})

    @patch("subscription.subprocess.run")
    def test_one_turn(self, run):
        run.return_value = SimpleNamespace(returncode=0, stdout=b"hello")
        client = Mock()
        client.call.return_value = {"turn": {"id": "a"}}

        def event(kind, **fields):
            return {
                "method": kind,
                "params": {"threadId": "t", "turnId": "a", **fields},
            }

        def counts(n):
            return event(
                "thread/tokenUsage/updated",
                tokenUsage={
                    "total": {
                        "inputTokens": n,
                        "outputTokens": 5,
                        "cachedInputTokens": 1,
                        "totalTokens": n + 5,
                    }
                },
            )

        client.read.side_effect = [
            counts(12),
            {
                "id": 5,
                **event(
                    "item/tool/call",
                    tool="project_shell",
                    arguments={"cmd": "cat TASK.md"},
                ),
            },
            counts(30),
            event("turn/completed", turn={"id": "a", "status": "completed"}),
        ]
        result = subscription.turn(
            client,
            "t",
            "box",
            SimpleNamespace(effort="medium", max_requests=2, max_tokens=100),
            io.StringIO(),
        )
        self.assertEqual(result["input_tokens"], 30)
        self.assertEqual(result["tool_calls"], 1)
        self.assertEqual(client.call.call_args.args[1]["environments"], [])
        self.assertEqual(
            run.call_args.args[0],
            ["docker", "exec", "-i", "box", "/bin/sh", "-c", "cat TASK.md"],
        )
