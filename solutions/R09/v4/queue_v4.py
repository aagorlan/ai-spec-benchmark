"""Exchange immutable note operations between peers."""

from collections import defaultdict
import json


def exchange(history, received, operations):
    """Import messages verbatim and capture each local operation's context."""
    messages = {message["key"]: message for message in history}
    messages.update((message["key"], message) for message in received)
    known = defaultdict(set)
    for message in messages.values():
        context = known[message["id"]]
        context.add(message["key"])
        context.update(message["seen"])

    for op in operations:
        key = op["key"]
        if key not in messages:
            context = known[op["id"]]
            messages[key] = dict(op, seen=sorted(context))
            context.add(key)
    return [messages[key] for key in sorted(messages)]


DELETION = {"title": None, "text": None}


def report(messages):
    # Keys are globally unique. A writer suppresses predecessors only for
    # the fields it writes, even when it arrived before those predecessors.
    superseded = defaultdict(set)
    for message in messages:
        for field in message.get("set", DELETION):
            superseded[field].update(message["seen"])

    notes = defaultdict(lambda: defaultdict(set))
    for message in messages:
        fields = notes[message["id"]]
        for field, value in message.get("set", DELETION).items():
            if message["key"] not in superseded[field]:
                fields[field].add(value)

    records, deleted = [], []
    for note_id in sorted(notes):
        fields = {}
        for name, values in notes[note_id].items():
            strings = sorted(values - {None})
            if strings:
                fields[name] = [None, *strings] if None in values else strings
        if fields:
            records.append(dict(id=note_id, fields=fields))
        else:
            deleted.append(note_id)
    return dict(records=records, deleted=deleted, send=messages)


def text_message(key, note_id, text, seen):
    action = {"delete": True} if text is None else {"set": {"text": text}}
    return dict(key=key, id=note_id, seen=seen, **action)


def migrate(state, final, node):
    """The final snapshot covers all buffered events and accepted writes."""
    from queue_v2 import restore_notes
    from queue_v3 import reconcile

    remote = {record["id"]: record for record in final["records"]}
    notes = restore_notes(state, remote)
    reconcile(notes, remote, dict(state["awaiting"]))

    for note_id, record in remote.items():
        yield text_message("base/" + note_id, note_id, record.get("text"), [])
    for note_id, note in notes.items():
        if note.status in ("pending", "conflict"):
            # A conflict and its base must remain concurrent.
            seen = []
            if note.status == "pending" and note_id in remote:
                seen.append("base/" + note_id)
            yield text_message(f"local/{node}/{note_id}", note_id, note.text, seen)


def synchronize(request, path):
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if "final" in request:
        history = migrate(state, request["final"], request["node"])
    else:
        history = state.get("history", [])
    messages = exchange(history, request["receive"], request["ops"])
    result = report(messages)
    data = dict(version=4, history=messages)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return result
