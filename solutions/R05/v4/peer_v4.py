"""Peer exchange with an independent multi-value register for each field."""

from collections import defaultdict

import queue_v3
from notes import restore


def initial_message(key: str, ident: str, text: str | None, seen: list) -> dict:
    change = {"delete": True} if text is None else {"set": {"text": text}}
    return {"key": key, "id": ident, **change, "seen": seen}


def migrate(state: dict, final: dict, node: str) -> list:
    # Let v3 settle gaps, lost acknowledgements and conflicts before conversion.
    _, settled = queue_v3.run(state, {
        "snapshot": final, "events": [], "ops": [], "limit": 0, "lose_ack": False
    })
    messages = []
    for ident, note in restore(settled, {}).items():
        server = note.conflict or note.base
        base_key = f"base/{ident}"
        if server is not None:
            messages.append(initial_message(base_key, ident, server.get("text"), []))
        if note.status in ("pending", "conflict"):
            seen = [base_key] if server is not None and note.conflict is None else []
            messages.append(initial_message(f"local/{node}/{ident}", ident, note.text, seen))
    return messages


def project(messages: list) -> tuple[list, list]:
    by_id = defaultdict(list)
    for message in messages:
        by_id[message["id"]].append(message)

    records, deleted = [], []
    for ident in sorted(by_id):
        fields = {}
        for field in ("title", "text"):
            # Suppression is field-specific, even when the writer itself
            # has been superseded. Missing predecessors may arrive later.
            writes = {}
            superseded = set()
            for message in by_id[ident]:
                changes = message.get("set", {})
                if field in changes or message.get("delete"):
                    writes[message["key"]] = changes.get(field)
                    superseded.update(message["seen"])
            values = {value for key, value in writes.items() if key not in superseded}
            strings = sorted(values - {None})
            if strings:
                fields[field] = [None, *strings] if None in values else strings
        if fields:
            records.append({"id": ident, "fields": fields})
        else:
            deleted.append(ident)
    return records, deleted


def run(state: list | dict, request: dict) -> tuple[dict, dict]:
    if "final" in request:
        history = migrate(state, request["final"], request["node"])
    elif isinstance(state, dict) and state["version"] == 4:
        history = state["messages"]
    else:
        history = []

    known = {message["key"]: message for message in history}
    for message in request["receive"]:
        known[message["key"]] = message

    # Received contexts are already transitive, including undelivered keys.
    contexts = defaultdict(set)
    for message in known.values():
        context = contexts[message["id"]]
        context.add(message["key"])
        context.update(message["seen"])
    for op in request["ops"]:
        if op["key"] in known:
            continue
        context = contexts[op["id"]]
        known[op["key"]] = {**op, "seen": sorted(context)}
        context.add(op["key"])

    messages = [known[key] for key in sorted(known)]
    records, deleted = project(messages)
    result = {"records": records, "deleted": deleted, "send": messages}
    return result, {"version": 4, "messages": messages}
