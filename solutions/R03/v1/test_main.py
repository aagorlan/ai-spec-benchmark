import json
import subprocess
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from main import deadline

SCRIPT = Path(__file__).resolve().with_name("main.py")


class DeadlineTests(unittest.TestCase):
    def check_cli(self, start, minutes, expected, holidays=()):
        request = {"start": start, "minutes": minutes, "holidays": holidays}
        with TemporaryDirectory() as workdir:
            result = subprocess.run(
                [sys.executable, SCRIPT],
                cwd=workdir,
                input=json.dumps(request),
                capture_output=True,
                encoding="utf-8",
                check=True,
                timeout=5,
            )
            self.assertEqual(result.stderr, "")
            self.assertEqual(json.loads(result.stdout), {"due": expected})

    def test_same_day(self):
        for start, minutes, due in [
            ("09:00", 540, "18:00"),
            ("17:59", 1, "18:00"),
            ("08:59", 30, "09:30"),
            ("12:05", 67, "13:12"),
        ]:
            with self.subTest(start=start):
                self.check_cli("2027-01-08T" + start, minutes, "2027-01-08T" + due)

    def test_across_shifts(self):
        for start, minutes, expected, holidays in [
            ("2027-01-08T17:45", 30, "2027-01-11T09:15", []),
            ("2027-01-08T17:45", 30, "2027-01-12T09:15", ["2027-01-11"]),
            ("2027-01-08T18:00", 1, "2027-01-11T09:01", []),
            ("2025-01-06T09:00", 10000, "2025-01-30T13:40", []),
            ("2027-01-09T14:00", 1080, "2027-01-12T18:00", []),
            ("2027-01-10T00:00", 541, "2027-01-12T09:01", []),
            ("2028-02-28T17:59", 2, "2028-02-29T09:01", []),
            ("2030-12-31T23:59", 1, "2031-01-01T09:01", []),
        ]:
            with self.subTest(start=start, holidays=holidays):
                self.check_cli(start, minutes, expected, holidays)

    def test_holiday_run(self):
        dates = ["2027-01-08", "2027-01-11", "2027-01-12"]
        for holidays in [dates, dates[::-1] + ["2027-01-11", "2027-01-09"]]:
            with self.subTest(holidays=holidays):
                self.check_cli("2027-01-08T12:00", 30, "2027-01-13T09:30", holidays)

    def test_every_limit_against_minute_count(self):
        start = datetime(2028, 2, 25, 17, 47)
        holidays = {date(2028, 2, 28), date(2028, 3, 1)}
        cursor = start
        step = timedelta(minutes=1)
        for minutes in range(1, 10001):
            while (cursor.isoweekday() > 5 or cursor.date() in holidays
                   or not 9 <= cursor.hour < 18):
                cursor += step
            cursor += step
            self.assertEqual(deadline(start, minutes, holidays), cursor, minutes)


if __name__ == "__main__":
    unittest.main()
