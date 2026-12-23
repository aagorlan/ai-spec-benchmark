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

    for invoice in data["invoices"]:
        if date.fromisoformat(invoice["issued"]) > as_of:
            continue
        days = (as_of - date.fromisoformat(invoice["due"])).days
        balances[invoice["client"]][aging_bucket(days)] += invoice["amount"]

    for payment in data["payments"]:
        if date.fromisoformat(payment["date"]) <= as_of:
            balances[payment["client"]]["advance"] += payment["amount"]

    rows = []
    for client, amounts in sorted(balances.items()):
        # Внутри интервала порядок погашения не меняет его итоговую сумму.
        for bucket in reversed(BUCKETS):
            paid = min(amounts["advance"], amounts[bucket])
            amounts[bucket] -= paid
            amounts["advance"] -= paid
        rows.append({"client": client, **amounts})
    return rows


if __name__ == "__main__":
    json.dump(report(json.load(sys.stdin.buffer)), sys.stdout)
    print()
