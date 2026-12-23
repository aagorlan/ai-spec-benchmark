"""Offline note operations and reconciliation shared by protocols v2 and v3."""


class Note:
    def __init__(self, text: str | None, base_rev: int | None = None,
                 dirty: bool = True, conflict: dict | None = None):
        self.text = text  # None represents a deletion, including a final one.
        self.base_rev = base_rev
        self.dirty = dirty
        self.conflict = conflict  # Server side of an unresolved conflict.

    @property
    def status(self):
        if self.conflict is not None:
            return "conflict"
        if self.dirty:
            return "pending"
        return "deleted" if self.text is None else "confirmed"

    def accept(self, record):
        self.text = record.get("text")
        self.base_rev = record["rev"]
        self.dirty = False
        self.conflict = None

    def reconcile(self, record, *, allow_restore=False):
        if self.text is None and not self.dirty and not allow_restore:
            return  # Only v2 treats confirmed deletions as final.
        if record is None:
            # A missing server record confirms a delete that lost its ack.
            if self.text is None:
                self.dirty = False
        elif not self.dirty or record.get("text") == self.text:
            self.accept(record)
        elif self.base_rev != record["rev"]:
            self.conflict = record


def load_registry(state, server):
    if isinstance(state, list):
        # v1 stored only ordered pairs, even after a successful send.
        notes = {key: Note(text) for key, text in state}
        for key, note in notes.items():
            note.reconcile(server.get(key))
        return notes
    return {key: Note(**fields) for key, fields in state["notes"]}


def apply_ops(notes, ops, server):
    for op in ops:
        key, action = op["id"], op["op"]
        note = notes.get(key)
        if action == "add":
            if note is None:
                notes[key] = Note(op["text"])
        elif note is None:
            continue
        elif note.conflict is not None:
            if action != "resolve":
                continue
            current = server[key]
            if op["use"] == "remote":
                note.accept(current)
            else:
                # Authorize replacement of this revision only.
                note.base_rev = current["rev"]
                note.conflict = None
        elif note.text is not None:
            if action == "edit":
                note.text = op["text"]
                note.dirty = True
            elif action == "delete":
                note.text = None
                # A cancelled creation never deletes another user's record.
                note.dirty = note.base_rev is not None


def send_changes(notes, limit, lose_ack, *, waiting=()):
    sent = []
    for key, note in notes.items():
        if len(sent) >= limit:
            break
        if key in waiting or note.status != "pending":
            continue
        # After reconciliation, the base is current or the id is new.
        change = {"id": key, "rev": (note.base_rev or 0) + 1}
        if note.text is None:
            change["deleted"] = True
        else:
            change["text"] = note.text
        sent.append(change)

    for change in sent[:-1] if lose_ack else sent:
        notes[change["id"]].accept(change)
    return sent


def report(notes, sent):
    result = {"sent": sent, "confirmed": [], "pending": [], "conflict": [], "deleted": []}
    for key, note in notes.items():
        result[note.status].append(key)
    return result


def sync_v2(request, state):
    server = {record["id"]: record for record in request["remote"]}
    notes = load_registry(state, server)
    apply_ops(notes, request["ops"], server)
    for key, note in notes.items():
        note.reconcile(server.get(key))

    sent = send_changes(notes, request["limit"], request["lose_ack"])
    state = {"version": 2, "notes": [(key, vars(note)) for key, note in notes.items()]}
    return report(notes, sent), state
