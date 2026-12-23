"""Incremental server history and reconciliation for protocol v3."""

from itertools import chain

from versioned_sync import Note, apply_ops, load_registry, report, send_changes


def advance(server, cursor, buffered, events):
    # Replays have the same seq and eid. A snapshot supersedes all seq <= cursor.
    buffer = {e["seq"]: e for e in chain(buffered, events) if e["seq"] > cursor}
    while cursor + 1 in buffer:
        cursor += 1
        event = buffer.pop(cursor)
        key = event["id"]
        # A local acknowledgement can be ahead of the event stream.
        if key not in server or event["rev"] > server[key]["rev"]:
            server[key] = {k: v for k, v in event.items() if k not in ("seq", "eid")}

    last = max(buffer, default=cursor)
    missing = [seq for seq in range(cursor + 1, last + 1) if seq not in buffer]
    return cursor, list(buffer.values()), missing


def reconcile(notes, server, waiting):
    # First appearances in the snapshot and applied events follow local adds.
    for key, record in server.items():
        if key not in notes:
            notes[key] = Note(record.get("text"), record["rev"], dirty=False)

    for key, note in notes.items():
        current = server.get(key)
        if key in waiting:
            if current is None or current["rev"] < waiting[key]:
                continue
            # A later version in a full snapshot also covers the accepted write.
            del waiting[key]
            note.accept(current)
        else:
            note.reconcile(current, allow_restore=True)


def sync_v3(request, state):
    history = state if isinstance(state, dict) and state["version"] == 3 else {}
    snapshot = request.get("snapshot", history)
    server = {record["id"]: record for record in snapshot.get("records", ())}
    waiting = dict(history.get("waiting", ()))

    # Only v1 needs the initial snapshot before local operations and events.
    notes = load_registry(state, server)
    cursor, buffer, missing = advance(
        server, snapshot.get("cursor", 0), history.get("buffer", ()), request["events"]
    )
    # The local registry still has its previous values. Only resolve uses server.
    apply_ops(notes, request["ops"], server)
    reconcile(notes, server, waiting)

    limit = 0 if missing else request["limit"]
    sent = send_changes(notes, limit, request["lose_ack"], waiting=waiting)
    for change in sent:
        key = change["id"]
        if notes[key].dirty:
            waiting[key] = change["rev"]
        else:
            server[key] = change

    result = {"cursor": cursor, "missing": missing, **report(notes, sent)}
    state = {
        "version": 3,
        "notes": [(key, vars(note)) for key, note in notes.items()],
        "cursor": cursor,
        "records": list(server.values()),
        "buffer": buffer,
        "waiting": list(waiting.items()),
    }
    return result, state
