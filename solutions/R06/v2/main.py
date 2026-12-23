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


def client_row(client, cutoff, invoices, funds):
    """Apply a client's per-target totals, consuming the local funds table."""
    available = funds.pop(None, 0)
    outstanding = []
    for invoice in sorted(invoices, key=itemgetter("due", "id")):
        targeted = funds.pop(invoice["id"], 0)
        amount = invoice["amount"]
        if targeted > amount:
            available += targeted - amount
        elif targeted < amount:
            outstanding.append((invoice["due"], amount - targeted))

    # Unmatched targets are future invoices. Keep their entire amounts reserved.
    reserved = sum(funds.values())
    row = dict(client=client, current=0, d1_30=0, d31_60=0, d61_plus=0)
    for due, amount in outstanding:
        paid = min(available, amount)
        available -= paid
        if paid < amount:
            days = (cutoff - date.fromisoformat(due)).days
            row[age_bucket(days)] += amount - paid
    row["advance"] = reserved + available
    return row


def report(as_of, invoices, payments):
    cutoff = date.fromisoformat(as_of)
    bills = defaultdict(list)
    funds = defaultdict(lambda: defaultdict(int))
    for invoice in eligible(invoices, "issued", as_of):
        bills[invoice["client"]].append(invoice)
    for payment in eligible(payments, "date", as_of):
        cancelled_on = payment.get("cancelled_on")
        if cancelled_on is not None and cancelled_on <= as_of:
            continue
        funds[payment["client"]][payment.get("invoice_id")] += payment["amount"]

    return [
        client_row(client, cutoff, bills.get(client, ()), funds.get(client, {}))
        for client in sorted(bills.keys() | funds.keys())
    ]


def main():
    data = json.load(sys.stdin.buffer)
    rows = report(data["as_of"], data["invoices"], data["payments"])
    sys.stdout.buffer.write((json.dumps(rows) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
