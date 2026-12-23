"""Client balances and overdue invoices at the end of a reporting date."""

import json
import sys
from collections import defaultdict
from datetime import date
from operator import itemgetter


def eligible(documents, date_field, as_of):
    """Filter ISO dates and count each document ID once within its type."""
    seen = set()
    for document in documents:
        if document[date_field] <= as_of and document["id"] not in seen:
            seen.add(document["id"])
            yield document


def debt_bucket(days):
    if days <= 0:
        return "current"
    if days <= 30:
        return "d1_30"
    if days <= 60:
        return "d31_60"
    return "d61_plus"


def empty_balance():
    return {"current": 0, "d1_30": 0, "d31_60": 0, "d61_plus": 0, "advance": 0}


def report(as_of, invoices, payments):
    cutoff = date.fromisoformat(as_of)
    balances = defaultdict(empty_balance)

    # Pool payments first so an earlier advance can cover a later invoice.
    for payment in eligible(payments, "date", as_of):
        balances[payment["client"]]["advance"] += payment["amount"]

    # Global sorting preserves the required order within each client's invoices.
    bills = eligible(invoices, "issued", as_of)
    for invoice in sorted(bills, key=itemgetter("due", "id")):
        row = balances[invoice["client"]]
        paid = min(row["advance"], invoice["amount"])
        row["advance"] -= paid
        outstanding = invoice["amount"] - paid
        if outstanding:
            days = (cutoff - date.fromisoformat(invoice["due"])).days
            row[debt_bucket(days)] += outstanding

    return [{"client": client, **balances[client]} for client in sorted(balances)]


if __name__ == "__main__":
    # The input contract sets no upper bound on integer amounts.
    sys.set_int_max_str_digits(0)
    data = json.load(sys.stdin.buffer)
    json.dump(report(**data), sys.stdout)
    sys.stdout.write("\n")
