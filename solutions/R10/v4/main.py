"""Client receivables at the end of one calendar day."""

import json
import sys
from collections import defaultdict
from datetime import date
from operator import itemgetter


def eligible(documents, date_field, as_of, known_at=None):
    """Fixed-width ISO dates sort chronologically as strings."""
    seen = set()  # Each document kind has its own ID namespace.
    for document in documents:
        if document[date_field] > as_of or document["id"] in seen:
            continue
        if known_at is not None and document["registered"] > known_at:
            continue
        seen.add(document["id"])
        yield document


def corrections(entries):
    """Combine field replacements for each document in precedence order."""
    entries = list(entries)
    undone = {entry["undo"] for entry in entries if "undo" in entry}
    active = (e for e in entries if "set" in e and e["id"] not in undone)

    changes = defaultdict(dict)
    for entry in sorted(active, key=itemgetter("effective", "registered", "id")):
        changes[entry["kind"], entry["doc"]].update(entry["set"])
    return changes


def revised(documents, kind, changes):
    for document in documents:
        fields = changes.get((kind, document["id"]))
        yield document | fields if fields else document


def bucket(days: int) -> str:
    if days <= 0:
        return "current"
    if days <= 30:
        return "d1_30"
    if days <= 60:
        return "d31_60"
    return "d61_plus"


def report(as_of, invoices, payments, known_at=None, history=()):
    invoices = eligible(invoices, "issued", as_of, known_at)
    payments = eligible(payments, "date", as_of, known_at)
    if known_at is not None and history:
        changes = corrections(eligible(history, "effective", as_of, known_at))
        invoices = revised(invoices, "invoice", changes)
        payments = revised(payments, "payment", changes)

    return allocate(as_of, invoices, payments)


def allocate(as_of, invoices, payments):
    """Allocate already selected documents, including zero-value records."""
    cutoff = date.fromisoformat(as_of)
    bills = defaultdict(list)
    balances = {}  # Invoice IDs are unique across clients.
    for invoice in invoices:
        bills[invoice["client"]].append(invoice)
        balances[invoice["id"]] = invoice["amount"]

    free = defaultdict(int)
    reserved = defaultdict(int)
    for payment in payments:
        cancelled = payment.get("cancelled_on")
        if cancelled is not None and cancelled <= as_of:
            continue

        client = payment["client"]
        amount = payment["amount"]
        target = payment.get("invoice_id")
        if target is not None:
            if target not in balances:  # Not yet issued or registered.
                reserved[client] += amount
                continue
            applied = min(amount, balances[target])
            balances[target] -= applied
            amount -= applied
        free[client] += amount

    rows = []
    for client in sorted(bills.keys() | free.keys() | reserved.keys()):
        available = free.get(client, 0)
        row = dict(client=client, current=0, d1_30=0, d31_60=0, d61_plus=0)
        for invoice in sorted(bills.get(client, ()), key=itemgetter("due", "id")):
            balance = balances[invoice["id"]]
            applied = min(available, balance)
            available -= applied
            remaining = balance - applied
            if remaining:
                days = (cutoff - date.fromisoformat(invoice["due"])).days
                row[bucket(days)] += remaining
        row["advance"] = available + reserved.get(client, 0)
        rows.append(row)
    return rows


if __name__ == "__main__":
    request = json.load(sys.stdin.buffer)
    if request.get("version") == 4:
        from ledger import documents

        as_of = request["as_of"]
        invoices, payments, trace = documents(as_of, request["ops"])
        result = dict(rows=allocate(as_of, invoices, payments), trace=trace)
    else:
        result = report(**request)
    json.dump(result, sys.stdout)
    print()
