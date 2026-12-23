import json
import sys

from schedule import deadline, request_deadline


def main() -> None:
    request = json.load(sys.stdin)
    if request.get("version") == 4:
        from tickets import ticket_status

        result = ticket_status(request)
    else:
        due = request_deadline(request)
        result = {"due": due.isoformat(timespec="minutes")}
    print(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    main()
