"""Журнал операций версии 4 в рабочем каталоге компании."""

import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import date


def post_and_read(ops: list[dict], as_of: date) -> dict[str, dict]:
    """Зафиксировать даты отражения при первой доставке и выбрать срез."""
    with closing(sqlite3.connect("ledger.sqlite3")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS periods (through_day INTEGER NOT NULL)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS journal (
                id TEXT PRIMARY KEY, posted INTEGER NOT NULL, payload TEXT NOT NULL
            )
        """)
        row = db.execute("SELECT through_day FROM periods").fetchone()
        closed = row[0] if row else 0
        for op in ops:
            if op["op"] == "close":
                closed = max(closed, date.fromisoformat(op["through"]).toordinal())
                continue
            posted = max(date.fromisoformat(op["date"]).toordinal(), closed + 1)
            db.execute(
                "INSERT INTO journal VALUES (?, ?, ?) ON CONFLICT(id) DO NOTHING",
                (op["id"], posted, json.dumps(op)),
            )

        if row is None:
            db.execute("INSERT INTO periods VALUES (?)", (closed,))
        elif closed != row[0]:
            db.execute("UPDATE periods SET through_day = ?", (closed,))

        entries = db.execute(
            "SELECT id, payload FROM journal WHERE posted <= ?", (as_of.toordinal(),)
        )
        return {key: json.loads(payload) for key, payload in entries}


def participants(doc: dict) -> list[str]:
    if doc["op"] == "offset":
        return doc["clients"]
    if doc["op"] == "pay":
        return [doc.get("for") or doc["client"]]
    return [doc["client"]]


def ledger_documents(ops: list[dict], as_of: date) -> tuple[list, list, list]:
    entries = post_and_read(ops, as_of)
    trace = []
    reversed_amount = defaultdict(int)
    # Сторно меняет остаток документа, но не его исходную строку в trace.
    for key, op in entries.items():
        doc = op
        delta = op["amount"]
        if op["op"] == "reverse":
            doc = entries[op["ref"]]
            reversed_amount[op["ref"]] += delta
            delta = -delta
        if doc["op"] != "invoice":
            delta = -delta
        for client in participants(doc):
            trace.append([key, client, delta])

    invoices = []
    payments = []
    for key, doc in entries.items():
        if doc["op"] == "reverse":
            continue
        # Нулевой счёт остаётся видимым и освобождает весь целевой платёж.
        amount = doc["amount"] - reversed_amount[key]
        if doc["op"] == "invoice":
            invoices.append(dict(doc, amount=amount))
        else:
            for client in participants(doc):
                payments.append(dict(client=client, amount=amount, invoice_id=doc.get("invoice_id")))
    trace.sort()
    return invoices, payments, trace
