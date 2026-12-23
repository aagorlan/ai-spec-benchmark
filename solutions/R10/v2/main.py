"""Client receivables at the end of one calendar day."""

import json
import sys
from collections import defaultdict
from datetime import date
from operator import itemgetter


def eligible(documents, date_field, as_of):
    """Fixed-width ISO dates sort chronologically as strings."""
    seen = set()  # Each document kind has its own ID namespace.
    for document in documents:
        if document[date_field] <= as_of and document["id"] not in seen:
            seen.add(document["id"])
            yield document


def bucket(days: int) -> str:
    if days <= 0:
        return "current"
    if days <= 30:
        return "d1_30"
    if days <= 60:
        return "d31_60"
    return "d61_plus"


def report(as_of, invoices, payments):
    cutoff = date.fromisoformat(as_of)
    bills = defaultdict(list)
    balances = {}  # Invoice IDs are unique across clients.
    for invoice in eligible(invoices, "issued", as_of):
        bills[invoice["client"]].append(invoice)
        balances[invoice["id"]] = invoice["amount"]

    free = defaultdict(int)
    reserved = defaultdict(int)
    for payment in eligible(payments, "date", as_of):
        cancelled = payment.get("cancelled_on")
        if cancelled is not None and cancelled <= as_of:
            continue

        client = payment["client"]
        amount = payment["amount"]
        target = payment.get("invoice_id")
        if target is not None:
            if target not in balances:  # The invoice will be issued after as_of.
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
    rows = report(request["as_of"], request["invoices"], request["payments"])
    json.dump(rows, sys.stdout)
    print()
