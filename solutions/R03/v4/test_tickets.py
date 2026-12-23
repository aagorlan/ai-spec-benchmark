import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).with_name("main.py").resolve()
DAY = "2027-01-04T"
OPEN = {
    "at": DAY + "09:00", "team": "A", "priority": "P2",
    "teams": {"A": {"tariff": "standard"}, "B": {"tariff": "premium"}},
    "limits": {"P2": [30, 120, 240], "P1": [10, 30, 60]},
}


def event(at, op, **args):
    return {"at": DAY + at, "op": op, **args}


class TicketTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name

    def query(self, time, events=(), opening=None, key="x"):
        data = {"version": 4, "id": key, "events": events, "as_of": DAY + time}
        if opening is not None:
            data["open"] = opening
        result = subprocess.run(
            [sys.executable, SCRIPT], input=json.dumps(data, ensure_ascii=False),
            cwd=self.directory, capture_output=True, encoding="utf-8", timeout=5,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def test_example(self):
        self.assertEqual(self.query("09:40", [event("09:15", "reply")], OPEN), {
            "used": [15, 40, 40], "remaining": [15, 80, 200],
            "state": ["done", "running", "running"], "breached": [False] * 3,
            "team": "A", "priority": "P2",
        })

    def test_history(self):
        before = self.query("09:10", [event("09:15", "reply")], OPEN)
        self.assertEqual(before["used"], [10] * 3)
        self.assertEqual(before["state"], ["running"] * 3)
        self.query("09:00", opening=OPEN, key="../другая")
        self.assertEqual(self.query("09:15")["state"][0], "done")
        self.assertEqual(self.query("09:10"), before)
        self.assertEqual(self.query("09:31", key="../другая")["remaining"][0], -1)
        self.assertEqual(self.query("09:31")["remaining"][0], 15)

    def test_limits_and_off_hours(self):
        opened = {**OPEN, "at": DAY + "08:00"}
        self.assertEqual(self.query("08:50", opening=opened)["used"], [0] * 3)
        self.assertEqual(self.query("09:30")["breached"], [False] * 3)
        self.assertEqual(self.query("09:31")["breached"], [True, False, False])
        self.assertEqual(self.query("09:00")["breached"], [False] * 3)

    def test_wait_restore_resume_close_then_reopen(self):
        actions = [
            event("09:05", "wait"), event("09:07", "restore"),
            event("09:10", "resume"), event("09:10", "close"),
            event("09:20", "reopen"),
        ]
        paused = self.query("09:09", actions, OPEN)
        self.assertEqual(paused["state"], ["running", "done", "paused"])
        self.assertEqual(paused["used"], [9, 7, 5])
        self.assertEqual(self.query("09:10")["state"], ["done"] * 3)
        active = self.query("09:22")
        self.assertEqual(active["used"], [10, 9, 7])
        self.assertEqual(active["state"], ["done", "running", "running"])

    def test_resume_and_close_clear_pause(self):
        actions = [
            event("09:00", "wait"), event("09:05", "resume"),
            event("09:08", "wait"), event("09:09", "close"),
        ]
        self.assertEqual(self.query("09:30", actions, OPEN)["used"], [9, 9, 3])
        reopened = self.query("09:11", [event("09:09", "reopen")])
        self.assertEqual(reopened["used"], [9, 11, 5])
        self.assertEqual(reopened["state"], ["done", "running", "running"])

    def test_priority_and_event_order(self):
        actions = [
            event("09:15", "priority", priority="P1"),
            event("09:15", "priority", priority="P2"),
        ]
        status = self.query("09:15", actions, {**OPEN, "limits": {
            "P1": [10] * 3, "P2": [30] * 3,
        }})
        self.assertEqual(status["breached"], [True] * 3)
        self.assertEqual(status["remaining"], [15] * 3)
        self.assertEqual(self.query("09:14")["breached"], [False] * 3)

    def test_frozen_limits_pause_and_reopen(self):
        actions = [
            event("09:12", "reply"), event("09:45", "restore"),
            event("10:05", "wait"), event("10:05", "priority", priority="P1"),
            event("10:10", "close"), event("10:30", "reopen"),
            event("10:30", "priority", priority="P2"),
        ]
        status = self.query("10:06", actions, OPEN)
        self.assertEqual(status["remaining"], [18, 75, -5])
        self.assertEqual(status["state"], ["done", "done", "paused"])
        self.assertEqual(status["breached"], [False, False, True])
        self.assertEqual(status["priority"], "P1")
        later = self.query("10:32")
        self.assertEqual(later["remaining"], [18, 73, 173])
        self.assertEqual(later["breached"], [False, True, True])

    def test_breach_before_limit_increase(self):
        status = self.query("09:11", [event("09:11", "priority", priority="P2")],
                            {**OPEN, "priority": "P1"})
        self.assertEqual(status["remaining"], [19, 109, 229])
        self.assertEqual(status["breached"], [True, False, False])

    def test_transfer(self):
        status = self.query("18:10", [event("18:05", "transfer", team="B")],
                            {**OPEN, "at": DAY + "17:55"})
        self.assertEqual(status["used"], [10] * 3)
        self.assertEqual(status["team"], "B")
        self.assertEqual(self.query("18:04")["team"], "A")

    def test_calendar_extended_and_distributed(self):
        teams = {
            "A": {"calendar": {"2027-01-04": ["21:40", "21:45"]},
                  "holidays": ["2027-01-04"]},
            "B": {"tariff": "extended", "calendar": {"2027-01-04": None}},
            "C": {"tariff": "premium", "centers": [
                {"id": "east", "offset": 120, "week": {}, "tariffs": ["premium"],
                 "holidays": ["2027-01-05"],
                 "calendar": {"2027-01-05": [["00:10", "00:20"]]}},
                {"id": "west", "offset": 0, "week": {"1": [["22:15", "22:25"]]},
                 "tariffs": ["premium"]},
                {"id": "other", "offset": 0, "week": {"1": [["00:00", "24:00"]]},
                 "tariffs": ["standard"]},
            ]},
        }
        actions = [event("21:50", "transfer", team="B"),
                   event("22:05", "transfer", team="C"), event("22:17", "reply")]
        status = self.query("22:40", actions, {**OPEN, "at": DAY + "21:30", "teams": teams})
        self.assertEqual(status["used"], [22, 30, 30])
        self.assertEqual(status["team"], "C")


if __name__ == "__main__":
    unittest.main()
