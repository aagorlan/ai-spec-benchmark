"""Расчёт срока первого ответа в рабочее время."""

import json
import sys
from datetime import date, datetime, time, timedelta

STANDARD_SHIFT = (time(9), time(18))
EXTENDED_SHIFT = (time(8), time(22))
DAY = timedelta(days=1)

type Shift = tuple[time, time]
type Calendar = dict[date, Shift | None]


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


def response_due(
    start: datetime,
    minutes: int,
    holidays: set[date],
    tariff: str = "standard",
    calendar: Calendar | None = None,
) -> datetime:
    remaining = timedelta(minutes=minutes)
    if tariff == "premium":
        return start + remaining

    day = start.date()
    calendar = calendar or {}
    while True:
        shift = shift_for_day(day, tariff, holidays, calendar)
        if shift is not None:
            opening, closing = shift
            begin = max(start, datetime.combine(day, opening))
            end = datetime.combine(day, closing)
            if begin < end:
                available = end - begin
                if remaining <= available:
                    return begin + remaining
                remaining -= available
        day += DAY


def main() -> None:
    ticket = json.load(sys.stdin)
    tariff = ticket.get("tariff", "standard")
    holidays: set[date] = set()
    calendar: Calendar = {}
    if tariff == "standard":
        holidays = {date.fromisoformat(value) for value in ticket["holidays"]}
        for day, shift in ticket.get("calendar", {}).items():
            key = date.fromisoformat(day)
            if shift is None:
                calendar[key] = None
            else:
                opening, closing = shift
                calendar[key] = (time.fromisoformat(opening), time.fromisoformat(closing))
    due = response_due(
        datetime.fromisoformat(ticket["start"]),
        ticket["minutes"],
        holidays,
        tariff,
        calendar,
    )
    print(json.dumps({"due": due.isoformat(timespec="minutes")}))


if __name__ == "__main__":
    main()
