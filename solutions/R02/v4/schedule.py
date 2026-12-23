"""One working-time calendar for both deadlines and elapsed minutes."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from distributed import Center, DAY_MINUTES, Interval, distributed_intervals

type Shift = tuple[time, time]
type Calendar = dict[date, Shift | None]

STANDARD = time(9), time(18)
EXTENDED = time(8), time(22)
MINUTE = timedelta(minutes=1)


@dataclass
class Schedule:
    tariff: str = "standard"
    holidays: set[date] = field(default_factory=set)
    calendar: Calendar = field(default_factory=dict)
    centers: list[Center] = field(default_factory=list)

    @classmethod
    def from_config(cls, config: dict) -> "Schedule":
        schedule = cls(config.get("tariff", "standard"), centers=config.get("centers", []))
        if not schedule.centers and schedule.tariff == "standard":
            schedule.holidays = {date.fromisoformat(d) for d in config.get("holidays", [])}
            for key, hours in config.get("calendar", {}).items():
                day = date.fromisoformat(key)
                if hours is None:
                    schedule.calendar[day] = None
                else:
                    opening, closing = hours
                    schedule.calendar[day] = time.fromisoformat(opening), time.fromisoformat(closing)
        return schedule

    def _shift(self, day: date) -> Shift | None:
        if self.tariff == "extended":
            return EXTENDED
        if day in self.calendar:
            return self.calendar[day]
        if day.weekday() < 5 and day not in self.holidays:
            return STANDARD
        return None

    def intervals(self, start: datetime) -> Iterator[Interval]:
        """Disjoint shifts, measured in whole minutes from start."""
        if self.centers:
            yield from distributed_intervals(start, self.centers, self.tariff)
            return
        if self.tariff == "premium":
            yield 0, (datetime.max - start) // MINUTE
            return
        day = start.date()
        midnight = -(start.hour * 60 + start.minute)
        while True:
            shift = self._shift(day)
            if shift:
                opens, closes = shift
                begin = max(0, midnight + opens.hour * 60 + opens.minute)
                end = midnight + closes.hour * 60 + closes.minute
                if begin < end:
                    yield begin, end
            if day == date.max:
                return
            day += timedelta(days=1)
            midnight += DAY_MINUTES

    def deadline(self, start: datetime, minutes: int) -> datetime:
        if minutes == 0:
            return start
        for begin, end in self.intervals(start):
            if minutes <= end - begin:
                return start + (begin + minutes) * MINUTE
            minutes -= end - begin
        raise ValueError("Insufficient support availability")

    def elapsed(self, start: datetime, stop: datetime) -> int:
        duration = (stop - start) // MINUTE
        if duration == 0:
            return duration
        used = 0
        for begin, end in self.intervals(start):
            if begin >= duration:
                break
            used += min(end, duration) - begin
            if end >= duration:
                break
        return used
