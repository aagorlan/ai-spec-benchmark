"""Client balances and overdue invoices at the end of a reporting date."""

import json
import sys
from collections import defaultdict
from datetime import date
from operator import itemgetter


def visible_by_id(records, date_field, as_of, known_at):
    """Filter by both inclusive ISO date cutoffs and collapse exact copies."""
    return {
        record["id"]: record
        for record in records
        if record[date_field] <= as_of
        and (known_at is None or record["registered"] <= known_at)
    }


def restore_documents(invoices, payments, history, as_of, known_at):
    bills = visible_by_id(invoices, "issued", as_of, known_at)
    receipts = visible_by_id(payments, "date", as_of, known_at)
    if known_at is not None:
        documents = {"invoice": bills, "payment": receipts}
        entries = visible_by_id(history, "effective", as_of, known_at).values()
        undone = {entry["undo"] for entry in entries if "undo" in entry}
        changes = (entry for entry in entries
                   if "set" in entry and entry["id"] not in undone)
        for change in sorted(changes, key=itemgetter("effective", "registered", "id")):
            index = documents[change["kind"]]
            key = change["doc"]
            if key in index:
                # Replace only the local copy, keeping input reusable across cutoffs.
                index[key] = index[key] | change["set"]
    return bills.values(), receipts.values()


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


def report(as_of, invoices, payments, known_at=None, history=()):
    cutoff = date.fromisoformat(as_of)
    balances = defaultdict(empty_balance)

    invoices, payments = restore_documents(invoices, payments, history, as_of, known_at)
    bills = sorted(invoices, key=itemgetter("due", "id"))
    remaining = {bill["id"]: bill["amount"] for bill in bills}
    reserved = defaultdict(int)

    # Apply each active payment to its target first. Only excess is freely usable.
    for payment in payments:
        cancelled = payment.get("cancelled_on")
        if cancelled is not None and cancelled <= as_of:
            continue

        client = payment["client"]
        amount = payment["amount"]
        target = payment.get("invoice_id")
        if target is not None:
            if target not in remaining:  # Not yet issued or registered.
                reserved[client] += amount
                continue
            applied = min(amount, remaining[target])
            remaining[target] -= applied
            amount -= applied
        balances[client]["advance"] += amount

    # Distribute free funds in due date and ID order within each client.
    for invoice in bills:
        row = balances[invoice["client"]]
        debt = remaining[invoice["id"]]
        paid = min(row["advance"], debt)
        row["advance"] -= paid
        outstanding = debt - paid
        if outstanding:
            days = (cutoff - date.fromisoformat(invoice["due"])).days
            row[debt_bucket(days)] += outstanding

    for client, amount in reserved.items():
        balances[client]["advance"] += amount

    return [{"client": client, **balances[client]} for client in sorted(balances)]


if __name__ == "__main__":
    # The input contract sets no upper bound on integer amounts.
    sys.set_int_max_str_digits(0)
    data = json.load(sys.stdin.buffer)
    json.dump(report(**data), sys.stdout)
    sys.stdout.write("\n")
