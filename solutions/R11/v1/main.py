"""One synchronization round for a persistent local note queue."""

import json
import sys
from pathlib import Path

STATE = Path(".notes.json")


def dispatch(notes, remote, limit, lose_ack):
    """Reconcile the full snapshot before selecting any sends."""
    server = {note["id"]: note["text"] for note in remote}
    status = {}
    sent = []
    for key, text in notes.items():
        if key in server:
            status[key] = "confirmed" if server[key] == text else "conflict"
        else:
            status[key] = "pending"
            if len(sent) < limit:
                sent.append(key)

    # A missing acknowledgement applies only to the last actual send.
    for key in sent[:-1] if lose_ack else sent:
        status[key] = "confirmed"

    result = {"sent": sent, "confirmed": [], "pending": [], "conflict": []}
    for key, group in status.items():
        result[group].append(key)
    return result


def load_notes():
    try:
        with STATE.open(encoding="utf-8") as file:
            return dict(json.load(file))
    except FileNotFoundError:
        return {}


def save_notes(notes):
    temporary = STATE.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as file:
        json.dump(list(notes.items()), file, ensure_ascii=False)
    temporary.replace(STATE)


def main():
    request = json.load(sys.stdin.buffer)
    notes = load_notes()
    original_count = len(notes)
    for note in request["add"]:
        notes.setdefault(note["id"], note["text"])

    result = dispatch(notes, request["remote"], request["limit"], request["lose_ack"])
    # The next snapshot determines all statuses. Only registrations persist.
    if len(notes) != original_count:
        save_notes(notes)
    output = json.dumps(result, ensure_ascii=False) + "\n"
    sys.stdout.buffer.write(output.encode("utf-8"))


if __name__ == "__main__":
    main()
