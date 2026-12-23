import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from main import ticket_due


def center(name, week, offset=0, tariffs=("standard",), **options):
    return dict(id=name, week=week, offset=offset, tariffs=list(tariffs), **options)


class CenterTests(unittest.TestCase):
    def assert_due(self, start, minutes, expected, centers, **options):
        ticket = dict(start=start, minutes=minutes, centers=centers, **options)
        self.assertEqual(ticket_due(ticket).isoformat(timespec="minutes"), expected)

    def test_example_from_empty_directory(self):
        ticket = {
            "start": "2027-01-08T08:45",
            "minutes": 30,
            "tariff": "standard",
            "centers": [
                center("Москва", {"5": [["09:00", "12:00"], ["13:00", "18:00"]]},
                       offset=180, holidays=[], calendar={}),
            ],
        }
        script = Path(__file__).resolve().with_name("main.py")
        with TemporaryDirectory() as workdir:
            result = subprocess.run(
                [sys.executable, str(script)], cwd=workdir,
                input=json.dumps(ticket, ensure_ascii=False),
                encoding="utf-8", capture_output=True, check=True,
            )
        self.assertEqual(json.loads(result.stdout), {"due": "2027-01-08T10:15"})

    def test_unsorted_overlapping_nested_and_touching_shifts(self):
        centers = [
            center("A", {"5": [
                ["11:00", "12:00"], ["09:30", "11:00"], ["14:00", "15:00"],
                ["09:00", "10:00"], ["09:45", "09:55"],
            ]}),
            center("B", {"5": [["05:30", "07:30"]]}, offset=-300),
            center("C", {"5": [["09:00", "10:00"]]}),
        ]
        for order in (centers, centers[::-1]):
            self.assert_due("2027-01-08T09:15", 195, "2027-01-08T12:30", order)
            self.assert_due("2027-01-08T09:15", 196, "2027-01-08T14:01", order)
            self.assert_due("2027-01-08T12:30", 1, "2027-01-08T14:01", order)

    def test_local_dates_either_side_of_utc_and_calendar_only(self):
        # В пятницу в 10:00 UTC у восточного центра суббота, у западного четверг.
        centers = [
            center("east", {}, offset=840, holidays=["2027-01-09"], calendar={
                "2027-01-09": [["00:30", "00:45"], ["00:00", "00:15"]],
            }),
            center("west", {"4": [["22:10", "22:20"]]}, offset=-720),
            center("closed", {"5": []}),
        ]
        self.assert_due("2027-01-08T09:59", 21, "2027-01-08T10:31", centers)
        self.assert_due("2027-01-08T10:00", 36, "2027-01-15T10:11", centers)

    def test_holiday_uses_local_date_at_new_year(self):
        centers = [center(
            "A", {"5": [["00:00", "01:00"]], "6": [["00:00", "01:00"]]},
            offset=60, holidays=["2027-01-01"],
        )]
        self.assert_due("2026-12-31T23:00", 1, "2027-01-01T23:01", centers)

    def test_calendar_replaces_week_and_closed_days(self):
        centers = [center(
            "A", {str(day): [["09:00", "17:00"]] for day in range(1, 8)},
            holidays=["2027-01-08", "2027-01-11"],
            calendar={
                "2027-01-08": [["12:00", "12:02"]],
                "2027-01-09": [],
                "2027-01-10": None,
            },
        )]
        self.assert_due("2027-01-08T09:00", 3, "2027-01-12T09:01", centers,
                        holidays=["2027-01-12"], calendar={"2027-01-08": None})

    def test_midnight_and_leap_day_at_fractional_hour_offset(self):
        centers = [center(
            "A", {"1": [["23:00", "24:00"]]}, offset=345,
            calendar={"2028-02-29": [["00:10", "00:30"]]},
        )]
        self.assert_due("2028-02-28T18:14", 1, "2028-02-28T18:15", centers)
        self.assert_due("2028-02-28T18:14", 2, "2028-02-28T18:26", centers)

    def test_tariff_selection_replaces_built_in_hours(self):
        centers = [
            center("A", {"5": [["00:00", "24:00"]]}),
            center("B", {"5": [["23:00", "24:00"]]}, tariffs=["premium", "extended"]),
        ]
        for tariff in ("premium", "extended"):
            with self.subTest(tariff=tariff):
                self.assert_due("2027-01-08T10:00", 60, "2027-01-09T00:00",
                                centers, tariff=tariff)

    def test_maximum_minutes_across_year(self):
        week = {str(day): [["00:00", "24:00"]] for day in range(1, 8)}
        centers = [center("A", week, offset=-210), center("B", week, offset=345)]
        self.assert_due("2030-12-31T23:59", 10_000, "2031-01-07T22:39", centers)


if __name__ == "__main__":
    unittest.main()
