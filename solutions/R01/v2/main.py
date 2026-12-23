"""Отчёт о задолженности клиентов на конец выбранного дня."""

import json
import sys
from collections import defaultdict
from datetime import date

BUCKETS = ("current", "d1_30", "d31_60", "d61_plus")


def aging_bucket(days: int) -> str:
    if days <= 0:
        return "current"
    if days <= 30:
        return "d1_30"
    if days <= 60:
        return "d31_60"
    return "d61_plus"


def report(data: dict) -> list[dict]:
    as_of = date.fromisoformat(data["as_of"])
    balances = defaultdict(lambda: dict.fromkeys((*BUCKETS, "advance"), 0))

    targeted = defaultdict(int)
    for payment in data["payments"]:
        cancelled = payment.get("cancelled_on")
        if date.fromisoformat(payment["date"]) > as_of:
            continue
        if cancelled is not None and date.fromisoformat(cancelled) <= as_of:
            continue

        client = payment["client"]
        invoice_id = payment.get("invoice_id")
        if invoice_id is None:
            balances[client]["advance"] += payment["amount"]
        else:
            targeted[client, invoice_id] += payment["amount"]

    for invoice in data["invoices"]:
        if date.fromisoformat(invoice["issued"]) > as_of:
            continue
        client = invoice["client"]
        assigned = targeted.pop((client, invoice["id"]), 0)
        paid = min(assigned, invoice["amount"])
        days = (as_of - date.fromisoformat(invoice["due"])).days
        balances[client][aging_bucket(days)] += invoice["amount"] - paid
        balances[client]["advance"] += assigned - paid

    for amounts in balances.values():
        # Внутри интервала порядок погашения не меняет его итоговую сумму.
        for bucket in reversed(BUCKETS):
            paid = min(amounts["advance"], amounts[bucket])
            amounts[bucket] -= paid
            amounts["advance"] -= paid

    # Остались только назначения на будущие счета. Резерв не погашает другие долги.
    for (client, _), reserved in targeted.items():
        balances[client]["advance"] += reserved

    return [{"client": client, **amounts} for client, amounts in sorted(balances.items())]


if __name__ == "__main__":
    json.dump(report(json.load(sys.stdin.buffer)), sys.stdout)
    print()
