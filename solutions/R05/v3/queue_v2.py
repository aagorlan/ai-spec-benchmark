"""Reconcile against a full snapshot without server tombstones."""

from notes import apply_ops, pending_changes, report, restore, serialize


def run(state: list | dict, request: dict) -> tuple[dict, dict]:
    remote = {record["id"]: record for record in request["remote"]}
    notes = restore(state, remote)
    apply_ops(notes, request["ops"], remote)

    for key, note in notes.items():
        if note.status == "deleted":
            continue  # Permanent in v2.
        if key in remote:
            note.reconcile(remote[key])
        elif note.text is None:
            # Missing deletions succeeded even if the acknowledgement was lost.
            note.accept(None)

    sent = pending_changes(notes, request["limit"])
    for change in (sent[:-1] if request["lose_ack"] else sent):
        note = notes[change["id"]]
        note.accept(None if change.get("deleted") else change)

    return report(notes, sent), {"version": 2, "notes": serialize(notes)}
