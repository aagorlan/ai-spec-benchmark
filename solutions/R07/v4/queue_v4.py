"""Peer exchange with a multi-value register for each note field."""

from collections import defaultdict
from collections.abc import Iterator

import queue_v3
from queue_v2 import restore


def legacy_message(key: str, note_id: str, text: str | None, seen: list[str]) -> dict:
    action = {"delete": True} if text is None else {"set": {"text": text}}
    return {"key": key, "id": note_id, **action, "seen": seen}


def migrate(state: dict, final: dict, node: str) -> Iterator[dict]:
    # The final snapshot covers the buffered events and all accepted writes.
    _, reconciled = queue_v3.sync(state, dict(snapshot=final, events=[], ops=[],
                                            limit=0, lose_ack=False))
    for record in final["records"]:
        key = "base/" + record["id"]
        yield legacy_message(key, record["id"], record.get("text"), [])

    for entry in restore(reconciled, {}).values():
        if entry.status in ("pending", "conflict"):
            seen = []
            if entry.status == "pending" and entry.base is not None:
                seen.append("base/" + entry.id)
            yield legacy_message(f"local/{node}/{entry.id}", entry.id, entry.text, seen)


def fields_for(messages: list[dict]) -> dict:
    # Even superseded writes can hide older values. A title write, however,
    # cannot retire any text, including the text side of a deletion.
    writes = defaultdict(dict)
    superseded = defaultdict(set)
    for message in messages:
        changes = message.get("set", {"title": None, "text": None})
        for name, value in changes.items():
            writes[name][message["key"]] = value
            superseded[name].update(message["seen"])

    fields = {}
    for name, versions in writes.items():
        live = {value for key, value in versions.items() if key not in superseded[name]}
        strings = sorted(live - {None})
        if strings:
            fields[name] = [None, *strings] if None in live else strings
    return fields


def sync(state: list | dict, request: dict) -> tuple[dict, dict]:
    if "final" in request:
        history = migrate(state, request["final"], request["node"])
    elif isinstance(state, dict) and state["version"] == 4:
        history = state["messages"]
    else:
        history = []

    messages = {message["key"]: message for message in history}
    for message in request["receive"]:
        messages[message["key"]] = message

    by_id = defaultdict(list)
    known = defaultdict(set)
    for message in messages.values():
        note_id = message["id"]
        by_id[note_id].append(message)
        known[note_id].add(message["key"])
        # Remember predecessors even when only their descendants arrived.
        known[note_id].update(message["seen"])

    for op in request["ops"]:
        key, note_id = op["key"], op["id"]
        if key in messages:
            continue
        message = dict(op, seen=sorted(known[note_id]))
        messages[key] = message
        by_id[note_id].append(message)
        known[note_id].add(key)

    records, deleted = [], []
    for note_id in sorted(by_id):
        fields = fields_for(by_id[note_id])
        if fields:
            records.append({"id": note_id, "fields": fields})
        else:
            deleted.append(note_id)

    send = [messages[key] for key in sorted(messages)]
    return dict(records=records, deleted=deleted, send=send), dict(version=4, messages=send)
