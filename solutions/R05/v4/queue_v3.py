"""Incremental server feed and delivery with delayed acknowledgements."""

from notes import Note, apply_ops, pending_changes, report, restore, serialize


def advance(remote: dict, cursor: int, buffer: dict, events: list) -> tuple[int, list]:
    # The same seq always identifies the same event, including its eid.
    for event in events:
        if event["seq"] > cursor:
            buffer[event["seq"]] = event

    while cursor + 1 in buffer:
        cursor += 1
        event = buffer.pop(cursor)
        key = event["id"]
        # Direct acknowledgements can be ahead of the event stream.
        if key not in remote or remote[key]["rev"] < event["rev"]:
            remote[key] = {k: v for k, v in event.items() if k not in ("seq", "eid")}

    last = max(buffer, default=cursor)
    missing = [seq for seq in range(cursor + 1, last + 1) if seq not in buffer]
    return cursor, missing


def run(state: list | dict, request: dict) -> tuple[dict, dict]:
    previous = state if isinstance(state, dict) and state["version"] == 3 else {}
    snapshot = request.get("snapshot")
    if snapshot is not None:
        cursor = snapshot["cursor"]
        remote = {record["id"]: record for record in snapshot["records"]}
    else:
        cursor = previous.get("cursor", 0)
        remote = {}

    # Only v1 needs the snapshot baseline before applying the event tail.
    notes = restore(state, remote)
    if snapshot is None:
        for key, note in notes.items():
            current = note.conflict or note.base
            if current is not None:
                remote[key] = current

    buffer = {e["seq"]: e for e in previous.get("buffer", []) if e["seq"] > cursor}
    cursor, missing = advance(remote, cursor, buffer, request["events"])

    # Local operations still see the previous state. Only resolve uses remote.
    apply_ops(notes, request["ops"], remote)
    awaiting = dict(previous.get("awaiting", []))
    for key, current in remote.items():
        if key not in notes:
            notes[key] = Note(None)
        if key in awaiting:
            if current["rev"] >= awaiting[key]:
                notes[key].accept(current)
                del awaiting[key]
        else:
            notes[key].reconcile(current)

    sent = pending_changes(notes, 0 if missing else request["limit"], awaiting)
    if sent and request["lose_ack"]:
        lost = sent[-1]
        awaiting[lost["id"]] = lost["rev"]
    for change in sent:
        if change["id"] not in awaiting:
            notes[change["id"]].accept(change)

    saved = {
        "version": 3,
        "notes": serialize(notes),
        "cursor": cursor,
        "buffer": list(buffer.values()),
        "awaiting": list(awaiting.items()),
    }
    return {"cursor": cursor, "missing": missing, **report(notes, sent)}, saved
