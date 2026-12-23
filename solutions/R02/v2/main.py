"""Calculate the first-response deadline in local working minutes."""

import json
import sys
from datetime import date, datetime, time, timedelta

type Shift = tuple[time, time]
type Calendar = dict[date, Shift | None]

STANDARD = time(9), time(18)
EXTENDED = time(8), time(22)
DAY = timedelta(days=1)


def deadline(
    start: datetime,
    minutes: int,
    holidays: set[date],
    tariff: str = "standard",
    calendar: Calendar | None = None,
) -> datetime:
    remaining = timedelta(minutes=minutes)
    if minutes == 0 or tariff == "premium":
        return start + remaining

    day = start.date()
    while True:
        if tariff == "extended":
            shift = EXTENDED
        elif calendar is not None and day in calendar:
            shift = calendar[day]
        elif day.weekday() < 5 and day not in holidays:
            shift = STANDARD
        else:
            shift = None

        if shift is not None:
            opens, closes = shift
            cursor = max(start, datetime.combine(day, opens))
            closing = datetime.combine(day, closes)
            if cursor < closing:
                available = closing - cursor
                if remaining <= available:
                    return cursor + remaining
                remaining -= available
        day += DAY


def main() -> None:
    request = json.load(sys.stdin)
    tariff = request.get("tariff", "standard")
    holidays = set()
    calendar: Calendar = {}
    if tariff == "standard":
        holidays = {date.fromisoformat(value) for value in request["holidays"]}
        for key, hours in request.get("calendar", {}).items():
            day = date.fromisoformat(key)
            if hours is None:
                calendar[day] = None
            else:
                opening, closing = hours
                calendar[day] = time.fromisoformat(opening), time.fromisoformat(closing)

    due = deadline(
        datetime.fromisoformat(request["start"]),
        request["minutes"],
        holidays,
        tariff,
        calendar,
    )
    print(json.dumps({"due": due.isoformat(timespec="minutes")}))


if __name__ == "__main__":
    main()
