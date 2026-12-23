import json
import sys

from history import process_request
from schedules import deadline, request_deadline, shift_for


def main() -> None:
    request = json.load(sys.stdin.buffer)
    if request.get("version") == 4:
        response = process_request(request)
    else:
        due = request_deadline(request)
        response = {"due": due.isoformat(timespec="minutes")}
    print(json.dumps(response, separators=(",", ":")))


if __name__ == "__main__":
    main()
