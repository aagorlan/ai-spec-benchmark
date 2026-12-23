"""Combine the local schedules of support centers on a single UTC timeline."""

from collections.abc import Iterable, Iterator
from datetime import date, datetime, timedelta
from heapq import merge
from itertools import count
from typing import NotRequired, TypedDict

DAY_MINUTES = 24 * 60
type Shifts = list[list[str]]
type Interval = tuple[int, int]


class Center(TypedDict):
    id: str
    offset: int
    tariffs: list[str]
    week: dict[str, Shifts]
    holidays: NotRequired[list[str]]
    calendar: NotRequired[dict[str, Shifts | None]]


def minute_of_day(clock: str) -> int:
    hour, minute = map(int, clock.split(":"))
    return hour * 60 + minute  # 24:00 is the next midnight.


def parse_shifts(shifts: Shifts | None) -> list[Interval]:
    return sorted((minute_of_day(a), minute_of_day(b)) for a, b in shifts or [])


def utc_intervals(center: Center, start: datetime) -> Iterator[Interval]:
    """Yield shifts ordered by opening time, in minutes relative to start."""
    week = {int(key): parse_shifts(value) for key, value in center["week"].items()}
    exceptions: dict[int, list[Interval]] = {
        date.fromisoformat(key).toordinal(): [] for key in center.get("holidays", [])
    }
    for key, shifts in center.get("calendar", {}).items():
        exceptions[date.fromisoformat(key).toordinal()] = parse_shifts(shifts)

    utc_minute = start.hour * 60 + start.minute
    day_delta, local_minute = divmod(utc_minute + center["offset"], DAY_MINUTES)
    first_day = start.date().toordinal() + day_delta
    days: Iterable[int]
    if any(week.values()):
        days = count(first_day)
    else:
        # A center without regular shifts may have only finitely many openings.
        days = sorted(day for day in exceptions if day >= first_day)

    for day in days:
        weekday = (day - 1) % 7 + 1  # Ordinal 1 was a Monday.
        midnight = (day - first_day) * DAY_MINUTES - local_minute
        for opening, closing in exceptions.get(day, week.get(weekday, [])):
            yield midnight + opening, midnight + closing


def distributed_deadline(
    start: datetime, minutes: int, centers: list[Center], tariff: str = "standard"
) -> datetime:
    if minutes == 0:
        return start

    schedules = (
        utc_intervals(center, start) for center in centers if tariff in center["tariffs"]
    )
    cursor = 0
    for opening, closing in merge(*schedules):
        # Discard both the time before start and any overlap already counted.
        cursor = max(cursor, opening)
        if closing <= cursor:
            continue
        if minutes <= closing - cursor:
            return start + timedelta(minutes=cursor + minutes)
        minutes -= closing - cursor
        cursor = closing
    raise ValueError("Insufficient support availability")
