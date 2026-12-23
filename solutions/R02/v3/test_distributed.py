import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from main import calculate


def center(name, offset, week, tariffs=("standard",), **kwargs):
    return dict(id=name, offset=offset, week=week, tariffs=list(tariffs), **kwargs)


class DistributedTests(unittest.TestCase):
    def assert_due(self, start, minutes, centers, expected, **kwargs):
        request = dict(start=start, minutes=minutes, centers=centers, **kwargs)
        self.assertEqual(calculate(request).isoformat(timespec="minutes"), expected)

    def test_example_from_empty_directory(self):
        request = {
            "start": "2027-01-08T08:45",
            "minutes": 30,
            "tariff": "standard",
            "centers": [
                center("msk", 180, {"5": [["09:00", "12:00"], ["13:00", "18:00"]]}),
            ],
        }
        with tempfile.TemporaryDirectory() as workdir:
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("main.py").resolve())],
                cwd=workdir,
                input=json.dumps(request),
                encoding="utf-8",
                capture_output=True,
                check=True,
            )
        self.assertEqual(json.loads(result.stdout), {"due": "2027-01-08T10:15"})

    def test_union_unordered_nested_touching_and_overlapping_shifts(self):
        centers = [
            center("A", 0, {"5": [
                ["12:00", "12:30"], ["09:30", "10:00"], ["09:00", "10:30"],
                ["10:15", "11:00"], ["09:00", "10:30"],
            ]}),
            center("B", 75, {"5": [["12:00", "12:45"]]}),
            center("C", -30, {"5": [["11:00", "11:30"]]}),
        ]
        # The UTC union is [09:00, 12:30) each Friday.
        self.assert_due("2027-01-08T09:15", 195, centers, "2027-01-08T12:30")
        self.assert_due("2027-01-08T09:15", 196, centers[::-1], "2027-01-15T09:01")
        self.assert_due("2027-01-08T12:30", 1, centers, "2027-01-15T09:01")

    def test_opposite_offsets_on_different_local_dates(self):
        # At 11:00 UTC on Jan 1, local dates are Dec 31 and Jan 2.
        centers = [
            center("west", -720, {"4": [["23:00", "23:40"]]}),
            center("east", 840, {"6": [["01:30", "02:00"]]}),
        ]
        self.assert_due("2027-01-01T11:00", 60, centers, "2027-01-01T12:00")

    def test_local_calendar_replaces_holiday_and_week(self):
        centers = [
            center(
                "east", 345, {str(d): [["00:00", "24:00"]] for d in range(1, 8)},
                holidays=["2028-02-29", "2028-03-03"],
                calendar={
                    "2028-02-29": [["23:55", "24:00"], ["00:00", "00:02"]],
                    "2028-03-01": None,
                    "2028-03-02": [],
                },
            )
        ]
        # Local Feb 29 at 00:01, six minutes through midnight and one on Mar 4.
        self.assert_due("2028-02-28T18:16", 7, centers, "2028-03-03T18:16")

    def test_tariff_filter_and_no_global_overrides(self):
        centers = [
            center("other", 0, {"5": [["00:00", "24:00"]]}, ["standard"]),
            center("both", 0, {"5": [["23:45", "24:00"]]}, ["premium", "extended"]),
        ]
        for tariff in ("premium", "extended"):
            with self.subTest(tariff=tariff):
                self.assert_due(
                    "2027-01-08T08:00", 15, centers, "2027-01-09T00:00",
                    tariff=tariff, holidays=["2027-01-08"], calendar={"2027-01-08": None},
                )

    def test_calendar_only_and_closed_centers(self):
        centers = [
            center("never", 0, {"1": []}),
            center("once", -210, {}, calendar={"2027-01-09": [["23:57", "24:00"]]}),
            center("regular", 0, {"7": [["10:00", "11:00"]]}),
        ]
        self.assert_due(
            "2027-01-10T03:27", 4, centers, "2027-01-10T10:01",
            holidays=["2027-01-10"], calendar={"2027-01-10": None},
        )

    def test_zero_and_empty_centers(self):
        self.assert_due("2027-01-10T18:30", 0, [center("closed", 0, {})], "2027-01-10T18:30")
        self.assert_due("2027-01-10T18:30", 1, [], "2027-01-11T09:01", holidays=[])
