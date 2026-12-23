import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class TariffTests(unittest.TestCase):
    def assert_due(self, start, minutes, expected, **options):
        ticket = {"start": start, "minutes": minutes, "holidays": [], **options}
        script = Path(__file__).resolve().with_name("main.py")
        with TemporaryDirectory() as workdir:
            result = subprocess.run(
                [sys.executable, str(script)],
                cwd=workdir,
                input=json.dumps(ticket),
                encoding="utf-8",
                capture_output=True,
                check=True,
            )
        self.assertEqual(json.loads(result.stdout), {"due": expected})

    def test_calendar_replaces_shift_and_overrides_holidays(self):
        options = {
            "holidays": ["2027-01-09", "2027-01-12"],
            "calendar": {
                "2027-01-08": ["10:17", "13:23"],  # Friday
                "2027-01-09": ["00:00", "00:02"],  # Saturday and holiday
                "2027-01-11": None,                # Monday
            },
        }
        cases = [
            ("2027-01-08T10:16", 1, "2027-01-08T10:18"),
            ("2027-01-08T13:22", 1, "2027-01-08T13:23"),
            ("2027-01-08T13:23", 1, "2027-01-09T00:01"),
            ("2027-01-08T13:22", 3, "2027-01-09T00:02"),
            ("2027-01-08T13:22", 4, "2027-01-13T09:01"),
        ]
        for start, minutes, expected in cases:
            with self.subTest(start=start, minutes=minutes):
                self.assert_due(start, minutes, expected, **options)

    def test_explicit_standard_without_calendar(self):
        self.assert_due(
            "2027-01-08T17:59", 2, "2027-01-12T09:01",
            tariff="standard", holidays=["2027-01-11"],
        )

    def test_extended_every_day(self):
        options = {
            "tariff": "extended",
            "holidays": ["2027-01-09"],
            "calendar": {"2027-01-08": ["09:00", "12:00"], "2027-01-09": None},
        }
        cases = [
            ("2027-01-08T07:59", 840, "2027-01-08T22:00"),
            ("2027-01-08T21:59", 2, "2027-01-09T08:01"),
            ("2027-01-08T22:00", 841, "2027-01-10T08:01"),
        ]
        for start, minutes, expected in cases:
            with self.subTest(start=start, minutes=minutes):
                self.assert_due(start, minutes, expected, **options)

    def test_premium_across_midnight_and_leap_day(self):
        self.assert_due(
            "2028-02-28T23:59", 1442, "2028-03-01T00:01",
            tariff="premium", holidays=["2028-02-29"],
            calendar={"2028-02-28": None, "2028-02-29": ["10:00", "11:00"]},
        )

    def test_premium_without_calendar(self):
        self.assert_due("2030-12-31T23:59", 1, "2031-01-01T00:00", tariff="premium")


if __name__ == "__main__":
    unittest.main()
