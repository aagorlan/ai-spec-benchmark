"""Расчёт срока первого ответа в рабочее время."""

import json
import sys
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


def due_in_intervals(
    start: datetime, minutes: int, intervals: Iterable[Interval]
) -> datetime:
    """Считать минуты в объединении интервалов, упорядоченных по началу."""
    remaining = timedelta(minutes=minutes)
    cursor = start
    for opening, closing in intervals:
        # Всё до cursor уже учтено или предшествует заявке.
        begin = max(cursor, opening)
        if closing <= begin:
            continue
        available = closing - begin
        if remaining <= available:
            return begin + remaining
        remaining -= available
        cursor = closing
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
    for day in days_from(first_day):
        shift = shift_for_day(day, tariff, holidays, calendar)
        if shift is not None:
            opening, closing = shift
            yield datetime.combine(day, opening), datetime.combine(day, closing)


def response_due(
    start: datetime,
    minutes: int,
    holidays: set[date],
    tariff: str = "standard",
    calendar: Calendar | None = None,
) -> datetime:
    if tariff == "premium":
        return start + timedelta(minutes=minutes)
    intervals = local_intervals(start.date(), tariff, holidays, calendar or {})
    return due_in_intervals(start, minutes, intervals)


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


def ticket_due(ticket: dict) -> datetime:
    start = datetime.fromisoformat(ticket["start"])
    minutes = ticket["minutes"]
    tariff = ticket.get("tariff", "standard")
    if ticket.get("centers"):
        streams = (
            center_intervals(start, center)
            for center in ticket["centers"]
            if tariff in center["tariffs"]
        )
        return due_in_intervals(start, minutes, merge(*streams))

    holidays: set[date] = set()
    calendar: Calendar = {}
    if tariff == "standard":
        holidays = {date.fromisoformat(value) for value in ticket.get("holidays", [])}
        for day, shift in ticket.get("calendar", {}).items():
            key = date.fromisoformat(day)
            if shift is None:
                calendar[key] = None
            else:
                opening, closing = shift
                calendar[key] = (time.fromisoformat(opening), time.fromisoformat(closing))
    return response_due(start, minutes, holidays, tariff, calendar)


def main() -> None:
    due = ticket_due(json.load(sys.stdin))
    print(json.dumps({"due": due.isoformat(timespec="minutes")}))


if __name__ == "__main__":
    main()
