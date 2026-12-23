"""Reconcile local intent with a complete, revisioned server snapshot."""

from dataclasses import dataclass, field


@dataclass
class Entry:
    id: str | int
    text: str | None  # Desired text, or None for a deletion.
    base: dict | None = None  # Last agreed record, including tombstones in v3.
    conflict: dict | None = None  # Latest competing server record.
    alternatives: list[str] = field(default_factory=list)  # Legacy v1 texts.

    @property
    def status(self) -> str:
        if self.conflict is not None:
            return "conflict"
        agreed = None if self.base is None else self.base.get("text")
        if self.text != agreed:
            return "pending"
        return "deleted" if self.text is None else "confirmed"

    def accept(self, current: dict | None) -> None:
        self.base = current
        self.text = None if current is None else current.get("text")
        self.conflict = None

    def reconcile(self, current: dict | None) -> None:
        if self.status == "deleted":
            return
        if current is None:
            if self.text is None:
                # The missing record confirms a deletion with a lost reply.
                self.accept(None)
            return
        self.merge(current)

    def merge(self, current: dict) -> None:
        """Compare a full server record with the agreed and desired versions."""
        if self.status in ("confirmed", "deleted") or self.text == current.get("text"):
            self.accept(current)
        elif self.base is None or self.base["rev"] != current["rev"]:
            self.conflict = current

    def change(self) -> dict:
        rev = 1 if self.base is None else self.base["rev"] + 1
        if self.text is None:
            return {"id": self.id, "deleted": True, "rev": rev}
        return {"id": self.id, "text": self.text, "rev": rev}


def restore(state: list | dict, remote: dict) -> dict[str | int, Entry]:
    if isinstance(state, dict):
        return {row["id"]: Entry(**row) for row in state["notes"]}

    # v1 stored an ordered array without revisions. The first v2 snapshot
    # determines the base (or a collision) before any new local operation.
    entries = {}
    for row in state:
        entry = Entry(row["id"], row["text"], alternatives=row.get("alternatives", []))
        entry.reconcile(remote.get(entry.id))
        entries[entry.id] = entry
    return entries


def apply_ops(entries: dict, ops: list, remote: dict) -> None:
    for op in ops:
        key, action = op["id"], op["op"]
        if action == "add":
            if key not in entries:
                entries[key] = Entry(key, op["text"])
            continue

        entry = entries.get(key)
        if entry is None:
            continue
        if action == "resolve" and entry.conflict is not None:
            current = remote[key]
            if op["use"] == "remote":
                entry.accept(current)
            else:
                # Authorize replacement of this revision only. A later
                # change can conflict again if sending is deferred.
                entry.base = current
                entry.conflict = None
        elif entry.text is not None and entry.conflict is None:
            if action == "edit":
                entry.text = op["text"]
            elif action == "delete":
                entry.text = None


def sync(state: list | dict, request: dict) -> tuple[dict, dict]:
    remote = {row["id"]: row for row in request["remote"]}
    entries = restore(state, remote)
    apply_ops(entries, request["ops"], remote)

    sent = []
    for entry in entries.values():
        entry.reconcile(remote.get(entry.id))
        if entry.status == "pending" and len(sent) < request["limit"]:
            sent.append(entry.change())

    # Preserve the last unacknowledged intent. The next full snapshot will
    # confirm it by matching the desired text or absence of the record.
    for change in sent[:-1] if request["lose_ack"] else sent:
        entries[change["id"]].accept(None if change.get("deleted") else change)

    return report(entries, sent), {"version": 2, "notes": [vars(entry) for entry in entries.values()]}


def report(entries: dict, sent: list) -> dict:
    result = dict(sent=sent, confirmed=[], pending=[], conflict=[], deleted=[])
    for entry in entries.values():
        result[entry.status].append(entry.id)
    return result
