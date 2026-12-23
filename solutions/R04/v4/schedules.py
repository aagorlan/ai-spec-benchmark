"""Shared working intervals for deadlines and elapsed support time."""

from collections.abc import Iterator
from datetime import date, datetime, time, timedelta

from distributed import Interval, distributed_intervals, interval_deadline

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


def local_intervals(
    start: datetime, tariff: str, holidays: set[date], calendar: Calendar
) -> Iterator[Interval]:
    if tariff == "premium":
        yield start, datetime.max
        return

    day = start.date()
    while True:
        shift = shift_for(day, tariff, holidays, calendar)
        if shift is not None:
            opening, closing = shift
            begin = max(start, datetime.combine(day, opening))
            end = datetime.combine(day, closing)
            if begin < end:
                yield begin, end
        day += timedelta(days=1)


def deadline(
    start: datetime,
    minutes: int,
    holidays: set[date],
    tariff: str = "standard",
    calendar: Calendar | None = None,
) -> datetime:
    """Return the end of the last working minute in local time."""
    intervals = local_intervals(start, tariff, holidays, calendar or {})
    return interval_deadline(intervals, minutes)


def working_intervals(start: datetime, request: dict) -> Iterator[Interval]:
    tariff = request.get("tariff", "standard")
    if request.get("centers"):
        return distributed_intervals(start, tariff, request["centers"])

    holidays: set[date] = set()
    calendar: Calendar = {}
    if tariff == "standard":
        holidays = {date.fromisoformat(day) for day in request.get("holidays", [])}
        for day, shift in request.get("calendar", {}).items():
            calendar[date.fromisoformat(day)] = (
                None if shift is None
                else (time.fromisoformat(shift[0]), time.fromisoformat(shift[1]))
            )

    return local_intervals(start, tariff, holidays, calendar)


def request_deadline(request: dict) -> datetime:
    start = datetime.fromisoformat(request["start"])
    return interval_deadline(working_intervals(start, request), request["minutes"])


def working_minutes(start: datetime, end: datetime, team: dict) -> int:
    """Count coverage of [start, end), including partial shifts."""
    elapsed = timedelta()
    for opening, closing in working_intervals(start, team):
        if opening >= end:
            break
        elapsed += min(closing, end) - opening
        if closing >= end:
            break
    return elapsed // timedelta(minutes=1)
