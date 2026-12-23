"""Version 4 journal. One working directory represents one company."""

import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date


def day(value):
    return date.fromisoformat(value).toordinal()


def snapshot(as_of, ops):
    """Record the whole batch, even when reporting on an earlier day."""
    with closing(sqlite3.connect("receivables.sqlite3")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS period (through INTEGER NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS journal (
                          id TEXT PRIMARY KEY, posted INTEGER NOT NULL, body TEXT NOT NULL
                      )""")
        period = db.execute("SELECT through FROM period").fetchone()
        through = period[0] if period else 0
        for op in ops:
            if op["op"] == "close":
                through = max(through, day(op["through"]))
                continue
            posted = max(day(op["date"]), through + 1)
            db.execute("INSERT INTO journal VALUES (?, ?, ?) ON CONFLICT(id) DO NOTHING",
                       (op["id"], posted, json.dumps(op)))
        if not period:
            db.execute("INSERT INTO period VALUES (?)", (through,))
        elif through != period[0]:
            db.execute("UPDATE period SET through = ?", (through,))

        rows = db.execute("SELECT id, body FROM journal WHERE posted <= ?", (day(as_of),))
        return {key: json.loads(body) for key, body in rows}


def clients(op):
    if op["op"] == "offset":
        return op["clients"]
    return (op.get("for", op["client"]),)


def documents(as_of, ops):
    """Trace gross amounts but allocate only what remains of each original."""
    visible = snapshot(as_of, ops)
    reversed_amount = Counter()
    trace = []
    for key, op in visible.items():
        amount = op["amount"]
        if op["op"] == "reverse":
            original = visible[op["ref"]]
            reversed_amount[op["ref"]] += amount
            amount = -amount
        else:
            original = op
        delta = amount if original["op"] == "invoice" else -amount
        trace.extend((key, client, delta) for client in clients(original))

    invoices, payments = [], []
    for key, op in visible.items():
        if op["op"] == "reverse":
            continue
        amount = op["amount"] - reversed_amount[key]
        if op["op"] == "invoice":
            invoices.append(op | {"amount": amount})
        else:
            for client in clients(op):
                payments.append(dict(client=client, amount=amount,
                                     invoice_id=op.get("invoice_id")))
    return invoices, payments, sorted(trace)
