"""One step of a resumable note queue."""

import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

import queue_v2
import queue_v3
import peer_v4

STATE = Path(".notes-queue.json")


def load_state() -> list | dict:
    if not STATE.exists():
        return []
    return json.loads(STATE.read_text(encoding="utf-8"))


def save_state(state: list | dict) -> None:
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=STATE.parent, delete=False
    ) as stream:
        json.dump(state, stream, ensure_ascii=False)
    Path(stream.name).replace(STATE)


def dispatch(notes: dict, remote: dict, limit: int, lose_ack: bool) -> dict:
    missing = [key for key in notes if key not in remote]
    sent = missing[:limit]
    acknowledged = set(sent[:-1] if lose_ack else sent)

    result = {"sent": sent, "confirmed": [], "pending": [], "conflict": []}
    # Merge existing matches and new acknowledgements in registration order.
    for key, text in notes.items():
        if key in remote:
            group = "confirmed" if remote[key] == text else "conflict"
        else:
            group = "confirmed" if key in acknowledged else "pending"
        result[group].append(key)
    return result


def run_v1(state: list, request: dict) -> dict:
    notes = dict(state)
    previous_count = len(notes)
    for note in request["add"]:
        notes.setdefault(note["id"], note["text"])
    if len(notes) != previous_count:
        save_state(list(notes.items()))

    remote = {note["id"]: note["text"] for note in request["remote"]}
    return dispatch(notes, remote, request["limit"], request["lose_ack"])


def main() -> None:
    request = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    state = load_state()
    handler = {2: queue_v2.run, 3: queue_v3.run, 4: peer_v4.run}.get(request.get("version"))
    if handler is not None:
        result, state = handler(state, request)
        save_state(state)
    else:
        result = run_v1(state, request)

    output = json.dumps(result, ensure_ascii=False)
    sys.stdout.buffer.write((output + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
