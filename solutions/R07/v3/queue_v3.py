"""Incremental server feed and delivery for one device."""

from queue_v2 import Entry, apply_ops, report, restore


def advance(remote: dict, cursor: int, buffered: list, events: list) -> tuple[int, list, list]:
    """Apply the contiguous prefix, keeping only the latest record per ID."""
    # A redelivery always has the same seq and eid. Indexing by seq also
    # discards everything covered by the current cursor or a newer snapshot.
    future = {e["seq"]: e for batch in (buffered, events) for e in batch if e["seq"] > cursor}
    while cursor + 1 in future:
        cursor += 1
        event = future.pop(cursor)
        key = event["id"]
        # A local acknowledgement can be ahead of the event stream.
        if key not in remote or remote[key]["rev"] < event["rev"]:
            remote[key] = {k: v for k, v in event.items() if k not in ("seq", "eid")}

    last = max(future, default=cursor)
    missing = [seq for seq in range(cursor + 1, last + 1) if seq not in future]
    return cursor, list(future.values()), missing


def sync(state: list | dict, request: dict) -> tuple[dict, dict]:
    saved = state if isinstance(state, dict) else {}
    snapshot = request.get("snapshot")
    if snapshot is not None:
        cursor = snapshot["cursor"]
        remote = {record["id"]: record for record in snapshot["records"]}
        # Only v1 needs to establish its bases from the snapshot before ops.
        entries = restore(state, remote)
    else:
        cursor = saved.get("cursor", 0)
        entries = restore(state, {})
        # Each entry already stores the last known server record in one
        # of these two fields. Unsent creations have neither.
        remote = {}
        for entry in entries.values():
            current = entry.conflict or entry.base
            if current is not None:
                remote[entry.id] = current

    cursor, buffered, missing = advance(remote, cursor, saved.get("buffer", []), request["events"])
    # Local edits see the old state. Only resolve reads the updated server
    # version. Register unseen server IDs after all new local additions.
    apply_ops(entries, request["ops"], remote)
    awaiting = set(saved.get("awaiting", []))
    for key, current in remote.items():
        if key not in entries:
            entries[key] = Entry(key, None)
        entry = entries[key]
        if key in awaiting and current["rev"] >= entry.change()["rev"]:
            # An echo (or a snapshot that already includes this write)
            # confirms delivery, even if a newer revision has followed it.
            awaiting.remove(key)
            entry.accept(current)
        else:
            entry.merge(current)

    sent = []
    if not missing:
        for entry in entries.values():
            if len(sent) >= request["limit"]:
                break
            if entry.status == "pending" and entry.id not in awaiting:
                sent.append(entry.change())

    if sent and request["lose_ack"]:
        awaiting.add(sent[-1]["id"])
    for change in sent:
        if change["id"] not in awaiting:
            entries[change["id"]].accept(change)

    result = dict(cursor=cursor, missing=missing, **report(entries, sent))
    updated = dict(version=3, cursor=cursor, buffer=buffered, awaiting=list(awaiting),
                   notes=[vars(entry) for entry in entries.values()])
    return result, updated
