import json
import subprocess
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from centers import distributed_deadline

SCRIPT = Path(__file__).resolve().with_name("main.py")


def center(name, offset, week, tariffs=("standard",), **exceptions):
    return dict(id=name, offset=offset, week=week, tariffs=tariffs, **exceptions)


class CommandTests(unittest.TestCase):
    def check_cli(self, start, minutes, expected, **options):
        request = dict(start=start, minutes=minutes, **options)
        with TemporaryDirectory() as workdir:
            result = subprocess.run(
                [sys.executable, SCRIPT],
                cwd=workdir,
                input=json.dumps(request, ensure_ascii=False),
                encoding="utf-8",
                capture_output=True,
                timeout=5,
                check=True,
            )
        self.assertEqual(result.stderr, "")
        self.assertEqual(json.loads(result.stdout), {"due": expected})


class NetworkTests(CommandTests):
    def test_break_and_default_tariff(self):
        moscow = center("Москва", 180, {"5": [["13:00", "18:00"], ["09:00", "12:00"]]})
        self.check_cli("2027-01-08T08:45", 30, "2027-01-08T10:15", centers=[moscow])

    def test_overlap_touching_and_closing(self):
        centers = [
            center("A", 0, {"5": [["09:10", "09:15"], ["09:00", "10:00"],
                                  ["09:05", "09:45"], ["09:00", "10:00"]]}),
            center("B", 330, {"5": [["15:00", "16:00"]]}),
            center("C", -240, {"5": [["06:30", "07:00"]]}),
        ]
        for order in (centers, centers[::-1]):
            self.check_cli("2027-01-08T09:00", 120, "2027-01-08T11:00",
                           centers=order, holidays=["2027-01-08"],
                           calendar={"2027-01-08": None})
        self.check_cli("2027-01-08T11:00", 1, "2027-01-15T09:01", centers=centers)

    def test_tariff_filters_centers_and_replaces_default_hours(self):
        centers = [
            center("A", 0, {"5": [["00:00", "24:00"]]}),
            center("B", 0, {"5": [["14:00", "14:01"]]}, ["extended", "premium"]),
        ]
        for tariff in ("premium", "extended"):
            with self.subTest(tariff=tariff):
                self.check_cli("2027-01-08T12:00", 1, "2027-01-08T14:01",
                               centers=centers, tariff=tariff, holidays=["2027-01-08"])


class LocalDateTests(CommandTests):
    def test_calendar_reopens_leap_day_holiday(self):
        east = center("east", 60, {"2": [["00:00", "24:00"]]}, ["premium"],
                      holidays=["2028-02-29"],
                      calendar={"2028-02-29": [["10:00", "10:30"], ["01:00", "01:01"]]})
        self.check_cli("2028-02-28T23:59", 1, "2028-02-29T00:01",
                       tariff="premium", centers=[east])

    def test_replacements_cancel_the_entire_day(self):
        week = {str(i): [["09:00", "10:00"], ["12:00", "13:00"]] for i in range(1, 8)}
        local = center("local", 0, week, holidays=["2027-01-10"],
                       calendar={"2027-01-08": [], "2027-01-09": None,
                                 "2027-01-11": [["16:00", "16:01"]]})
        self.check_cli("2027-01-08T09:00", 1, "2027-01-11T16:01", centers=[local])

    def test_extreme_offsets_different_local_dates(self):
        # At 11:59 UTC on Friday, it is Thursday in the west and Saturday in the east.
        west = center("west", -720, {"4": [["23:59", "24:00"]]})
        east = center("east", 840, {}, holidays=["2027-01-09"],
                      calendar={"2027-01-09": [["02:00", "02:01"]]})
        self.check_cli("2027-01-08T11:59", 1, "2027-01-08T12:00", centers=[east, west])
        self.check_cli("2027-01-08T11:59", 2, "2027-01-08T12:01", centers=[west, east])

    def test_finite_streams_and_long_gap(self):
        centers = [
            center("closed", 60, {"1": []}),
            center("rare", 0, {}, calendar={"2030-01-01": [["00:00", "00:01"]],
                                            "2027-01-08": [["23:59", "24:00"]],
                                            "2026-01-01": [["00:00", "24:00"]]}),
            center("extra", -30, {}, calendar={"2029-12-31": [["23:30", "23:32"]]}),
        ]
        self.check_cli("2027-01-08T00:00", 3, "2030-01-01T00:02", centers=centers)


def is_open(center, moment, tariff):
    """Minute-by-minute reference using local date and HH:MM comparisons."""
    if tariff not in center["tariffs"]:
        return False
    local = moment + timedelta(minutes=center["offset"])
    day = local.date().isoformat()
    clock = local.isoformat(timespec="minutes")[-5:]
    if day in center.get("calendar", {}):
        shifts = center["calendar"][day] or []
    elif day in center.get("holidays", []):
        return False
    else:
        shifts = center["week"].get(str(local.isoweekday()), [])
    return any(begin <= clock < end for begin, end in shifts)


class ReferenceTests(unittest.TestCase):
    def test_against_minute_count(self):
        centers = [
            center("A", 345, {"1": [["11:00", "24:00"]], "5": [["00:00", "08:00"]]},
                   holidays=["2028-02-28"],
                   calendar={"2028-02-29": [["13:20", "17:33"], ["11:11", "14:00"]]}),
            center("B", -215, {str(i): [["09:00", "12:06"], ["12:05", "17:00"]]
                               for i in range(1, 8)},
                   calendar={"2028-02-29": None, "2028-03-03": []}),
            center("C", 840, {"7": [["00:00", "24:00"]]}, ["premium"]),
        ]
        start = datetime(2028, 2, 25, 16, 45)
        cursor = start
        counted = 0
        for minutes in (1, 2, 60, 200, 540, 1000, 1440, 2881, 5000, 9999, 10000):
            while counted < minutes:
                if any(is_open(c, cursor, "standard") for c in centers):
                    counted += 1
                cursor += timedelta(minutes=1)
            with self.subTest(minutes=minutes):
                due = distributed_deadline(start, minutes, "standard", centers)
                self.assertEqual(due, cursor)


class CompatibilityTests(CommandTests):
    def test_empty_centers_and_no_centers(self):
        for options in ({}, {"centers": []}):
            with self.subTest(options=options):
                self.check_cli("2027-01-08T17:45", 30, "2027-01-09T10:32",
                               holidays=["2027-01-09"],
                               calendar={"2027-01-09": ["10:17", "10:32"]}, **options)
                self.check_cli("2027-01-08T22:00", 1, "2027-01-09T08:01",
                               tariff="extended", holidays=["2027-01-09"], **options)
                self.check_cli("2027-01-08T22:00", 1, "2027-01-08T22:01",
                               tariff="premium", holidays=["2027-01-08"], **options)


if __name__ == "__main__":
    unittest.main()
