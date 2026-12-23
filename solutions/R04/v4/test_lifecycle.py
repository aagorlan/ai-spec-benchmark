import unittest

from lifecycle import snapshot


def opening(at="2027-01-04T09:00"):
    return dict(at=at, team="A", priority="P2",
                teams={"A": {"tariff": "standard"}, "B": {"tariff": "premium"}},
                limits={"P2": [30, 120, 240], "P1": [10, 30, 60]})


def at(minute):
    return f"2027-01-04T09:{minute:02}"


def event(minute, op, **fields):
    return dict(at=at(minute), op=op, **fields)


class LifecycleTests(unittest.TestCase):
    def test_example(self):
        self.assertEqual(snapshot(opening(), [event(15, "reply")], at(40)), {
            "used": [15, 40, 40], "remaining": [15, 80, 200],
            "state": ["done", "running", "running"], "breached": [False] * 3,
            "team": "A", "priority": "P2",
        })

    def test_transfer(self):
        ticket = opening("2027-01-08T17:55")
        events = [dict(at="2027-01-08T18:05", op="transfer", team="B")]
        before = snapshot(ticket, events, "2027-01-08T18:04")
        self.assertEqual(before["team"], "A")
        self.assertEqual(before["used"], [5] * 3)
        self.assertEqual(before["state"], ["running"] * 3)
        after = snapshot(ticket, events, "2027-01-08T18:10")
        self.assertEqual(after["team"], "B")
        self.assertEqual(after["used"], [10] * 3)

    def test_restore_and_reopen_while_waiting(self):
        events = [event(3, "wait"), event(4, "restore"), event(5, "close"), event(7, "reopen")]
        result = snapshot(opening(), events, at(9))
        self.assertEqual(result["used"], [5, 6, 5])
        self.assertEqual(result["state"], ["done", "running", "running"])

    def test_instant_breach_while_paused(self):
        ticket = opening()
        ticket["limits"] = {"P2": [10] * 3, "low": [9, 10, 8], "high": [20] * 3}
        events = [event(10, "reply"), event(10, "wait"),
                  event(10, "priority", priority="low"), event(10, "priority", priority="high")]
        result = snapshot(ticket, events, at(10))
        self.assertEqual(result["state"], ["done", "running", "paused"])
        self.assertEqual(result["remaining"], [0, 10, 10])
        self.assertEqual(result["breached"], [False, False, True])
        events.append(event(14, "resume"))
        self.assertEqual(snapshot(ticket, events, at(16))["used"], [10, 16, 12])

    def test_frozen_limits_and_breach_on_reopen(self):
        events = [event(20, "reply"), event(35, "restore"), event(37, "close"),
                  event(38, "priority", priority="P1"), event(40, "reopen"),
                  event(42, "priority", priority="P2")]
        closed = snapshot(opening(), events, at(39))
        self.assertEqual(closed["remaining"], [10, 85, 203])
        self.assertEqual(closed["breached"], [False] * 3)
        self.assertEqual(closed["priority"], "P1")
        reopened = snapshot(opening(), events, at(40))
        self.assertEqual(reopened["remaining"], [10, -5, 23])
        self.assertEqual(reopened["breached"], [False, True, False])
        self.assertEqual(snapshot(opening(), events, at(42))["breached"], [False, True, False])

    def test_breach_before_limit_rise(self):
        ticket = opening()
        ticket["priority"] = "P1"
        events = [event(11, "priority", priority="P2"), event(11, "close"), event(12, "reopen")]
        self.assertEqual(snapshot(ticket, events, at(10))["breached"], [False] * 3)
        self.assertEqual(snapshot(ticket, events, at(13))["breached"], [True, False, False])
