"""Calculate a first-response deadline or query a ticket's SLA history."""

import json
import sys
from datetime import date, datetime

from schedule import Calendar, Schedule


def deadline(
    start: datetime,
    minutes: int,
    holidays: set[date],
    tariff: str = "standard",
    calendar: Calendar | None = None,
) -> datetime:
    return Schedule(tariff, holidays, calendar or {}).deadline(start, minutes)


def calculate(request: dict) -> datetime:
    start = datetime.fromisoformat(request["start"])
    return Schedule.from_config(request).deadline(start, request["minutes"])


def main() -> None:
    request = json.load(sys.stdin)
    if request.get("version") == 4:
        from history import query_ticket

        result = query_ticket(request)
    else:
        result = {"due": calculate(request).isoformat(timespec="minutes")}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
