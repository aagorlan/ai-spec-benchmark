"""Обмен JSON и хранение истории заявок в рабочем каталоге."""

import json
import sqlite3
import sys
from contextlib import closing

from lifecycle import snapshot
from schedule import response_due, ticket_due


def lifecycle_request(request: dict) -> dict:
    key = json.dumps(request["id"])
    with closing(sqlite3.connect("tickets.sqlite3")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, opening TEXT)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY, ticket TEXT, at TEXT, event TEXT
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS by_ticket ON events(ticket, at, seq)")
        if "open" in request:
            db.execute("INSERT INTO tickets VALUES (?, ?)", (key, json.dumps(request["open"])))
        db.executemany(
            "INSERT INTO events(ticket, at, event) VALUES (?, ?, ?)",
            ((key, event["at"], json.dumps(event)) for event in request["events"]),
        )
        opening, = db.execute("SELECT opening FROM tickets WHERE id = ?", (key,)).fetchone()
        rows = db.execute(
            "SELECT event FROM events WHERE ticket = ? AND at <= ? ORDER BY at, seq",
            (key, request["as_of"]),
        )
        return snapshot(json.loads(opening), (json.loads(row[0]) for row in rows), request["as_of"])


def main() -> None:
    request = json.load(sys.stdin)
    if request.get("version") == 4:
        result = lifecycle_request(request)
    else:
        result = {"due": ticket_due(request).isoformat(timespec="minutes")}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
