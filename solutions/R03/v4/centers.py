"""Combine the local schedules of support centers on a single UTC timeline."""

from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from heapq import merge

type Shifts = list[tuple[timedelta, timedelta]]


def since_midnight(value: str) -> timedelta:
    """A duration also represents the end of day, 24:00."""
    hours, minutes = map(int, value.split(":"))
    return timedelta(hours=hours, minutes=minutes)


def sorted_shifts(shifts: list[list[str]]) -> Shifts:
    return sorted((since_midnight(begin), since_midnight(end)) for begin, end in shifts)


def local_schedule(center: dict, day: date) -> Iterator[tuple[date, Shifts]]:
    week = {int(key): sorted_shifts(shifts) for key, shifts in center["week"].items()}
    overrides: dict[date, Shifts] = {
        date.fromisoformat(key): [] for key in center.get("holidays", [])
    }
    for key, shifts in center.get("calendar", {}).items():
        overrides[date.fromisoformat(key)] = sorted_shifts(shifts or [])

    # A center without weekly openings must stop after its last exceptional day.
    if not any(week.values()):
        for special_day, shifts in sorted(overrides.items()):
            if special_day >= day and shifts:
                yield special_day, shifts
        return

    while True:
        shifts = overrides.get(day, week.get(day.isoweekday(), []))
        if shifts:
            yield day, shifts
        day += timedelta(days=1)


def utc_intervals(center: dict, start: datetime) -> Iterator[tuple[datetime, datetime]]:
    offset = timedelta(minutes=center["offset"])
    first_day = (start + offset).date()
    for day, shifts in local_schedule(center, first_day):
        midnight_utc = datetime.combine(day, time.min) - offset
        for opening, closing in shifts:
            yield midnight_utc + opening, midnight_utc + closing


def distributed_intervals(
    start: datetime, tariff: str, centers: list[dict]
) -> Iterator[tuple[datetime, datetime]]:
    """Yield disjoint portions of eligible UTC shifts, clipped at start."""
    streams = [utc_intervals(c, start) for c in centers if tariff in c["tariffs"]]
    cursor = start
    for opening, closing in merge(*streams):
        begin = max(cursor, opening)
        if closing > begin:
            yield begin, closing
            cursor = closing


def end_of_minutes(
    intervals: Iterator[tuple[datetime, datetime]], minutes: int
) -> datetime:
    remaining = timedelta(minutes=minutes)
    for begin, end in intervals:
        if remaining <= end - begin:
            return begin + remaining
        remaining -= end - begin
    raise ValueError("Insufficient scheduled working time")


def distributed_deadline(
    start: datetime, minutes: int, tariff: str, centers: list[dict]
) -> datetime:
    return end_of_minutes(distributed_intervals(start, tariff, centers), minutes)
