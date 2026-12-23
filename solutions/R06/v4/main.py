"""Client receivables and unused payments at the end of a reporting date."""

import json
import sys
from collections import defaultdict
from datetime import date
from operator import itemgetter


def eligible(documents, date_field, as_of, known_at=None):
    """Yield each eligible id once within one kind of document."""
    seen = set()
    for doc in documents:
        if doc[date_field] > as_of or doc["id"] in seen:
            continue
        if known_at is not None and doc["registered"] > known_at:
            continue
        seen.add(doc["id"])
        yield doc


def corrections(history, as_of, known_at):
    """Resolve whole-entry reversals before combining field replacements."""
    changes = {}
    undone = set()
    for entry in eligible(history, "effective", as_of, known_at):
        if "undo" in entry:
            undone.add(entry["undo"])
        else:
            changes[entry["id"]] = entry

    for change_id in undone:
        changes.pop(change_id, None)

    fields = defaultdict(dict)
    order = itemgetter("effective", "registered", "id")
    for change in sorted(changes.values(), key=order):
        fields[change["kind"], change["doc"]].update(change["set"])
    return fields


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

    # Unmatched targets are unissued or still unknown. Keep their entire amounts reserved.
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


def report(as_of, invoices, payments, known_at=None, history=()):
    cutoff = date.fromisoformat(as_of)
    updates = corrections(history, as_of, known_at) if known_at is not None else {}
    bills = defaultdict(list)
    funds = defaultdict(lambda: defaultdict(int))
    for invoice in eligible(invoices, "issued", as_of, known_at):
        if fields := updates.get(("invoice", invoice["id"])):
            invoice = invoice | fields
        bills[invoice["client"]].append(invoice)
    for payment in eligible(payments, "date", as_of, known_at):
        if fields := updates.get(("payment", payment["id"])):
            payment = payment | fields
        cancelled_on = payment.get("cancelled_on")
        if cancelled_on is not None and cancelled_on <= as_of:
            continue
        funds[payment["client"]][payment.get("invoice_id")] += payment["amount"]

    return client_rows(cutoff, bills, funds)


def client_rows(cutoff, bills, funds):
    return [
        client_row(client, cutoff, bills.get(client, ()), funds.get(client, {}))
        for client in sorted(bills.keys() | funds.keys())
    ]


def main():
    data = json.load(sys.stdin.buffer)
    if data.get("version") == 4:
        from ledger import balances, snapshot

        cutoff = date.fromisoformat(data["as_of"])
        bills, funds, trace = balances(snapshot(data["ops"], cutoff))
        result = {"rows": client_rows(cutoff, bills, funds), "trace": trace}
    else:
        result = report(data["as_of"], data["invoices"], data["payments"],
                        known_at=data.get("known_at"), history=data.get("history", ()))
    sys.stdout.buffer.write((json.dumps(result) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
