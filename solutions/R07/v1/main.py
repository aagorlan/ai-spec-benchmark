"""One reconciliation and delivery pass for a persistent notes queue."""

import json
import os
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

STATE = Path(".notes-queue.json")
type NoteId = str | int


@dataclass
class Note:
    id: NoteId
    text: str
    delivered: bool = False
    alternatives: list[str] = field(default_factory=list)


def load_notes() -> dict[NoteId, Note]:
    try:
        data = STATE.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    # JSON array order records each ID's original position in the queue.
    return {row["id"]: Note(**row) for row in json.loads(data)}


def save_notes(notes: dict[NoteId, Note]) -> None:
    stream = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=STATE.parent, delete=False
    )
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump([vars(note) for note in notes.values()], stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, STATE)
    finally:
        temporary.unlink(missing_ok=True)


def sync(notes: dict[NoteId, Note], request: dict) -> dict:
    added = set()
    for item in request["add"]:
        key, text = item["id"], item["text"]
        added.add(key)
        if key not in notes:
            notes[key] = Note(key, text)
        else:
            note = notes[key]
            if text != note.text and text not in note.alternatives:
                note.alternatives.append(text)

    remote = defaultdict(set)
    for item in request["remote"]:
        remote[item["id"]].add(item["text"])

    # Reconcile the entire queue, even when no sends are allowed.
    confirmed, ready, conflict = [], [], []
    for key, note in notes.items():
        if note.delivered and key not in added and not note.alternatives:
            continue
        versions = remote.get(key)
        if note.alternatives or (versions and versions != {note.text}):
            conflict.append(key)
        elif not note.delivered:
            if versions:
                confirmed.append(key)
            else:
                ready.append(key)

    sent = ready[:max(0, request["limit"])]
    # Only the acknowledged prefix leaves the queue.
    acknowledged = sent[:-1] if request["lose_ack"] else sent
    confirmed.extend(acknowledged)
    for key in confirmed:
        notes[key].delivered = True
    return {
        "sent": sent,
        "confirmed": confirmed,
        "pending": ready[len(acknowledged):],
        "conflict": conflict,
    }


def main() -> None:
    request = json.load(sys.stdin.buffer)
    notes = load_notes()
    result = sync(notes, request)
    save_notes(notes)
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
