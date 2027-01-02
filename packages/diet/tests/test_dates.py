"""Which day "today" and "days ago" are, with a fixed clock."""
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

from packages.diet import dates
from packages.diet.store import Invalid


def at(*clock):
    return mock.patch.object(dates, "_utc_now", lambda: datetime(*clock, tzinfo=timezone.utc))


class Dates(unittest.TestCase):
    def test_the_day_is_the_devices(self):
        with at(2026, 3, 10, 23, 30):
            self.assertEqual(dates.today("Asia/Tokyo").isoformat(), "2026-03-11")
            self.assertEqual(dates.today("America/Los_Angeles").isoformat(), "2026-03-10")
        with at(2026, 3, 10, 0, 30):
            self.assertEqual(dates.today("Asia/Tokyo").isoformat(), "2026-03-10")
            self.assertEqual(dates.today("America/Los_Angeles").isoformat(), "2026-03-09")
            self.assertEqual(dates.now("America/Los_Angeles").strftime("%H:%M"), "17:30")

    def test_resolve(self):
        with at(2026, 1, 1, 12, 0):
            self.assertEqual(dates.resolve(None, None, "UTC"), "2026-01-01")
            self.assertEqual(dates.resolve(None, 1, "UTC"), "2025-12-31")
            self.assertEqual(dates.resolve("2025-10-03", None, "UTC"), "2025-10-03")
            for day, days_ago, parameter in (("2026-01-01", 0, "days_ago"), (None, -1, "days_ago"),
                                             (None, True, "days_ago"), (None, 10**9, "days_ago"),
                                             ("2026-02-30", None, "date"), ("yesterday", None, "date")):
                with self.subTest(day=day, days_ago=days_ago), self.assertRaises(Invalid) as raised:
                    dates.resolve(day, days_ago, "UTC")
                self.assertEqual(raised.exception.parameter, parameter)

    def test_ranges(self):
        for kind, day, today, start, end in (
                ("week", "2026-12-24", "2026-12-31", "2026-12-21", "2026-12-27"),
                ("week", "2027-01-03", "2026-12-31", "2026-12-28", "2027-01-03"),
                ("last7", "2026-12-31", "2026-12-31", "2026-12-25", "2026-12-31"),
                ("last7", "2026-12-25", "2026-12-31", "2026-12-25", "2026-12-31"),
                ("last7", "2026-12-24", "2026-12-31", "2026-12-18", "2026-12-24"),
                ("last7", "2026-12-18", "2026-12-31", "2026-12-18", "2026-12-24"),
                ("month", "2026-12-24", "2026-12-31", "2026-12-01", "2026-12-31"),
                ("month", "2028-02-10", "2028-03-01", "2028-02-01", "2028-02-29"),
                ("past-month", "2026-12-31", "2026-12-31", "2026-12-01", "2026-12-31"),
                ("past-month", "2026-11-30", "2026-12-31", "2026-11-01", "2026-11-30"),
                ("past-month", "2027-01-15", "2027-01-15", "2026-12-16", "2027-01-15"),
                ("past-month", "2026-12-16", "2027-01-15", "2026-12-16", "2027-01-15"),
                ("past-month", "2026-12-15", "2027-01-15", "2026-11-16", "2026-12-15"),
                ("past-month", "2027-02-10", "2027-03-30", "2027-01-31", "2027-02-28")):
            with self.subTest(kind=kind, day=day, today=today):
                first, length = dates.date_range(kind, day, today)
                self.assertEqual((first.isoformat(), (first + timedelta(days=length - 1)).isoformat()), (start, end))
        for kind, day, today, parameter in (("last7", "2027-01-01", "2026-12-31", "day"), ("past-month", "2027-01-01", "2026-12-31", "day"),
                                            ("last30", "2026-12-31", "2026-12-31", "kind"), ("week", "today", "2026-12-31", "day"),
                                            ("week", "2026-12-31", "2026-13-01", "today")):
            with self.subTest(kind=kind, day=day, today=today), self.assertRaises(Invalid) as raised:
                dates.date_range(kind, day, today)
            self.assertEqual(raised.exception.parameter, parameter)

    def test_past_months_from_the_last_days_of_a_month(self):
        """Ends of the range with today and of the four before it, around a common and a leap February."""
        for today, ends in (("2027-04-28", ("04-28", "03-28", "02-28", "01-28", "12-28")), ("2027-04-29", ("04-29", "03-29", "02-28", "01-29", "12-29")),
                            ("2027-04-30", ("04-30", "03-30", "02-28", "01-30", "12-30")), ("2027-03-31", ("03-31", "02-28", "01-31", "12-31", "11-30")),
                            ("2028-04-28", ("04-28", "03-28", "02-28", "01-28", "12-28")), ("2028-04-29", ("04-29", "03-29", "02-29", "01-29", "12-29")),
                            ("2028-04-30", ("04-30", "03-30", "02-29", "01-30", "12-30")), ("2028-03-31", ("03-31", "02-29", "01-31", "12-31", "11-30"))):
            with self.subTest(today=today):
                day, found = today, []
                for ago in range(5):
                    self.assertEqual(dates.ranges_ago("past-month", ago, today), day)
                    first, length = dates.date_range("past-month", day, today)
                    days = [(first + timedelta(days=after)).isoformat() for after in range(length)]
                    self.assertEqual(days[-1], day)   # no gap and no overlap with the range after it
                    self.assertTrue(28 <= length <= 31)
                    for one in (days[0], days[length // 2]):   # whichever of its days is asked for
                        self.assertEqual(dates.date_range("past-month", one, today), (first, length))
                    found.append(day[5:])
                    day = (first - timedelta(days=1)).isoformat()
                self.assertEqual(tuple(found), ends)


if __name__ == "__main__":
    unittest.main()
