import json
import subprocess
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from main import response_due


class ResponseDueTests(unittest.TestCase):
    def test_cli_from_empty_directory(self):
        script = Path(__file__).resolve().with_name("main.py")
        with TemporaryDirectory() as workdir:
            result = subprocess.run(
                [sys.executable, str(script)],
                cwd=workdir,
                input='{"start":"2027-01-08T17:45","minutes":30,"holidays":[]}',
                encoding="utf-8",
                capture_output=True,
                check=True,
            )
        self.assertEqual(json.loads(result.stdout), {"due": "2027-01-11T09:15"})

    def test_deadlines(self):
        cases = [
            ("2027-01-08T08:59", 1, [], "2027-01-08T09:01"),
            ("2027-01-08T09:00", 540, [], "2027-01-08T18:00"),
            ("2027-01-08T17:59", 1, [], "2027-01-08T18:00"),
            ("2027-01-08T18:00", 1, [], "2027-01-11T09:01"),
            ("2027-01-11T23:59", 1080, [], "2027-01-13T18:00"),
            ("2027-01-09T12:31", 541, ["2027-01-11"], "2027-01-13T09:01"),
            ("2027-01-07T17:50", 20,
             ["2027-01-11", "2027-01-08", "2027-01-09", "2027-01-08"],
             "2027-01-12T09:10"),
            ("2028-02-28T17:40", 40, [], "2028-02-29T09:20"),
            ("2028-02-29T12:00", 2, ["2028-02-29"], "2028-03-01T09:02"),
            ("2030-12-31T17:59", 2, [], "2031-01-01T09:01"),
        ]
        for start, minutes, holidays, expected in cases:
            with self.subTest(start=start, minutes=minutes):
                due = response_due(datetime.fromisoformat(start), minutes,
                                   {date.fromisoformat(d) for d in holidays})
                self.assertEqual(due, datetime.fromisoformat(expected))

    def test_maximum_minutes_against_minute_count(self):
        start = datetime(2025, 12, 24, 16, 17)
        holidays = {date(2026, 1, 1), date(2026, 1, 2)}
        cursor = start
        remaining = 10_000
        while remaining:
            if cursor.weekday() < 5 and 9 <= cursor.hour < 18 and cursor.date() not in holidays:
                remaining -= 1
            cursor += timedelta(minutes=1)
        self.assertEqual(response_due(start, 10_000, holidays), cursor)


if __name__ == "__main__":
    unittest.main()
