"""Append events in input order and replay one ticket from the working directory."""

import json
import sqlite3
from contextlib import closing

from lifecycle import snapshot


def process_request(request: dict) -> dict:
    ticket = json.dumps(request["id"])
    as_of = request["as_of"]
    with closing(sqlite3.connect("tickets.sqlite3")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, opening TEXT)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY,
                ticket TEXT, at TEXT, payload TEXT
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS timeline ON events(ticket, at, seq)")
        if "open" in request:
            db.execute("INSERT INTO tickets VALUES (?, ?)", (ticket, json.dumps(request["open"])))
        db.executemany(
            "INSERT INTO events(ticket, at, payload) VALUES (?, ?, ?)",
            ((ticket, event["at"], json.dumps(event)) for event in request["events"]),
        )
        opening, = db.execute("SELECT opening FROM tickets WHERE id = ?", (ticket,)).fetchone()
        # Fixed-width UTC timestamps sort chronologically. seq resolves ties across runs.
        rows = db.execute(
            "SELECT payload FROM events WHERE ticket = ? AND at <= ? ORDER BY at, seq",
            (ticket, as_of),
        )
        return snapshot(json.loads(opening), (json.loads(row[0]) for row in rows), as_of)
