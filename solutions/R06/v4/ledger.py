"""Version 4 company journal. Each working directory holds one company."""

import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import date
from pathlib import Path


def snapshot(ops, cutoff):
    """Post the entire batch once, returning only events visible at cutoff."""
    with closing(sqlite3.connect(Path("receivables.sqlite3"))) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS period (through_day INTEGER NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS journal (
                       id TEXT PRIMARY KEY, posted INTEGER NOT NULL, payload TEXT NOT NULL
                      )""")
        db.execute("INSERT INTO period SELECT 0 WHERE NOT EXISTS (SELECT 1 FROM period)")
        closed, = db.execute("SELECT through_day FROM period").fetchone()
        for op in ops:
            if op["op"] == "close":
                closed = max(closed, date.fromisoformat(op["through"]).toordinal())
                continue
            posted = max(closed + 1, date.fromisoformat(op["date"]).toordinal())
            db.execute("INSERT INTO journal VALUES (?, ?, ?) ON CONFLICT(id) DO NOTHING",
                       (op["id"], posted, json.dumps(op)))
        db.execute("UPDATE period SET through_day = ?", (closed,))
        events = db.execute("SELECT payload FROM journal WHERE posted <= ?",
                            (cutoff.toordinal(),))
        return [json.loads(payload) for payload, in events]


def participants(doc):
    if doc["op"] == "offset":
        return doc["clients"]
    return (doc.get("for", doc["client"]),)


def balances(events):
    """Keep the original amounts for audit, reducing only the allocation inputs."""
    reversals = defaultdict(list)
    for event in events:
        if event["op"] == "reverse":
            reversals[event["ref"]].append(event)

    bills = defaultdict(list)
    funds = defaultdict(lambda: defaultdict(int))
    trace = []
    for doc in events:
        if doc["op"] == "reverse":
            continue
        adjustments = reversals.get(doc["id"], ())
        amount = doc["amount"] - sum(r["amount"] for r in adjustments)
        is_invoice = doc["op"] == "invoice"
        sign = 1 if is_invoice else -1
        for client in participants(doc):
            trace.append([doc["id"], client, sign * doc["amount"]])
            for reversal in adjustments:
                trace.append([reversal["id"], client, -sign * reversal["amount"]])

            # Keep zero amounts: clients remain visible, and targets release any surplus.
            if is_invoice:
                bills[client].append(doc | {"amount": amount})
            else:
                funds[client][doc.get("invoice_id")] += amount
    trace.sort()
    return bills, funds, trace
