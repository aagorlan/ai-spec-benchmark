"""Reconstruct a ticket at the requested UTC minute."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from schedules import working_minutes


@dataclass
class Counter:
    limit: int
    used: int = 0
    state: str = "running"
    breached: bool = False

    def spend(self, minutes: int) -> None:
        if self.state == "running":
            self.used += minutes
            self.breached |= self.used > self.limit

    def set_limit(self, limit: int) -> None:
        if self.state != "done":
            self.limit = limit
            self.breached |= self.used > self.limit


def snapshot(opening: dict, events: Iterable[dict], as_of: str) -> dict:
    team = opening["team"]
    priority = opening["priority"]
    limits = opening["limits"]
    counters = [Counter(limit) for limit in limits[priority]]
    reply, restore, resolution = counters
    cursor = datetime.fromisoformat(opening["at"])

    def advance(until: str) -> None:
        nonlocal cursor
        end = datetime.fromisoformat(until)
        if cursor < end and any(c.state == "running" for c in counters):
            minutes = working_minutes(cursor, end, opening["teams"][team])
            for counter in counters:
                counter.spend(minutes)
        cursor = end

    for event in events:
        if event["at"] > as_of:
            break
        # Spend under the old schedule and limits before applying this event.
        advance(event["at"])
        match event["op"]:
            case "reply":
                reply.state = "done"
            case "restore":
                restore.state = "done"
            case "close":
                for counter in counters:
                    counter.state = "done"
            case "wait" if resolution.state == "running":
                resolution.state = "paused"
            case "resume" if resolution.state == "paused":
                resolution.state = "running"
            case "transfer":
                team = event["team"]
            case "priority" | "reopen":
                if event["op"] == "reopen":
                    restore.state = resolution.state = "running"
                else:
                    priority = event["priority"]
                for counter, limit in zip(counters, limits[priority]):
                    counter.set_limit(limit)

    advance(as_of)
    return {
        "used": [c.used for c in counters],
        "remaining": [c.limit - c.used for c in counters],
        "state": [c.state for c in counters],
        "breached": [c.breached for c in counters],
        "team": team,
        "priority": priority,
    }
