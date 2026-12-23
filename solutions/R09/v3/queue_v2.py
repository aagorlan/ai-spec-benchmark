"""Version 2 of the persistent notes queue."""

from dataclasses import dataclass
import json


@dataclass
class Note:
    text: str | None  # Desired text, or None for deletion.
    base: dict | None = None  # Agreed server record, also used to detect reverted edits.
    conflict: dict | None = None  # Latest competing server record.

    @property
    def status(self):
        if self.conflict is not None:
            return "conflict"
        # A v3 tombstone has a revision but no text. A cancelled creation
        # has neither a base nor desired text.
        if self.text != (self.base or {}).get("text"):
            return "pending"
        return "deleted" if self.text is None else "confirmed"

    def resolve(self, current, use):
        # A local choice authorizes an overwrite only at the current revision.
        self.base = current
        self.conflict = None
        if use == "remote":
            self.text = current.get("text")

    def reconcile(self, current):
        status = self.status
        if status == "deleted":
            return
        if current is None:
            # A missing note confirms a deletion even when its ack was lost.
            if self.text is None:
                self.base = None
        elif status == "confirmed" or self.text == current.get("text"):
            self.resolve(current, "remote")
        elif self.base is None or self.base["rev"] != current["rev"]:
            self.conflict = current


def restore_notes(data, remote):
    if isinstance(data, list):
        # v1 stored only pairs. Establish the initial baseline BEFORE local ops.
        notes = {key: Note(text) for key, text in data}
        for key, note in notes.items():
            note.reconcile(remote.get(key))
        return notes
    return {key: Note(**fields) for key, fields in data["notes"]}


def apply_operations(notes, operations, remote):
    for op in operations:
        key = op["id"]
        action = op["op"]
        note = notes.get(key)
        if note is None:
            if action == "add":
                notes[key] = Note(op["text"])
        elif note.conflict is not None:
            if action == "resolve":
                note.resolve(remote[key], op["use"])
        elif note.text is not None:
            if action == "edit":
                note.text = op["text"]
            elif action == "delete":
                note.text = None


def select_batch(notes, limit, skip=()):
    sent = []
    for key, note in notes.items():
        if len(sent) == limit:
            break
        if key in skip or note.status != "pending":
            continue
        rev = 1 if note.base is None else note.base["rev"] + 1
        if note.text is None:
            sent.append(dict(id=key, deleted=True, rev=rev))
        else:
            sent.append(dict(id=key, text=note.text, rev=rev))

    return sent


def send_batch(notes, limit, lose_ack):
    sent = select_batch(notes, limit)
    # Unacknowledged results stay pending until the next complete snapshot.
    acknowledged = sent[:-1] if lose_ack else sent
    for record in acknowledged:
        note = notes[record["id"]]
        note.base = None if note.text is None else record
    return sent


def synchronize(request, path):
    remote = {record["id"]: record for record in request["remote"]}
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    notes = restore_notes(data, remote)
    apply_operations(notes, request["ops"], remote)
    for key, note in notes.items():
        note.reconcile(remote.get(key))

    sent = send_batch(notes, request["limit"], request["lose_ack"])
    report = dict(sent=sent, confirmed=[], pending=[], conflict=[], deleted=[])
    for key, note in notes.items():
        report[note.status].append(key)

    data = {"version": 2, "notes": [(key, vars(note)) for key, note in notes.items()]}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return report
