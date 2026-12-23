import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, time
from pathlib import Path

from main import deadline


class DeadlineTests(unittest.TestCase):
    def run_command(self, request):
        with tempfile.TemporaryDirectory() as workdir:
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("main.py").resolve())],
                cwd=workdir,
                input=json.dumps(request),
                encoding="utf-8",
                capture_output=True,
                check=True,
            )
        return json.loads(result.stdout)

    def test_command_from_empty_directory(self):
        request = {"start": "2027-01-08T17:45", "minutes": 30, "holidays": []}
        self.assertEqual(self.run_command(request), {"due": "2027-01-11T09:15"})

    def test_shift_boundaries(self):
        cases = [
            ("2027-01-11T06:30", 1, "2027-01-11T09:01"),
            ("2027-01-11T09:00", 540, "2027-01-11T18:00"),
            ("2027-01-11T09:00", 541, "2027-01-12T09:01"),
            ("2027-01-11T17:59", 1, "2027-01-11T18:00"),
            ("2027-01-11T18:00", 1, "2027-01-12T09:01"),
            ("2027-01-11T23:59", 540, "2027-01-12T18:00"),
            ("2027-01-09T12:00", 0, "2027-01-09T12:00"),
            ("2027-01-10T12:00", 5 * 540, "2027-01-15T18:00"),
            ("2028-02-28T17:30", 60, "2028-02-29T09:30"),
        ]
        for start, minutes, expected in cases:
            with self.subTest(start=start, minutes=minutes):
                due = deadline(datetime.fromisoformat(start), minutes, set())
                self.assertEqual(due, datetime.fromisoformat(expected))

    def test_holidays_across_new_year(self):
        holidays = {date(2027, 1, day) for day in (1, 2, 4)}
        due = deadline(datetime(2026, 12, 31, 17, 40), 30, holidays)
        self.assertEqual(due, datetime(2027, 1, 5, 9, 10))

    def test_start_on_holiday(self):
        holidays = {date(2027, 1, 11), date(2027, 1, 12)}
        due = deadline(datetime(2027, 1, 11, 12), 90, holidays)
        self.assertEqual(due, datetime(2027, 1, 13, 10, 30))

    def test_calendar_precedence_without_explicit_tariff(self):
        request = {
            "start": "2027-01-08T14:40",
            "minutes": 25,
            "holidays": ["2027-01-09", "2027-01-12"],
            "calendar": {
                "2027-01-08": ["09:00", "14:45"],  # shortened Friday
                "2027-01-09": ["11:17", "11:27"],  # Saturday and holiday
                "2027-01-11": None,                # Monday off
                "2027-01-12": ["07:35", "15:00"],  # working holiday
            },
        }
        self.assertEqual(self.run_command(request), {"due": "2027-01-12T07:45"})

    def test_custom_shift_boundaries(self):
        calendar = {
            date(2027, 1, 10): (time(0), time(0, 1)),
            date(2027, 1, 11): (time(10, 7), time(16, 3)),
        }
        cases = [
            ("2027-01-09T23:59", 1, "2027-01-10T00:01"),
            ("2027-01-10T00:01", 1, "2027-01-11T10:08"),
            ("2027-01-11T09:30", 356, "2027-01-11T16:03"),
            ("2027-01-11T16:03", 1, "2027-01-12T09:01"),
            ("2027-01-11T16:03", 0, "2027-01-11T16:03"),
        ]
        for start, minutes, expected in cases:
            with self.subTest(start=start, minutes=minutes):
                due = deadline(datetime.fromisoformat(start), minutes, set(), "standard", calendar)
                self.assertEqual(due, datetime.fromisoformat(expected))

    def test_extended_ignores_holidays_and_calendar(self):
        request = {
            "start": "2027-01-08T21:59",
            "minutes": 842,
            "holidays": ["2027-01-09"],
            "tariff": "extended",
            "calendar": {"2027-01-09": None, "2027-01-10": ["12:00", "14:00"]},
        }
        self.assertEqual(self.run_command(request), {"due": "2027-01-10T08:01"})

    def test_extended_boundaries(self):
        cases = [
            ("2027-01-09T07:59", 840, "2027-01-09T22:00"),
            ("2027-01-09T22:00", 1, "2027-01-10T08:01"),
            ("2027-01-09T23:59", 0, "2027-01-09T23:59"),
        ]
        for start, minutes, expected in cases:
            with self.subTest(start=start, minutes=minutes):
                due = deadline(datetime.fromisoformat(start), minutes, set(), "extended")
                self.assertEqual(due, datetime.fromisoformat(expected))

    def test_premium_across_midnight_and_leap_day(self):
        request = {
            "start": "2028-02-28T23:59",
            "minutes": 1441,
            "holidays": ["2028-02-29"],
            "tariff": "premium",
            "calendar": {"2028-02-28": None, "2028-02-29": ["09:00", "12:00"]},
        }
        self.assertEqual(self.run_command(request), {"due": "2028-03-01T00:00"})
