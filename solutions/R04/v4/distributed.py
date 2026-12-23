"""Distributed support schedules. All emitted interval boundaries are in UTC."""

from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from heapq import merge

type Interval = tuple[datetime, datetime]
type LocalShift = tuple[timedelta, timedelta]


def since_midnight(hhmm: str) -> timedelta:
    # Unlike a time object, a duration also represents a 24:00 closing.
    hours, minutes = map(int, hhmm.split(":"))
    return timedelta(hours=hours, minutes=minutes)


def parse_shifts(shifts: list[list[str]] | None) -> list[LocalShift]:
    return sorted(
        (since_midnight(begin), since_midnight(end))
        for begin, end in shifts or ()
    )


def local_schedule(
    first: date, center: dict
) -> Iterator[tuple[date, list[LocalShift]]]:
    week = {int(key): parse_shifts(shifts) for key, shifts in center["week"].items()}
    calendar = {
        date.fromisoformat(key): parse_shifts(shifts)
        for key, shifts in center.get("calendar", {}).items()
    }
    # With no recurring shifts the stream must end after the last exception.
    if not any(week.values()):
        for day in sorted(calendar):
            if day >= first and calendar[day]:
                yield day, calendar[day]
        return

    holidays = {date.fromisoformat(key) for key in center.get("holidays", [])}
    day = first
    while True:
        if day in calendar:
            shifts = calendar[day]
        elif day in holidays:
            shifts = []
        else:
            shifts = week.get(day.isoweekday(), [])
        if shifts:
            yield day, shifts
        day += timedelta(days=1)


def center_intervals(start: datetime, center: dict) -> Iterator[Interval]:
    """Yield ordered UTC shifts starting with the center's local day of arrival."""
    offset = timedelta(minutes=center["offset"])
    first = (start + offset).date()
    for day, shifts in local_schedule(first, center):
        midnight_utc = datetime.combine(day, time.min) - offset
        for opening, closing in shifts:
            yield midnight_utc + opening, midnight_utc + closing


def distributed_intervals(
    start: datetime, tariff: str, centers: list[dict]
) -> Iterator[Interval]:
    """Yield disjoint UTC coverage clipped to start."""
    streams = [
        center_intervals(start, center)
        for center in centers if tariff in center["tariffs"]
    ]
    cursor = start
    for opening, closing in merge(*streams):
        begin = max(cursor, opening)
        if closing > begin:
            yield begin, closing
            cursor = closing


def interval_deadline(intervals: Iterator[Interval], minutes: int) -> datetime:
    remaining = timedelta(minutes=minutes)
    for begin, closing in intervals:
        available = closing - begin
        if remaining <= available:
            return begin + remaining
        remaining -= available
    raise ValueError("Insufficient coverage for the requested tariff")


def distributed_deadline(
    start: datetime, minutes: int, tariff: str, centers: list[dict]
) -> datetime:
    """Return the end of the last covered minute, in UTC."""
    return interval_deadline(distributed_intervals(start, tariff, centers), minutes)
