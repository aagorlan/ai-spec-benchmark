"""Calculate the first-response deadline in local working minutes."""

import json
import sys
from datetime import date, datetime, time, timedelta

OPEN = time(9)
CLOSE = time(18)
DAY = timedelta(days=1)


def deadline(start: datetime, minutes: int, holidays: set[date]) -> datetime:
    if minutes == 0:
        return start

    day = start.date()
    remaining = timedelta(minutes=minutes)
    while True:
        if day.weekday() < 5 and day not in holidays:
            cursor = max(start, datetime.combine(day, OPEN))
            closing = datetime.combine(day, CLOSE)
            if cursor < closing:
                available = closing - cursor
                if remaining <= available:
                    return cursor + remaining
                remaining -= available
        day += DAY


def main() -> None:
    request = json.load(sys.stdin)
    due = deadline(
        datetime.fromisoformat(request["start"]),
        request["minutes"],
        {date.fromisoformat(value) for value in request["holidays"]},
    )
    print(json.dumps({"due": due.isoformat(timespec="minutes")}))


if __name__ == "__main__":
    main()
