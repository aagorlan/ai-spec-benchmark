"""One synchronization round for a persistent local note queue."""

import json
import os
import sys

from event_sync import sync_v3
from peer_sync import sync_v4
from versioned_sync import sync_v2

STATE = ".notes.json"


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


def load_state():
    try:
        with open(STATE, encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        return []


def save_state(state):
    temporary = ".notes.tmp"
    with open(temporary, "w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False)
    os.replace(temporary, STATE)


def sync_v1(request, state):
    notes = dict(state)
    original_count = len(notes)
    for note in request["add"]:
        notes.setdefault(note["id"], note["text"])

    result = dispatch(notes, request["remote"], request["limit"], request["lose_ack"])
    # The next snapshot determines all statuses. Only registrations persist.
    if len(notes) != original_count:
        save_state(list(notes.items()))
    return result


def main():
    request = json.load(sys.stdin.buffer)
    state = load_state()
    version = request.get("version", 1)
    sync = {2: sync_v2, 3: sync_v3, 4: sync_v4}.get(version)
    if sync is not None:
        result, state = sync(request, state)
        save_state(state)
    else:
        result = sync_v1(request, state)
    output = json.dumps(result, ensure_ascii=False) + "\n"
    sys.stdout.buffer.write(output.encode("utf-8"))


if __name__ == "__main__":
    main()
