"""Client receivables and unused payments at the end of a reporting date."""

import json
import sys
from collections import defaultdict
from datetime import date
from operator import itemgetter


def eligible(documents, date_field, as_of):
    """Yield each eligible id once within one kind of document."""
    seen = set()
    for doc in documents:
        if doc[date_field] <= as_of and doc["id"] not in seen:
            seen.add(doc["id"])
            yield doc


def age_bucket(days):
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
    funds = defaultdict(int)
    for invoice in eligible(invoices, "issued", as_of):
        bills[invoice["client"]].append(invoice)
    for payment in eligible(payments, "date", as_of):
        funds[payment["client"]] += payment["amount"]

    rows = []
    for client in sorted(bills.keys() | funds.keys()):
        row = dict(client=client, current=0, d1_30=0, d31_60=0, d61_plus=0)
        available = funds.get(client, 0)
        for invoice in sorted(bills.get(client, ()), key=itemgetter("due", "id")):
            amount = invoice["amount"]
            paid = min(available, amount)
            available -= paid
            if paid < amount:
                days = (cutoff - date.fromisoformat(invoice["due"])).days
                row[age_bucket(days)] += amount - paid
        row["advance"] = available
        rows.append(row)
    return rows


def main():
    data = json.load(sys.stdin.buffer)
    rows = report(data["as_of"], data["invoices"], data["payments"])
    sys.stdout.buffer.write((json.dumps(rows) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
