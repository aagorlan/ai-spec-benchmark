"""Synchronize local notes with a simulated server or other peers."""

import json
from pathlib import Path
import sys


STATE = Path(".notes.json")


def register(add):
    """Keep the original text and position of every local note."""
    notes = {}
    if STATE.exists():
        notes = dict(json.loads(STATE.read_text(encoding="utf-8")))

    previous_size = len(notes)
    for note in add:
        notes.setdefault(note["id"], note["text"])
    if len(notes) != previous_size:
        # Pairs keep ID types intact, unlike JSON object keys.
        data = json.dumps(list(notes.items()), ensure_ascii=False)
        STATE.write_text(data, encoding="utf-8")
    return notes


def synchronize(notes, remote, limit, lose_ack):
    """Recompute every status from the snapshot before selecting the batch."""
    status = {}
    missing = []
    for key, text in notes.items():
        if key in remote:
            status[key] = "confirmed" if remote[key] == text else "conflict"
        else:
            status[key] = "pending"
            missing.append(key)

    sent = missing[:limit]
    acknowledged = sent[:-1] if lose_ack else sent
    for key in acknowledged:
        status[key] = "confirmed"

    # Updating a status preserves its original insertion order.
    report = {"sent": sent, "confirmed": [], "pending": [], "conflict": []}
    for key, group in status.items():
        report[group].append(key)
    return report


def main():
    request = json.load(sys.stdin.buffer)
    if request.get("version") == 4:
        import queue_v4

        report = queue_v4.synchronize(request, STATE)
    elif request.get("version") == 3:
        import queue_v3

        report = queue_v3.synchronize(request, STATE)
    elif request.get("version") == 2:
        import queue_v2

        report = queue_v2.synchronize(request, STATE)
    else:
        notes = register(request["add"])
        remote = {note["id"]: note["text"] for note in request["remote"]}
        report = synchronize(notes, remote, request["limit"], request["lose_ack"])
    output = json.dumps(report, ensure_ascii=False)
    sys.stdout.buffer.write((output + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
