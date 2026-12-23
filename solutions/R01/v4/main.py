"""Отчёт о задолженности клиентов на конец выбранного дня."""

import json
import sys
from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from operator import itemgetter

from ledger import ledger_documents

BUCKETS = ("current", "d1_30", "d31_60", "d61_plus")


def aging_bucket(days: int) -> str:
    if days <= 0:
        return "current"
    if days <= 30:
        return "d1_30"
    if days <= 60:
        return "d31_60"
    return "d61_plus"


def active_changes(history: list[dict], as_of: str, known_at: str) -> list[dict]:
    # Даты в формате YYYY-MM-DD можно сравнивать как строки.
    visible = {
        event["id"]: event for event in history
        if event["registered"] <= known_at and event["effective"] <= as_of
    }
    undone = {event["undo"] for event in visible.values() if "undo" in event}
    changes = (event for key, event in visible.items() if "set" in event and key not in undone)
    return sorted(changes, key=itemgetter("effective", "registered", "id"))


def documents_as_of(data: dict) -> tuple[Iterable[dict], Iterable[dict]]:
    as_of = data["as_of"]
    invoices = (doc for doc in data["invoices"] if doc["issued"] <= as_of)
    payments = (doc for doc in data["payments"] if doc["date"] <= as_of)
    if "known_at" not in data:
        return invoices, payments

    known_at = data["known_at"]

    def index(records: Iterable[dict]) -> dict[str, dict]:
        # Независимые копии для каждого запроса и отдельные id для каждого вида.
        return {doc["id"]: doc.copy() for doc in records if doc["registered"] <= known_at}

    docs = {"invoice": index(invoices), "payment": index(payments)}
    for change in active_changes(data["history"], as_of, known_at):
        doc = docs[change["kind"]].get(change["doc"])
        if doc is not None:
            doc.update(change["set"])

    return docs["invoice"].values(), docs["payment"].values()


def allocate(as_of: date, invoices: Iterable[dict], payments: Iterable[dict]) -> list[dict]:
    balances = defaultdict(lambda: dict.fromkeys((*BUCKETS, "advance"), 0))

    targeted = defaultdict(int)
    for payment in payments:
        cancelled = payment.get("cancelled_on")
        if cancelled is not None and date.fromisoformat(cancelled) <= as_of:
            continue

        client = payment["client"]
        invoice_id = payment.get("invoice_id")
        if invoice_id is None:
            balances[client]["advance"] += payment["amount"]
        else:
            targeted[client, invoice_id] += payment["amount"]

    for invoice in invoices:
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

    # Остались назначения на ещё не выставленные или неизвестные счета. Резерв не погашает другие долги.
    for (client, _), reserved in targeted.items():
        balances[client]["advance"] += reserved

    return [{"client": client, **amounts} for client, amounts in sorted(balances.items())]


def report(data: dict) -> list[dict] | dict:
    as_of = date.fromisoformat(data["as_of"])
    if data.get("version") == 4:
        invoices, payments, trace = ledger_documents(data["ops"], as_of)
        return {"rows": allocate(as_of, invoices, payments), "trace": trace}
    return allocate(as_of, *documents_as_of(data))


if __name__ == "__main__":
    json.dump(report(json.load(sys.stdin.buffer)), sys.stdout)
    print()
