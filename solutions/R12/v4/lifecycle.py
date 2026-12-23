"""Воспроизведение событий заявки до заданной минуты включительно."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from schedule import team_intervals, working_intervals

MINUTE = timedelta(minutes=1)


class TeamClock:
    """Считать непересекающиеся отрезки по порядку, сохраняя текущую смену."""

    def __init__(self, start: datetime, team: dict):
        self.shifts = working_intervals(start, team_intervals(start, team))
        self.current = next(self.shifts, None)

    def minutes(self, start: datetime, end: datetime) -> int:
        total = 0
        while self.current is not None:
            opening, closing = self.current
            if opening >= end:
                break
            if closing > start:
                total += (min(closing, end) - max(opening, start)) // MINUTE
            if closing > end:
                break
            self.current = next(self.shifts, None)
        return total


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
    counters = [Counter(limit) for limit in limits[priority]]
    reply, restore, resolution = counters
    clocks: dict[str, TeamClock] = {}
    cursor = datetime.fromisoformat(opening["at"])

    def advance_to(at: str) -> None:
        nonlocal cursor
        end = datetime.fromisoformat(at)
        if end > cursor and any(c.state == "running" for c in counters):
            if team not in clocks:
                clocks[team] = TeamClock(cursor, opening["teams"][team])
            elapsed = clocks[team].minutes(cursor, end)
            for counter in counters:
                counter.advance(elapsed)
        cursor = end

    for event in events:
        advance_to(event["at"])
        match event["op"]:
            case "reply":
                reply.state = "done"
            case "restore":
                restore.state = "done"
            case "wait" if resolution.state == "running":
                resolution.state = "paused"
            case "resume" if resolution.state == "paused":
                resolution.state = "running"
            case "close":
                for counter in counters:
                    counter.state = "done"
            case "reopen":
                restore.state = resolution.state = "running"
            case "transfer":
                team = event["team"]
            case "priority":
                priority = event["priority"]

        # Даже кратковременное снижение лимита может дать нарушение.
        if event["op"] in ("priority", "reopen"):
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
