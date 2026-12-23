import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_lifecycle import at, event, opening


class TicketCommandTests(unittest.TestCase):
    def setUp(self):
        self.workdir = self.enterContext(tempfile.TemporaryDirectory())

    def run_request(self, **request):
        process = subprocess.run(
            [sys.executable, Path(__file__).resolve().with_name("main.py")],
            cwd=self.workdir, input=json.dumps(request, ensure_ascii=False),
            encoding="utf-8", capture_output=True, check=True, timeout=5,
        )
        self.assertEqual(process.stderr, "")
        return json.loads(process.stdout)

    def test_future_and_past_across_runs(self):
        key = "../заявка 'x'"
        first = self.run_request(version=4, id=key, open=opening(), as_of=at(0),
                                 events=[dict(at="2027-01-04T10:00", op="close")])
        self.assertEqual(first["used"], [0] * 3)
        self.run_request(version=4, id="x", open=opening(), events=[], as_of=at(2))
        past = self.run_request(version=4, id=key, events=[], as_of="2027-01-04T10:00")
        self.assertEqual(past["state"], ["done"] * 3)
        before = self.run_request(version=4, id=key, events=[], as_of=at(59))
        self.assertEqual(before["state"], ["running"] * 3)
        self.assertEqual(before["used"], [59] * 3)
        self.assertEqual(self.run_request(version=4, id=key, events=[], as_of=at(0)), first)
        other = self.run_request(version=4, id="x", events=[], as_of="2027-01-04T10:01")
        self.assertEqual(other["used"], [61] * 3)

    def test_equal_times_across_runs(self):
        self.run_request(version=4, id="x", open=opening(), events=[event(15, "reply")],
                         as_of=at(40))
        result = self.run_request(version=4, id="x", as_of=at(15), events=[
            event(15, "priority", priority="P1"), event(15, "wait"), event(15, "resume"),
        ])
        self.assertEqual(result["remaining"], [15, 15, 45])
        self.assertEqual(result["state"], ["done", "running", "running"])
        self.assertEqual(result["breached"], [False] * 3)
        self.assertEqual(self.run_request(start=at(0), minutes=1, holidays=[]), {"due": at(1)})
        self.assertEqual(self.run_request(version=4, id="x", events=[], as_of=at(15)), result)

    def test_transfer_to_distributed_team(self):
        ticket = opening()
        ticket["teams"]["Восток"] = dict(centers=[
            dict(id="c", offset=180, tariffs=["standard"], week={"1": [["12:20", "12:25"]]}),
        ])
        self.run_request(version=4, id="x", open=ticket, as_of=at(2),
                         events=[event(5, "transfer", team="Восток")])
        result = self.run_request(version=4, id="x", events=[event(21, "restore")], as_of=at(30))
        self.assertEqual(result["used"], [10, 6, 10])
        self.assertEqual(result["team"], "Восток")
