"""Offline changes, reconciliation and delivery for version 2."""

from dataclasses import dataclass


@dataclass
class Note:
    # None requests deletion. With no base it is a permanent tombstone.
    text: str | None
    base: dict | None = None      # Last agreed server record
    conflict: dict | None = None  # Most recent conflicting server record

    @property
    def status(self) -> str:
        if self.conflict is not None:
            return "conflict"
        if self.base is None:
            return "deleted" if self.text is None else "pending"
        return "confirmed" if self.text == self.base["text"] else "pending"

    def accept(self, current: dict | None) -> None:
        self.base = current
        self.text = current["text"] if current is not None else None
        self.conflict = None

    def reconcile(self, current: dict | None) -> None:
        if self.status == "deleted":
            return
        if current is None:
            # Missing creates still await delivery. Missing deletions succeeded,
            # even if the previous acknowledgement was lost.
            if self.text is None:
                self.accept(None)
        elif self.status == "confirmed" or self.text == current["text"]:
            self.accept(current)
        elif self.base is None or self.base["rev"] != current["rev"]:
            self.conflict = current

    def change(self, key: str | int) -> dict:
        rev = 1 if self.base is None else self.base["rev"] + 1
        if self.text is None:
            return {"id": key, "deleted": True, "rev": rev}
        return {"id": key, "text": self.text, "rev": rev}


def restore(state: list | dict, remote: dict) -> dict:
    if isinstance(state, list):
        # v1 saved ordered pairs only. Establish a baseline before applying ops.
        notes = {}
        for key, text in state:
            notes[key] = Note(text)
            notes[key].reconcile(remote.get(key))
        return notes
    return {key: Note(**fields) for key, fields in state["notes"]}


def apply_ops(notes: dict, ops: list, remote: dict) -> None:
    for op in ops:
        key = op["id"]
        kind = op["op"]
        if kind == "add":
            notes.setdefault(key, Note(op["text"]))
            continue

        note = notes.get(key)
        if note is None:
            continue
        if kind == "resolve":
            if note.conflict is not None:
                # Authorize a local overwrite only against this snapshot.
                note.base = remote[key]
                note.conflict = None
                if op["use"] == "remote":
                    note.text = note.base["text"]
        elif note.conflict is None and note.text is not None:
            note.text = op["text"] if kind == "edit" else None


def run(state: list | dict, request: dict) -> tuple[dict, dict]:
    remote = {record["id"]: record for record in request["remote"]}
    notes = restore(state, remote)
    apply_ops(notes, request["ops"], remote)

    sent = []
    for key, note in notes.items():
        note.reconcile(remote.get(key))
        if note.status == "pending" and len(sent) < request["limit"]:
            sent.append(note.change(key))

    # Leave the last unacknowledged change untouched for the next snapshot.
    for change in (sent[:-1] if request["lose_ack"] else sent):
        note = notes[change["id"]]
        note.accept(None if change.get("deleted") else change)

    result = {"sent": sent, "confirmed": [], "pending": [], "conflict": [], "deleted": []}
    for key, note in notes.items():
        result[note.status].append(key)

    # Pairs preserve registration order and ID types inherited from v1.
    saved = {"version": 2, "notes": [(key, vars(note)) for key, note in notes.items()]}
    return result, saved
