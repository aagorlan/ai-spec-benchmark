"""Append each input batch, then replay the requested prefix of the ticket."""

import json
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta

from schedule import working_intervals


def ticket_status(request: dict) -> dict:
    key = request["id"]
    with closing(sqlite3.connect("tickets.sqlite3")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS tickets (id PRIMARY KEY, opening TEXT)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY, ticket, at TEXT, payload TEXT
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS history ON events(ticket, at, seq)")
        if "open" in request:
            db.execute("INSERT INTO tickets VALUES (?, ?)", (key, json.dumps(request["open"])))
        db.executemany(
            "INSERT INTO events(ticket, at, payload) VALUES (?, ?, ?)",
            ((key, event["at"], json.dumps(event)) for event in request["events"]),
        )
        opening, = db.execute("SELECT opening FROM tickets WHERE id = ?", (key,)).fetchone()
        rows = db.execute(
            "SELECT payload FROM events WHERE ticket = ? AND at <= ? ORDER BY at, seq",
            (key, request["as_of"]),
        )
        return replay(json.loads(opening), (json.loads(row[0]) for row in rows), request["as_of"])


class WorkingClock:
    """Consume non-overlapping shifts up to successive event times."""

    def __init__(self, team: dict, start: datetime):
        self.intervals = working_intervals(start, team)
        self.current = next(self.intervals, None)

    def advance(self, until: datetime) -> int:
        elapsed = timedelta()
        while self.current is not None:
            begin, end = self.current
            if begin >= until:
                break
            elapsed += min(end, until) - begin
            if end > until:
                self.current = until, end
                break
            self.current = next(self.intervals, None)
        return elapsed // timedelta(minutes=1)


@dataclass
class Counter:
    limit: int
    used: int = 0
    state: str = "running"
    breached: bool = False

    def change_limit(self, limit: int) -> None:
        if self.state != "done":
            self.limit = limit
            self.breached |= self.used > self.limit

    def advance(self, minutes: int) -> None:
        if self.state == "running":
            self.used += minutes
            self.breached |= self.used > self.limit


def replay(opening: dict, events: Iterable[dict], as_of: str) -> dict:
    team = opening["team"]
    priority = opening["priority"]
    clock = WorkingClock(opening["teams"][team], datetime.fromisoformat(opening["at"]))
    counters = [Counter(limit) for limit in opening["limits"][priority]]
    reply, restore, resolution = counters

    def advance(at: datetime) -> None:
        elapsed = clock.advance(at)
        for counter in counters:
            counter.advance(elapsed)

    for event in events:
        at = datetime.fromisoformat(event["at"])
        advance(at)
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
            case "priority":
                priority = event["priority"]
            case "transfer":
                team = event["team"]
                clock = WorkingClock(opening["teams"][team], at)

        if event["op"] in ("priority", "reopen"):
            for counter, limit in zip(counters, opening["limits"][priority]):
                counter.change_limit(limit)

    advance(datetime.fromisoformat(as_of))
    return {
        "used": [c.used for c in counters],
        "remaining": [c.limit - c.used for c in counters],
        "state": [c.state for c in counters],
        "breached": [c.breached for c in counters],
        "team": team,
        "priority": priority,
    }
