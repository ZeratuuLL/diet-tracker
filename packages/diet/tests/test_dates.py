"""Which day "today" and "days ago" are, with a fixed clock."""
import unittest
from datetime import datetime, timedelta, timezone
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
                ("last7", "2026-12-18", "2026-12-31", "2026-12-18", "2026-12-24")):
            with self.subTest(kind=kind, day=day, today=today):
                first, length = dates.date_range(kind, day, today)
                self.assertEqual((first.isoformat(), (first + timedelta(days=length - 1)).isoformat()), (start, end))
        for kind, day, today, parameter in (("last7", "2027-01-01", "2026-12-31", "day"), ("last30", "2026-12-31", "2026-12-31", "kind"),
                                            ("week", "today", "2026-12-31", "day"), ("week", "2026-12-31", "2026-13-01", "today")):
            with self.subTest(kind=kind, day=day, today=today), self.assertRaises(Invalid) as raised:
                dates.date_range(kind, day, today)
            self.assertEqual(raised.exception.parameter, parameter)


if __name__ == "__main__":
    unittest.main()
