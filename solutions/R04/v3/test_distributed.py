import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from distributed import center_intervals, distributed_deadline


def center(name, week, offset=0, tariffs=("standard",), **options):
    return dict(id=name, offset=offset, tariffs=tariffs, week=week, **options)


class LocalScheduleTests(unittest.TestCase):
    def test_calendar_only_is_finite(self):
        support = center("exception", {"1": []}, offset=-210, calendar={
            "2027-01-02": None,
            "2026-12-31": [["23:00", "24:00"]],
            "2026-12-30": [["10:00", "11:00"]],
        })
        shifts = center_intervals(datetime(2027, 1, 1, 3), support)
        self.assertEqual(list(shifts), [
            (datetime(2027, 1, 1, 2, 30), datetime(2027, 1, 1, 3, 30))
        ])

    def test_local_holiday_replaced(self):
        support = center(
            "east", {"6": [["00:00", "24:00"]]}, offset=60,
            holidays=["2027-01-09"],
            calendar={"2027-01-09": [["01:15", "01:17"], ["00:00", "00:01"]]},
        )
        due = distributed_deadline(datetime(2027, 1, 8, 23, 55), 2, "standard", [support])
        self.assertEqual(due, datetime(2027, 1, 9, 0, 17))

    def test_consecutive_closures(self):
        support = center(
            "utc", {str(i): [["09:00", "18:00"]] for i in range(1, 6)},
            calendar={"2027-01-04": None, "2027-01-05": []},
            holidays=["2027-01-06"],
        )
        due = distributed_deadline(datetime(2027, 1, 4, 9), 3, "standard", [support])
        self.assertEqual(due, datetime(2027, 1, 7, 9, 3))


class CoverageTests(unittest.TestCase):
    def check_due(self, start, minutes, expected, *centers):
        due = distributed_deadline(datetime.fromisoformat(start), minutes, "standard", list(centers))
        self.assertEqual(due, datetime.fromisoformat(expected))

    def test_overlap_nesting_and_touching(self):
        a = center("a", {"5": [["10:00", "11:00"], ["09:00", "10:15"], ["09:30", "09:40"]]})
        b = center("b", {"5": [["10:30", "11:15"], ["11:15", "11:30"]]})
        self.check_due("2027-01-08T09:15", 135, "2027-01-08T11:30", b, a)
        self.check_due("2027-01-08T09:15", 136, "2027-01-15T09:01", a, b)

    def test_opposite_offsets(self):
        west = center("west", {"4": [["23:55", "24:00"]]}, offset=-720)
        east = center("east", {"6": [["02:00", "02:05"]]}, offset=840)
        self.check_due("2027-01-08T11:55", 10, "2027-01-08T12:05", east, west)

    def test_arrival_at_close_and_sparse_calendar(self):
        early = center("a", {}, calendar={"2027-01-08": [["07:30", "09:00"]]})
        late = center("b", {}, calendar={"2027-01-20": [["23:59", "24:00"]]})
        self.check_due("2027-01-08T09:00", 1, "2027-01-21T00:00", early, late, center("c", {}))

    def test_cross_center_overlap_and_gap(self):
        west = center("w", {"5": [["05:30", "06:30"]]}, offset=-210)
        east = center("e", {"5": [["15:15", "15:50"], ["16:15", "16:16"]]}, offset=345)
        # 09:00–10:00, 09:30–10:05, 10:30–10:31 UTC.
        self.check_due("2027-01-08T08:30", 66, "2027-01-08T10:31", west, east)

    def test_maximum_minutes_and_leap_day(self):
        full = {str(i): [["00:00", "24:00"]] for i in range(1, 8)}
        centers = [center(str(i), full, offset=i * 30) for i in range(-20, 21)]
        self.check_due("2028-02-28T00:00", 10000, "2028-03-05T22:40", *centers)


class CommandTests(unittest.TestCase):
    def check_request(self, expected, **request):
        with tempfile.TemporaryDirectory() as workdir:
            result = subprocess.run(
                [sys.executable, Path(__file__).resolve().with_name("main.py")],
                cwd=workdir,
                input=json.dumps(request, ensure_ascii=False),
                encoding="utf-8",
                capture_output=True,
                timeout=5,
                check=True,
            )
        self.assertEqual(json.loads(result.stdout), {"due": expected})
        self.assertEqual(result.stderr, "")

    def test_example_with_break(self):
        msk = center("msk", {"5": [["09:00", "12:00"], ["13:00", "18:00"]]},
                     offset=180, holidays=[], calendar={})
        self.check_request("2027-01-08T10:15", start="2027-01-08T08:45",
                           minutes=30, tariff="standard", centers=[msk])

    def test_premium_uses_selected_centers(self):
        other = center("обычный", {"5": [["00:00", "24:00"]]})
        paid = center("премиум", {"5": [["11:00", "11:05"]]}, tariffs=["extended", "premium"])
        self.check_request("2027-01-08T11:05", start="2027-01-08T09:00",
                           minutes=5, tariff="premium", centers=[other, paid])

    def test_standard_default_ignores_global_calendar(self):
        basic = center("basic", {"5": [["10:00", "12:00"]]})
        self.check_request("2027-01-08T10:02", start="2027-01-08T09:00",
                           minutes=2, holidays=["2027-01-08"], calendar={"2027-01-08": None},
                           centers=[basic])

    def test_extended_at_night(self):
        night = center("night", {"7": [["23:00", "24:00"]]}, tariffs=["extended"])
        self.check_request("2027-01-11T00:00", start="2027-01-10T23:59",
                           minutes=1, tariff="extended", centers=[night])

    def test_empty_centers_preserves_legacy_mode(self):
        self.check_request("2027-01-12T09:15", start="2027-01-08T17:45",
                           minutes=30, holidays=["2027-01-11"], centers=[])


if __name__ == "__main__":
    unittest.main()
