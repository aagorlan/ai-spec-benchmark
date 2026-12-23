"""Synchronize one device with the continuous prefix of a server event log."""

from itertools import chain
import json

from queue_v2 import Note, apply_operations, restore_notes, select_batch


def receive(state, events, remote):
    """Advance the server view without changing any local intentions."""
    cursor = state.get("cursor", 0)

    # Repeated deliveries have identical seq, eid and data. A snapshot covers
    # every earlier seq, including events that were waiting behind a gap.
    buffer = {event["seq"]: event for event in chain(state.get("buffer", []), events)
              if event["seq"] > cursor}
    while cursor + 1 in buffer:
        cursor += 1
        event = buffer.pop(cursor)
        key = event["id"]
        # The cursor advances even for echoes of already acknowledged writes.
        if key not in remote or remote[key]["rev"] < event["rev"]:
            record = event.copy()
            del record["seq"], record["eid"]
            remote[key] = record

    state["cursor"] = cursor
    state["buffer"] = list(buffer.values())
    missing = [seq for seq in range(cursor + 1, max(buffer, default=cursor))
               if seq not in buffer]
    return missing


def send_batch(notes, limit, lose_ack, awaiting):
    sent = select_batch(notes, limit, skip=awaiting)
    for record in sent:
        key = record["id"]
        if lose_ack and record is sent[-1]:
            awaiting[key] = record["rev"]
        else:
            notes[key].resolve(record, "remote")
    return sent


def reconcile(notes, remote, awaiting):
    """Apply the current server view, including confirmations of lost replies."""
    for key, record in remote.items():
        if key not in notes:
            notes[key] = Note(record.get("text"), record)
        elif key in awaiting:
            # The server accepted this write. A later revision also proves it
            # was applied, even when a snapshot or batch skipped its echo.
            if record["rev"] >= awaiting[key]:
                del awaiting[key]
                notes[key].resolve(record, "remote")
        elif notes[key].status == "deleted":
            # A server restore is a clean change even after local deletion.
            notes[key].resolve(record, "remote")
        else:
            notes[key].reconcile(record)


def synchronize(request, path):
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    state = {} if isinstance(data, list) else data
    snapshot = request.get("snapshot")
    remote = {}
    if snapshot is not None:
        state["cursor"] = snapshot["cursor"]
        remote = {record["id"]: record for record in snapshot["records"]}

    # v1 pairs need the snapshot baseline before any subsequent events.
    # In v2 and v3 the saved baseline is already known.
    notes = restore_notes(data, remote)
    if snapshot is None:
        remote = {key: note.conflict or note.base for key, note in notes.items()
                  if note.conflict or note.base}
    awaiting = dict(state.get("awaiting", []))
    missing = receive(state, request["events"], remote)

    # Only resolve consults the updated remote view during local operations.
    apply_operations(notes, request["ops"], remote)
    reconcile(notes, remote, awaiting)

    limit = 0 if missing else request["limit"]
    sent = send_batch(notes, limit, request["lose_ack"], awaiting)
    report = dict(cursor=state["cursor"], missing=missing, sent=sent,
                  confirmed=[], pending=[], conflict=[], deleted=[])
    for key, note in notes.items():
        report[note.status].append(key)

    state["version"] = 3
    state["awaiting"] = list(awaiting.items())
    state["notes"] = [(key, vars(note)) for key, note in notes.items()]
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    return report
