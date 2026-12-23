import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class TariffTests(unittest.TestCase):
    def check_due(self, start, minutes, expected, holidays=(), **options):
        request = dict(start=start, minutes=minutes, holidays=holidays, **options)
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

    def test_explicit_defaults(self):
        self.check_due("2027-01-08T17:45", 30, "2027-01-11T09:15",
                       tariff="standard", calendar={})

    def test_shift_overrides_weekend_and_holiday(self):
        self.check_due("2027-01-09T09:30", 30, "2027-01-09T10:47",
                       holidays=["2027-01-09"],
                       calendar={"2027-01-09": ["10:17", "10:47"]})

    def test_closed_weekday(self):
        self.check_due("2027-01-04T12:00", 5, "2027-01-05T09:05",
                       calendar={"2027-01-04": None})

    def test_start_at_custom_close(self):
        self.check_due("2027-01-08T13:15", 1, "2027-01-11T09:01",
                       tariff="standard", calendar={"2027-01-08": ["09:00", "13:15"]})

    def test_multiple_overrides(self):
        self.check_due("2027-01-08T13:13", 5, "2027-01-13T09:01",
                       tariff="standard", holidays=["2027-01-12"],
                       calendar={
                           "2027-01-08": ["09:00", "13:15"],
                           "2027-01-09": ["10:17", "10:19"],
                           "2027-01-11": None,
                       })

    def test_shift_replaces_normal_hours(self):
        self.check_due("2027-01-04T11:00", 2, "2027-01-05T00:01",
                       calendar={
                           "2027-01-04": ["20:43", "20:44"],
                           "2027-01-05": ["00:00", "00:01"],
                       })

    def test_extended_full_shift(self):
        self.check_due("2027-01-09T07:59", 840, "2027-01-09T22:00",
                       tariff="extended", holidays=["2027-01-09"],
                       calendar={"2027-01-09": None})

    def test_extended_start_at_close(self):
        self.check_due("2027-01-09T22:00", 1, "2027-01-10T08:01", tariff="extended")

    def test_extended_carry(self):
        self.check_due("2027-01-09T21:59", 2, "2027-01-10T08:01",
                       tariff="extended", calendar={"2027-01-10": ["12:00", "17:00"]})

    def test_extended_maximum(self):
        self.check_due("2027-01-09T08:00", 10_000, "2027-01-20T20:40", tariff="extended")

    def test_premium_midnight(self):
        self.check_due("2028-02-28T23:59", 2, "2028-02-29T00:01",
                       tariff="premium", holidays=["2028-02-29"],
                       calendar={"2028-02-29": None})

    def test_premium_maximum(self):
        self.check_due("2027-01-08T13:15", 10_000, "2027-01-15T11:55",
                       tariff="premium", calendar={"2027-01-08": ["09:00", "13:15"]})


if __name__ == "__main__":
    unittest.main()
