"""Расчёт срока первого ответа в рабочее время."""

import json
import sys
from datetime import date, datetime, time, timedelta

OPEN = time(9)
CLOSE = time(18)
DAY = timedelta(days=1)


def response_due(start: datetime, minutes: int, holidays: set[date]) -> datetime:
    day = start.date()
    remaining = timedelta(minutes=minutes)
    while True:
        if day.weekday() < 5 and day not in holidays:
            begin = max(start, datetime.combine(day, OPEN))
            end = datetime.combine(day, CLOSE)
            if begin < end:
                available = end - begin
                if remaining <= available:
                    return begin + remaining
                remaining -= available
        day += DAY


def main() -> None:
    ticket = json.load(sys.stdin)
    due = response_due(
        datetime.fromisoformat(ticket["start"]),
        ticket["minutes"],
        {date.fromisoformat(value) for value in ticket["holidays"]},
    )
    print(json.dumps({"due": due.isoformat(timespec="minutes")}))


if __name__ == "__main__":
    main()
