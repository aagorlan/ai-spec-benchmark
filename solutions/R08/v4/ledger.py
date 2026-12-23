"""Version 4 journal. Store original operations and immutable posting days."""

import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import date


def day(value):
    return date.fromisoformat(value).toordinal()


def record(db, ops):
    db.execute("""CREATE TABLE IF NOT EXISTS operations (
        id TEXT PRIMARY KEY, posted INTEGER NOT NULL, payload TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS period (
        singleton INTEGER PRIMARY KEY, through INTEGER NOT NULL
    )""")
    closed = db.execute("SELECT through FROM period WHERE singleton=1").fetchone()
    through = closed[0] if closed else 0
    for op in ops:
        if op["op"] == "close":
            through = max(through, day(op["through"]))
        else:
            # Even a retry after a close keeps the original posting day.
            posted = max(day(op["date"]), through + 1)
            db.execute("INSERT INTO operations VALUES (?, ?, ?) ON CONFLICT(id) DO NOTHING",
                       (op["id"], posted, json.dumps(op)))
    if not closed or through != closed[0]:
        db.execute("INSERT OR REPLACE INTO period VALUES (1, ?)", (through,))


def participants(op):
    if op["op"] == "offset":
        return op["clients"]
    return (op.get("for", op["client"]),)


def snapshot(visible):
    """Separate gross movements for the trace from net amounts for allocation."""
    reversed_amount = defaultdict(int)
    trace = []
    for op in visible.values():
        original = op
        delta = op["amount"]
        if op["op"] == "reverse":
            original = visible[op["ref"]]
            reversed_amount[op["ref"]] += delta
            delta = -delta
        if original["op"] != "invoice":
            delta = -delta
        for client in participants(original):
            trace.append([op["id"], client, delta])

    invoices = []
    payments = []
    for op in visible.values():
        if op["op"] == "reverse":
            continue
        amount = op["amount"] - reversed_amount.get(op["id"], 0)
        # Keep zero amounts so paid-off targets release excess and rows survive.
        if op["op"] == "invoice":
            invoices.append(op | {"amount": amount})
        else:
            for client in participants(op):
                payments.append({"client": client, "amount": amount,
                                 "invoice_id": op.get("invoice_id")})
    return invoices, payments, sorted(trace)


def ledger_report(as_of, ops, allocate):
    with closing(sqlite3.connect("ledger.sqlite3")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        record(db, ops)
        rows = db.execute("SELECT id, payload FROM operations WHERE posted <= ?", (day(as_of),))
        visible = {key: json.loads(payload) for key, payload in rows}
    invoices, payments, trace = snapshot(visible)
    return {"rows": allocate(as_of, invoices, payments), "trace": trace}
