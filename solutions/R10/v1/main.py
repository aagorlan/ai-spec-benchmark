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
    for invoice in eligible(invoices, "issued", as_of):
        bills[invoice["client"]].append(invoice)

    paid = defaultdict(int)
    for payment in eligible(payments, "date", as_of):
        paid[payment["client"]] += payment["amount"]

    rows = []
    for client in sorted(bills.keys() | paid.keys()):
        available = paid.get(client, 0)
        row = dict(client=client, current=0, d1_30=0, d31_60=0, d61_plus=0)
        for invoice in sorted(bills.get(client, ()), key=itemgetter("due", "id")):
            applied = min(available, invoice["amount"])
            available -= applied
            remaining = invoice["amount"] - applied
            if remaining:
                days = (cutoff - date.fromisoformat(invoice["due"])).days
                row[bucket(days)] += remaining
        row["advance"] = available
        rows.append(row)
    return rows


if __name__ == "__main__":
    request = json.load(sys.stdin.buffer)
    rows = report(request["as_of"], request["invoices"], request["payments"])
    json.dump(rows, sys.stdout)
    print()
