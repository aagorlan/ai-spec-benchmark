import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from lifecycle import snapshot

SCRIPT = Path(__file__).resolve().with_name("main.py")
DAY = "2027-01-04T"
OPEN = {
    "at": DAY + "09:00", "team": "A", "priority": "P2",
    "teams": {"A": {"tariff": "standard"}, "B": {"tariff": "premium"}},
    "limits": {"P2": [30, 120, 240], "P1": [10, 30, 60]},
}


def event(at, op, **options):
    return {"at": DAY + at, "op": op, **options}


class LifecycleTests(unittest.TestCase):
    def test_persistence_future_events_past_queries_and_equal_timestamps(self):
        with TemporaryDirectory() as workdir:
            def ask(key, at, events, **options):
                request = dict(version=4, id=key, as_of=DAY + at, events=events, **options)
                result = subprocess.run(
                    [sys.executable, "-B", str(SCRIPT)], cwd=workdir,
                    input=json.dumps(request, ensure_ascii=False),
                    encoding="utf-8", capture_output=True, check=True,
                )
                return json.loads(result.stdout)

            x = "../заявка"
            self.assertEqual(ask(x, "09:40", [
                event("09:15", "reply"), event("10:10", "wait"),
                event("10:10", "priority", priority="P1"),
            ], open=OPEN), {
                "used": [15, 40, 40], "remaining": [15, 80, 200],
                "state": ["done", "running", "running"],
                "breached": [False] * 3, "team": "A", "priority": "P2",
            })
            ask("заявка", "09:00", [event("09:00", "close")], open=OPEN)
            past = ask(x, "09:10", [
                event("10:10", "priority", priority="P2"), event("10:10", "resume"),
            ])
            self.assertEqual(past["state"], ["running"] * 3)
            self.assertEqual(past["used"], [10] * 3)
            self.assertEqual(ask(x, "10:11", []), {
                "used": [15, 71, 71], "remaining": [15, 49, 169],
                "state": ["done", "running", "running"],
                "breached": [False, True, True], "team": "A", "priority": "P2",
            })
            self.assertEqual(ask("заявка", "10:11", [])["used"], [0] * 3)
            self.assertEqual(ask(x, "09:30", [])["breached"], [False] * 3)

    def test_close_clears_pause_and_reopen_uses_current_limits(self):
        events = [
            event("09:30", "reply"), event("09:40", "restore"),
            event("09:50", "wait"), event("10:00", "close"),
            event("10:05", "priority", priority="P1"),
        ]
        closed = snapshot(OPEN, events, DAY + "10:10")
        self.assertEqual(closed["remaining"], [0, 80, 190])
        self.assertEqual(closed["breached"], [False] * 3)
        self.assertEqual(closed["state"], ["done"] * 3)
        events.append(event("10:10", "reopen"))
        self.assertEqual(snapshot(OPEN, events, DAY + "10:20"), {
            "used": [30, 50, 60], "remaining": [0, -20, 0],
            "state": ["done", "running", "running"],
            "breached": [False, True, False], "team": "A", "priority": "P1",
        })
        events += [
            event("10:21", "priority", priority="P2"),
            event("10:21", "close"), event("10:21", "reopen"),
        ]
        result = snapshot(OPEN, events, DAY + "10:21")
        self.assertEqual(result["breached"], [False, True, True])
        self.assertEqual(result["remaining"], [0, 69, 179])

    def test_wait_only_affects_resolution(self):
        events = [event("09:01", "wait"), event("09:31", "resume")]
        paused = snapshot(OPEN, events[:1], DAY + "09:31")
        self.assertEqual(paused["used"], [31, 31, 1])
        self.assertEqual(paused["state"], ["running", "running", "paused"])
        events.append(event("09:32", "close"))
        done = snapshot(OPEN, events, DAY + "10:00")
        self.assertEqual(done["used"], [32, 32, 2])
        self.assertEqual(done["breached"], [True, False, False])

    def test_team_transfer_return_and_local_date_of_centers(self):
        teams = {
            "A": {"holidays": ["2027-01-04"], "calendar": {"2027-01-04": ["09:03", "09:20"]}},
            "B": {"tariff": "premium", "centers": [
                {"id": "east", "offset": 840, "tariffs": ["premium"], "week": {},
                 "calendar": {"2027-01-04": [["23:05", "23:12"]],
                              "2027-01-05": [["00:00", "00:02"]]}},
                {"id": "west", "offset": 0, "tariffs": ["premium"],
                 "week": {"1": [["09:10", "09:14"]]}},
            ]},
        }
        opening = dict(OPEN, teams=teams)
        events = [
            event("09:06", "transfer", team="B"),
            event("09:15", "transfer", team="A"),
            event("09:25", "transfer", team="B"),
        ]
        result = snapshot(opening, events, DAY + "11:00")
        self.assertEqual(result["used"], [3 + 8 + 5 + 2] * 3)
        self.assertEqual(result["state"], ["running"] * 3)
        self.assertEqual(result["team"], "B")


if __name__ == "__main__":
    unittest.main()
