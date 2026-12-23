import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from main import deadline


class DeadlineTests(unittest.TestCase):
    def test_command_from_empty_directory(self):
        request = {"start": "2027-01-08T17:45", "minutes": 30, "holidays": []}
        with tempfile.TemporaryDirectory() as workdir:
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("main.py").resolve())],
                cwd=workdir,
                input=json.dumps(request),
                encoding="utf-8",
                capture_output=True,
                check=True,
            )
        self.assertEqual(json.loads(result.stdout), {"due": "2027-01-11T09:15"})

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
