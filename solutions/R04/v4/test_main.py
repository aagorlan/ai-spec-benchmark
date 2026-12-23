import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from main import deadline


class DeadlineTests(unittest.TestCase):
    def check_due(self, start, minutes, expected, holidays=()):
        result = deadline(
            datetime.fromisoformat(start),
            minutes,
            {date.fromisoformat(day) for day in holidays},
        )
        self.assertEqual(result, datetime.fromisoformat(expected))

    def test_before_open(self):
        self.check_due("2027-01-04T08:59", 1, "2027-01-04T09:01")

    def test_full_shift(self):
        self.check_due("2027-01-04T09:00", 540, "2027-01-04T18:00")

    def test_last_minute(self):
        self.check_due("2027-01-08T17:59", 1, "2027-01-08T18:00")
        self.check_due("2027-01-08T17:59", 2, "2027-01-11T09:01")

    def test_closed_then_weekend_and_holidays(self):
        self.check_due("2027-01-08T18:00", 10, "2027-01-13T09:10",
                       ["2027-01-11", "2027-01-12"])

    def test_holiday_start(self):
        self.check_due("2027-01-06T14:00", 60, "2027-01-07T10:00",
                       ["2027-01-06"])

    def test_weekend_start(self):
        self.check_due("2027-01-09T12:15", 540, "2027-01-11T18:00")

    def test_after_close(self):
        self.check_due("2027-01-04T23:59", 541, "2027-01-06T09:01")

    def test_leap_day(self):
        self.check_due("2028-02-28T17:00", 90, "2028-02-29T09:30")

    def test_maximum_minutes(self):
        self.check_due("2027-01-04T09:00", 10_000, "2027-01-28T13:40")

    def test_new_year(self):
        self.check_due("2030-12-31T17:55", 10, "2031-01-01T09:05")

    def test_duplicate_holidays(self):
        self.check_due("2025-12-31T17:55", 10, "2026-01-02T09:05",
                       ["2026-01-01", "2026-01-01"])


class CommandTests(unittest.TestCase):
    def check_request(self, holidays, expected):
        request = {"start": "2027-01-08T17:45", "minutes": 30, "holidays": holidays}
        with tempfile.TemporaryDirectory() as workdir:
            result = subprocess.run(
                [sys.executable, Path(__file__).resolve().with_name("main.py")],
                cwd=workdir,
                input=json.dumps(request),
                encoding="utf-8",
                capture_output=True,
                check=True,
                timeout=5,
            )
        self.assertEqual(json.loads(result.stdout), {"due": expected})
        self.assertEqual(result.stderr, "")

    def test_example(self):
        self.check_request([], "2027-01-11T09:15")

    def test_weekend_and_monday_holiday(self):
        self.check_request(["2027-01-11", "2027-01-09", "2027-01-11"],
                           "2027-01-12T09:15")


if __name__ == "__main__":
    unittest.main()
