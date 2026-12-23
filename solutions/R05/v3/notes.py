"""Shared note state and operations for versions 2 and 3."""

from dataclasses import dataclass


@dataclass
class Note:
    # None denotes deletion. A v3 tombstone can also carry a base revision.
    text: str | None
    base: dict | None = None      # Last agreed server record
    conflict: dict | None = None  # Most recent conflicting server record

    @property
    def status(self) -> str:
        if self.conflict is not None:
            return "conflict"
        agreed = self.base.get("text") if self.base is not None else None
        if self.text != agreed:
            return "pending"
        return "deleted" if self.text is None else "confirmed"

    def accept(self, current: dict | None) -> None:
        self.base = current
        self.text = current.get("text") if current is not None else None
        self.conflict = None

    def reconcile(self, current: dict) -> None:
        if self.status in ("confirmed", "deleted") or self.text == current.get("text"):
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
            if key in remote:
                notes[key].reconcile(remote[key])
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
                # Authorize a local overwrite only against the current revision.
                note.base = remote[key]
                note.conflict = None
                if op["use"] == "remote":
                    note.text = note.base.get("text")
        elif note.conflict is None and note.text is not None:
            note.text = op["text"] if kind == "edit" else None


def pending_changes(notes: dict, limit: int, blocked=()) -> list:
    sent = []
    for key, note in notes.items():
        if len(sent) >= limit:
            break
        if key not in blocked and note.status == "pending":
            sent.append(note.change(key))
    return sent


def report(notes: dict, sent: list) -> dict:
    result = {"sent": sent, "confirmed": [], "pending": [], "conflict": [], "deleted": []}
    for key, note in notes.items():
        result[note.status].append(key)
    return result


def serialize(notes: dict) -> list:
    # Pairs preserve registration order and ID types inherited from v1.
    return [(key, vars(note)) for key, note in notes.items()]
