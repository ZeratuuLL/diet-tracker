"""Which day "today" and "days ago" are, with a fixed clock."""
import unittest
from datetime import datetime, timezone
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


if __name__ == "__main__":
    unittest.main()
