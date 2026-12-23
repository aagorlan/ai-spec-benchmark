import json
import sys
from datetime import date, datetime, time, timedelta

type Shift = tuple[time, time]
type Calendar = dict[date, Shift | None]

STANDARD_SHIFT = time(9), time(18)
EXTENDED_SHIFT = time(8), time(22)


def shift_for(
    day: date, tariff: str, holidays: set[date], calendar: Calendar
) -> Shift | None:
    if tariff == "extended":
        return EXTENDED_SHIFT
    if day in calendar:
        return calendar[day]
    if day.weekday() < 5 and day not in holidays:
        return STANDARD_SHIFT
    return None


def deadline(
    start: datetime,
    minutes: int,
    holidays: set[date],
    tariff: str = "standard",
    calendar: Calendar | None = None,
) -> datetime:
    """Return the end of the last working minute in local time."""
    remaining = timedelta(minutes=minutes)
    if tariff == "premium":
        return start + remaining

    if calendar is None:
        calendar = {}
    day = start.date()
    while True:
        shift = shift_for(day, tariff, holidays, calendar)
        if shift is not None:
            opening, closing = shift
            begin = max(start, datetime.combine(day, opening))
            end = datetime.combine(day, closing)
            if begin < end:
                available = end - begin
                if remaining <= available:
                    return begin + remaining
                remaining -= available
        day += timedelta(days=1)


def main() -> None:
    request = json.load(sys.stdin.buffer)
    tariff = request.get("tariff", "standard")
    holidays: set[date] = set()
    calendar: Calendar = {}
    if tariff == "standard":
        holidays = {date.fromisoformat(day) for day in request["holidays"]}
        for day, shift in request.get("calendar", {}).items():
            calendar[date.fromisoformat(day)] = (
                None if shift is None
                else (time.fromisoformat(shift[0]), time.fromisoformat(shift[1]))
            )

    due = deadline(
        datetime.fromisoformat(request["start"]),
        request["minutes"],
        holidays,
        tariff,
        calendar,
    )
    print(json.dumps({"due": due.isoformat(timespec="minutes")}, separators=(",", ":")))


if __name__ == "__main__":
    main()
