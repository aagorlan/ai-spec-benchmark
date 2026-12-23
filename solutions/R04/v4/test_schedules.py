import unittest
from datetime import datetime

from schedules import working_minutes


class WorkingMinutesTests(unittest.TestCase):
    def test_calendar_and_tariffs(self):
        start = datetime(2027, 1, 9, 7, 59)
        end = datetime(2027, 1, 9, 22, 1)
        options = dict(holidays=["2027-01-09"], calendar={"2027-01-09": ["09:00", "09:12"]})
        self.assertEqual(working_minutes(start, end, options), 12)
        for tariff, expected in [("premium", 842), ("extended", 840)]:
            self.assertEqual(working_minutes(start, end, dict(options, tariff=tariff)), expected)

    def test_utc_union_and_local_exceptions(self):
        team = dict(tariff="premium", centers=[
            dict(id="east", offset=60, tariffs=["premium"], week={},
                 holidays=["2027-01-04"], calendar={"2027-01-04": [["10:00", "10:10"]]}),
            dict(id="west", offset=-60, tariffs=["premium"], week={"1": [["08:05", "08:15"]]}),
            dict(id="other", offset=0, tariffs=["standard"], week={"1": [["00:00", "24:00"]]}),
        ])
        self.assertEqual(working_minutes(datetime(2027, 1, 4, 9), datetime(2027, 1, 4, 9, 30), team), 15)
        self.assertEqual(working_minutes(datetime(2027, 1, 4, 9, 3), datetime(2027, 1, 4, 9, 12), team), 9)

    def test_no_future_shifts(self):
        team = dict(centers=[dict(id="empty", offset=0, tariffs=["standard"], week={})])
        self.assertEqual(working_minutes(datetime(2027, 1, 1), datetime(2030, 1, 1), team), 0)
