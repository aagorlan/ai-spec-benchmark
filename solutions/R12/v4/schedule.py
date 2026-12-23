"""Рабочие интервалы команд и расчёт срока первого ответа."""

from collections.abc import Iterable, Iterator
from datetime import date, datetime, time, timedelta
from heapq import merge

STANDARD_SHIFT = (time(9), time(18))
EXTENDED_SHIFT = (time(8), time(22))
DAY = timedelta(days=1)

type Shift = tuple[time, time]
type Calendar = dict[date, Shift | None]
type Interval = tuple[datetime, datetime]


def days_from(day: date) -> Iterator[date]:
    while True:
        yield day
        day += DAY


def working_intervals(start: datetime, intervals: Iterable[Interval]) -> Iterator[Interval]:
    """Убрать повторы минут из потока смен, упорядоченных по началу."""
    cursor = start
    for opening, closing in intervals:
        begin = max(cursor, opening)
        if closing > begin:
            yield begin, closing
            cursor = closing


def due_in_intervals(
    start: datetime, minutes: int, intervals: Iterable[Interval]
) -> datetime:
    remaining = timedelta(minutes=minutes)
    for begin, closing in working_intervals(start, intervals):
        available = closing - begin
        if remaining <= available:
            return begin + remaining
        remaining -= available
    raise ValueError("Недостаточно рабочих минут")


def shift_for_day(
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
    first_day: date, tariff: str, holidays: set[date], calendar: Calendar
) -> Iterator[Interval]:
    if tariff == "premium":
        yield datetime.combine(first_day, time.min), datetime.max
        return
    for day in days_from(first_day):
        shift = shift_for_day(day, tariff, holidays, calendar)
        if shift is not None:
            opening, closing = shift
            yield datetime.combine(day, opening), datetime.combine(day, closing)


def since_midnight(value: str) -> timedelta:
    # 24:00 соответствует полуночи следующего дня.
    hours, minutes = map(int, value.split(":"))
    return timedelta(hours=hours, minutes=minutes)


def parse_shifts(shifts: list[list[str]] | None) -> list[tuple[timedelta, timedelta]]:
    return sorted(
        (since_midnight(opening), since_midnight(closing))
        for opening, closing in shifts or []
        if opening < closing
    )


def center_intervals(start: datetime, center: dict) -> Iterator[Interval]:
    """Выдать смены одного центра в UTC в порядке их начала."""
    offset = timedelta(minutes=center["offset"])
    first_day = (start + offset).date()
    week = {int(key): parse_shifts(shifts) for key, shifts in center["week"].items()}
    holidays = {date.fromisoformat(day) for day in center.get("holidays", [])}
    calendar = {
        date.fromisoformat(day): parse_shifts(shifts)
        for day, shifts in center.get("calendar", {}).items()
    }

    # Без регулярных смен поток конечен, даже если другие центры работают.
    days: Iterable[date]
    if any(week.values()):
        days = days_from(first_day)
    else:
        days = sorted(day for day in calendar if day >= first_day)

    for day in days:
        if day in calendar:
            shifts = calendar[day]
        elif day in holidays:
            continue
        else:
            shifts = week.get(day.isoweekday(), [])
        if not shifts:
            continue
        midnight_utc = datetime.combine(day, time.min) - offset
        for opening, closing in shifts:
            yield midnight_utc + opening, midnight_utc + closing


def team_intervals(start: datetime, team: dict) -> Iterator[Interval]:
    tariff = team.get("tariff", "standard")
    if team.get("centers"):
        return merge(*(
            center_intervals(start, center)
            for center in team["centers"]
            if tariff in center["tariffs"]
        ))

    holidays: set[date] = set()
    calendar: Calendar = {}
    if tariff == "standard":
        holidays = {date.fromisoformat(value) for value in team.get("holidays", [])}
        for day, shift in team.get("calendar", {}).items():
            key = date.fromisoformat(day)
            if shift is None:
                calendar[key] = None
            else:
                opening, closing = shift
                calendar[key] = (time.fromisoformat(opening), time.fromisoformat(closing))
    return local_intervals(start.date(), tariff, holidays, calendar)


def ticket_due(ticket: dict) -> datetime:
    start = datetime.fromisoformat(ticket["start"])
    return due_in_intervals(start, ticket["minutes"], team_intervals(start, ticket))


def response_due(
    start: datetime,
    minutes: int,
    holidays: set[date],
    tariff: str = "standard",
    calendar: Calendar | None = None,
) -> datetime:
    intervals = local_intervals(start.date(), tariff, holidays, calendar or {})
    return due_in_intervals(start, minutes, intervals)
