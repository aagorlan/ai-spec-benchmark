import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).resolve().with_name("main.py")


class TariffTests(unittest.TestCase):
    def check_cli(self, start, minutes, expected, holidays=(), **options):
        request = dict(start=start, minutes=minutes, holidays=holidays, **options)
        with TemporaryDirectory() as workdir:
            result = subprocess.run(
                [sys.executable, SCRIPT],
                cwd=workdir,
                input=json.dumps(request),
                encoding="utf-8",
                capture_output=True,
                timeout=5,
                check=True,
            )
        self.assertEqual(result.stderr, "")
        self.assertEqual(json.loads(result.stdout), {"due": expected})


class StandardTests(TariffTests):
    def test_defaults(self):
        for options in ({}, {"tariff": "standard"}, {"calendar": {}},
                        {"tariff": "standard", "calendar": {}}):
            with self.subTest(options=options):
                self.check_cli("2027-01-08T17:45", 30, "2027-01-11T09:15", **options)

    def test_calendar_precedes_weekday_and_holiday(self):
        calendar = {
            "2027-01-09": ["10:17", "10:32"],
            "2027-01-11": None,
        }
        for start, minutes, expected in [
            ("2027-01-08T17:45", 30, "2027-01-09T10:32"),
            ("2027-01-08T17:45", 31, "2027-01-13T09:01"),
            ("2027-01-09T10:32", 1, "2027-01-13T09:01"),
        ]:
            with self.subTest(start=start, minutes=minutes):
                self.check_cli(start, minutes, expected,
                               holidays=["2027-01-09", "2027-01-12"],
                               calendar=calendar)

    def test_short_shift_and_late_weekend(self):
        calendar = {
            "2027-01-08": ["11:07", "11:08"],
            "2027-01-10": ["22:48", "23:59"],
        }
        for start, minutes, expected in [
            ("2027-01-08T10:00", 1, "2027-01-08T11:08"),
            ("2027-01-08T11:07", 2, "2027-01-10T22:49"),
            ("2027-01-08T12:00", 71, "2027-01-10T23:59"),
            ("2027-01-10T23:58", 2, "2027-01-11T09:01"),
        ]:
            with self.subTest(start=start, minutes=minutes):
                self.check_cli(start, minutes, expected, tariff="standard",
                               calendar=calendar)

    def test_weekday_holiday_reopened_at_midnight(self):
        self.check_cli("2028-02-28T17:59", 3, "2028-02-29T00:02",
                       holidays=["2028-02-29"],
                       calendar={"2028-02-29": ["00:00", "00:02"]})


class ExtendedTests(TariffTests):
    def test_every_day_even_with_exceptions(self):
        exceptions = {
            "holidays": ["2027-01-09", "2027-01-10"],
            "calendar": {"2027-01-09": None, "2027-01-10": ["12:00", "13:00"]},
        }
        for start, minutes, expected in [
            ("07:59", 840, "2027-01-09T22:00"),
            ("08:00", 10000, "2027-01-20T20:40"),
            ("21:59", 1, "2027-01-09T22:00"),
            ("21:59", 2, "2027-01-10T08:01"),
            ("22:00", 1, "2027-01-10T08:01"),
            ("23:59", 840, "2027-01-10T22:00"),
        ]:
            for options in ({}, exceptions):
                with self.subTest(start=start, minutes=minutes, options=options):
                    self.check_cli("2027-01-09T" + start, minutes, expected,
                                   tariff="extended", **options)


class PremiumTests(TariffTests):
    def test_continuous_across_dates(self):
        exceptions = {
            "holidays": ["2028-02-28", "2028-02-29", "2030-12-31"],
            "calendar": {"2028-02-28": ["10:00", "16:00"], "2028-02-29": None},
        }
        for start, minutes, expected in [
            ("2028-02-28T23:59", 2, "2028-02-29T00:01"),
            ("2028-02-29T00:00", 10000, "2028-03-06T22:40"),
            ("2030-12-31T23:59", 1, "2031-01-01T00:00"),
        ]:
            for options in ({}, exceptions):
                with self.subTest(start=start, options=options):
                    self.check_cli(start, minutes, expected,
                                   tariff="premium", **options)


if __name__ == "__main__":
    unittest.main()
