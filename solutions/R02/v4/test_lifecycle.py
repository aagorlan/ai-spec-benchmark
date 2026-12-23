import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lifecycle import snapshot


def opening(at="2027-01-04T09:00"):
    return {
        "at": at, "team": "A", "priority": "P2",
        "teams": {"A": {"tariff": "standard"}, "B": {"tariff": "premium"}},
        "limits": {"P2": [30, 120, 240], "P1": [10, 30, 60]},
    }


def event(clock, op, **args):
    return {"at": "2027-01-04T" + clock, "op": op, **args}


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workdir = temp.name

    def query(self, ticket, clock, *events, **kwargs):
        request = dict(version=4, id=ticket, as_of="2027-01-04T" + clock,
                       events=events, **kwargs)
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("main.py").resolve())],
            cwd=self.workdir, input=json.dumps(request, ensure_ascii=False),
            encoding="utf-8", capture_output=True, check=True,
        )
        return json.loads(result.stdout)

    def test_example_future_events_and_independent_histories(self):
        name = "../заявка/№1"
        result = self.query(name, "09:40", event("09:15", "reply"),
                            event("10:00", "close"), open=opening())
        self.assertEqual(result, {
            "used": [15, 40, 40], "remaining": [15, 80, 200],
            "state": ["done", "running", "running"],
            "breached": [False, False, False], "team": "A", "priority": "P2",
        })
        other = self.query("заявка/№1", "10:00", open=opening("2027-01-04T09:30"))
        self.assertEqual(other["used"], [30, 30, 30])
        self.assertEqual(self.query(name, "11:00")["used"], [15, 60, 60])
        past = self.query(name, "09:00", event("10:00", "priority", priority="P1"),
                          event("10:00", "reopen"))
        self.assertEqual(past["state"], ["running"] * 3)
        self.assertEqual(past["priority"], "P2")
        self.assertEqual(past["breached"], [False] * 3)
        later = self.query(name, "10:00")
        self.assertEqual(later["state"], ["done", "running", "running"])
        self.assertEqual(later["remaining"], [15, -30, 0])
        self.assertEqual(later["breached"], [False, True, False])
        self.assertEqual(self.query("заявка/№1", "10:00"), other)


class LifecycleTests(unittest.TestCase):
    def test_pause_frozen_limits_and_same_minute_priority_reversal(self):
        events = [
            event("09:30", "reply"), event("09:30", "restore"),
            event("10:01", "wait"), event("10:12", "priority", priority="P1"),
            event("10:12", "priority", priority="P2"),
        ]
        paused = snapshot(opening(), events, "2027-01-04T10:12")
        self.assertEqual(paused["state"], ["done", "done", "paused"])
        self.assertEqual(paused["used"], [30, 30, 61])
        self.assertEqual(paused["remaining"], [0, 90, 179])
        self.assertEqual(paused["breached"], [False, False, True])
        events += [event("10:30", "close"), event("10:31", "reopen")]
        later = snapshot(opening(), events, "2027-01-04T10:41")
        self.assertEqual(later["used"], [30, 40, 71])
        self.assertEqual(later["breached"], [False, False, True])

    def test_breach_checked_before_limit_increases(self):
        ticket = opening()
        ticket["priority"] = "P1"
        events = [event("09:11", "priority", priority="P2"), event("09:11", "close")]
        result = snapshot(ticket, events, "2027-01-04T10:00")
        self.assertEqual(result["breached"], [True, False, False])
        self.assertEqual(result["remaining"], [19, 109, 229])

    def test_wait_resume_and_multiple_transfers(self):
        ticket = opening("2027-01-04T17:50")
        ticket["teams"]["C"] = {"tariff": "extended", "calendar": {"2027-01-04": None}}
        events = [
            event("18:03", "wait"), event("18:10", "transfer", team="C"),
            event("21:50", "resume"), event("22:30", "transfer", team="B"),
        ]
        result = snapshot(ticket, events, "2027-01-04T23:00")
        self.assertEqual(result["used"], [270, 270, 50])
        self.assertEqual(result["team"], "B")
        self.assertEqual(result["state"], ["running"] * 3)
        self.assertEqual(result["breached"], [True, True, False])

    def test_custom_calendar_and_distributed_team(self):
        ticket = opening()
        ticket["teams"]["A"] = {
            "holidays": ["2027-01-04"], "calendar": {"2027-01-04": ["09:03", "09:10"]},
        }
        ticket["teams"]["B"] = {
            "tariff": "premium", "calendar": {"2027-01-04": None},
            "centers": [
                {"id": "east", "offset": 840, "tariffs": ["premium"], "week": {},
                 "holidays": ["2027-01-04"],
                 "calendar": {"2027-01-04": [["23:30", "24:00"]]}},
                {"id": "west", "offset": -60, "tariffs": ["premium"],
                 "week": {"1": [["08:45", "09:15"]]}},
                {"id": "other", "offset": 0, "tariffs": ["standard"],
                 "week": {"1": [["00:00", "24:00"]]}},
            ],
        }
        events = [event("09:20", "transfer", team="B"), event("09:50", "reply")]
        result = snapshot(ticket, events, "2027-01-04T11:00")
        self.assertEqual(result["used"], [27, 52, 52])

    def test_closed_centers_do_not_change_state(self):
        ticket = opening()
        ticket["teams"]["A"] = {"centers": [
            {"id": "A", "offset": 0, "tariffs": ["standard"], "week": {}}
        ]}
        result = snapshot(ticket, [], "2027-01-05T12:00")
        self.assertEqual(result["used"], [0, 0, 0])
        self.assertEqual(result["state"], ["running"] * 3)
