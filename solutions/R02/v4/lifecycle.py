"""Replay a ticket's events through the requested UTC minute."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from schedule import Schedule


@dataclass
class Counter:
    limit: int
    used: int = 0
    state: str = "running"
    breached: bool = False

    def advance(self, minutes: int) -> None:
        if self.state == "running":
            self.used += minutes
            self.breached |= self.used > self.limit

    def update_limit(self, limit: int) -> None:
        if self.state != "done":
            self.limit = limit
            self.breached |= self.used > limit


def snapshot(opening: dict, events: Iterable[dict], as_of: str) -> dict:
    team = opening["team"]
    priority = opening["priority"]
    limits = opening["limits"]
    schedules = {
        name: Schedule.from_config(config) for name, config in opening["teams"].items()
    }
    counters = [Counter(limit) for limit in limits[priority]]
    reply, restore, resolution = counters
    cursor = datetime.fromisoformat(opening["at"])

    def advance_to(at: str) -> None:
        nonlocal cursor
        stop = datetime.fromisoformat(at)
        if cursor < stop and any(c.state == "running" for c in counters):
            minutes = schedules[team].elapsed(cursor, stop)
            for counter in counters:
                counter.advance(minutes)
        cursor = stop

    for event in events:
        if event["at"] > as_of:
            break
        # Charge the old team and check the old limits before applying the event.
        advance_to(event["at"])
        op = event["op"]
        match op:
            case "reply":
                reply.state = "done"
            case "restore":
                restore.state = "done"
            case "close":
                for counter in counters:
                    counter.state = "done"
            case "reopen":
                restore.state = resolution.state = "running"
            case "wait":
                if resolution.state == "running":
                    resolution.state = "paused"
            case "resume":
                if resolution.state == "paused":
                    resolution.state = "running"
            case "transfer":
                team = event["team"]
            case "priority":
                priority = event["priority"]

        if op in ("priority", "reopen"):
            for counter, limit in zip(counters, limits[priority]):
                counter.update_limit(limit)

    advance_to(as_of)
    return {
        "used": [c.used for c in counters],
        "remaining": [c.limit - c.used for c in counters],
        "state": [c.state for c in counters],
        "breached": [c.breached for c in counters],
        "team": team,
        "priority": priority,
    }
