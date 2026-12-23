"""Append each request atomically and replay only the selected ticket's history."""

import json
import sqlite3
from contextlib import closing

from lifecycle import snapshot


def query_ticket(request: dict) -> dict:
    ticket = json.dumps(request["id"])
    as_of = request["as_of"]
    with closing(sqlite3.connect("tickets.sqlite3")) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS tickets (
            id TEXT PRIMARY KEY, opening TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS events (
            seq INTEGER PRIMARY KEY, ticket TEXT NOT NULL, at TEXT NOT NULL,
            data TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS timeline ON events(ticket, at, seq)")

        if "open" in request:
            db.execute("INSERT INTO tickets VALUES (?, ?)", (ticket, json.dumps(request["open"])))
        db.executemany(
            "INSERT INTO events(ticket, at, data) VALUES (?, ?, ?)",
            ((ticket, event["at"], json.dumps(event)) for event in request["events"]),
        )
        opening, = db.execute("SELECT opening FROM tickets WHERE id = ?", (ticket,)).fetchone()
        # Minute-precision ISO strings sort chronologically. seq preserves ties
        # even when events at the same minute arrive in separate requests.
        rows = db.execute(
            "SELECT data FROM events WHERE ticket = ? AND at <= ? ORDER BY at, seq",
            (ticket, as_of),
        )
        return snapshot(json.loads(opening), (json.loads(row[0]) for row in rows), as_of)
