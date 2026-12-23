"""Peer exchange with independent multi-value registers for title and text."""

from collections import defaultdict
from itertools import chain

from event_sync import reconcile
from versioned_sync import load_registry


def migrated_message(key, note_id, text, seen):
    change = {"delete": True} if text is None else {"set": {"text": text}}
    return {"key": key, "id": note_id, **change, "seen": seen}


def migrate(state, final, node):
    # The final snapshot covers the whole event buffer and all accepted sends.
    server = {record["id"]: record for record in final["records"]}
    notes = load_registry(state, server)
    reconcile(notes, server, dict(state["waiting"]))

    for note_id, record in server.items():
        yield migrated_message(f"base/{note_id}", note_id, record.get("text"), [])

    for note_id, note in notes.items():
        if note.dirty:
            seen = []
            if note_id in server and note.conflict is None:
                seen.append(f"base/{note_id}")
            yield migrated_message(f"local/{node}/{note_id}", note_id, note.text, seen)


def merge(history, received, ops):
    messages = {m["key"]: m for m in chain(history, received)}
    known = defaultdict(set)
    for message in messages.values():
        context = known[message["id"]]
        context.add(message["key"])
        # A predecessor may be known only by reference.
        context.update(message["seen"])

    for op in ops:
        context = known[op["id"]]
        messages[op["key"]] = {**op, "seen": sorted(context)}
        context.add(op["key"])

    return [messages[key] for key in sorted(messages)]


def visible_values(messages, field):
    writes = {}
    suppressed = set()
    for message in messages:
        if message.get("delete"):
            value = None
        elif field in message["set"]:
            value = message["set"][field]
        else:
            continue
        writes[message["key"]] = value
        suppressed.update(message["seen"])

    # Keep equal concurrent writes distinct until suppression is complete.
    current = {value for key, value in writes.items() if key not in suppressed}
    strings = sorted(current - {None})
    if strings and None in current:
        strings.insert(0, None)
    return strings


def project(messages):
    by_id = defaultdict(list)
    for message in messages:
        by_id[message["id"]].append(message)

    records, deleted = [], []
    for note_id in sorted(by_id):
        fields = {}
        for field in ("title", "text"):
            values = visible_values(by_id[note_id], field)
            if values:
                fields[field] = values
        if fields:
            records.append({"id": note_id, "fields": fields})
        else:
            deleted.append(note_id)
    return {"records": records, "deleted": deleted, "send": messages}


def sync_v4(request, state):
    if "final" in request:
        history = migrate(state, request["final"], request["node"])
    else:
        history = state.get("messages", ()) if state else ()
    messages = merge(history, request["receive"], request["ops"])
    return project(messages), {"version": 4, "messages": messages}
