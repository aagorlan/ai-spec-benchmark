import json
import sys
from datetime import date, datetime, time, timedelta

OPENING = time(9)
CLOSING = time(18)


def deadline(start: datetime, minutes: int, holidays: set[date]) -> datetime:
    """Return the end of the last allotted working minute in local time."""
    remaining = timedelta(minutes=minutes)
    day = start.date()
    while True:
        if day.weekday() < 5 and day not in holidays:
            begin = max(start, datetime.combine(day, OPENING))
            end = datetime.combine(day, CLOSING)
            if begin < end:
                available = end - begin
                if remaining <= available:
                    return begin + remaining
                remaining -= available
        day += timedelta(days=1)


def main() -> None:
    request = json.load(sys.stdin)
    due = deadline(
        datetime.fromisoformat(request["start"]),
        request["minutes"],
        {date.fromisoformat(day) for day in request["holidays"]},
    )
    print(json.dumps({"due": due.isoformat(timespec="minutes")}, separators=(",", ":")))


if __name__ == "__main__":
    main()
