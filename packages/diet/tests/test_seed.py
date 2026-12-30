"""``log_food`` on a scratch store: known arguments in, saved records out."""
import shutil
import stat
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from packages.diet import tools
from packages.diet.store import Records
from packages.testing import scratch

ZONE = "Pacific/Kiritimati"   # UTC+14, so its date is ahead of most desktops' for much of the day
EGGS = {"name": "two boiled eggs", "kcal": 154.5, "protein_g": 12.55, "fat_g": 10.6, "carbs_g": 1.1,
        "fiber_g": 0, "estimated": True}
BANANA = {"name": "一根香蕉", "kcal": 105, "protein_g": 1.3, "fat_g": 0.4, "carbs_g": 27.0, "fiber_g": 3.1,
          "estimated": True}


class LogFood(unittest.TestCase):
    def setUp(self):
        self.home = scratch()
        self.addCleanup(shutil.rmtree, self.home)

    def log(self, **arguments):
        return tools.call("log_food", arguments, home=self.home, zone=ZONE, turn="test:1")

    def test_saves_every_item_with_rounded_numbers(self):
        answer = self.log(items=[EGGS, BANANA], date="2026-03-10", time="08:10")
        self.assertEqual(answer["status"], "ok")
        eggs, banana = answer["data"]["saved"]
        stamps = {"created_at": eggs["created_at"], "updated_at": eggs["created_at"]}
        self.assertEqual(eggs, {"id": "f1", "kind": "food", "date": "2026-03-10", "time": "08:10",
                                "name": "two boiled eggs", "kcal": 155, "protein_g": 12.6, "fat_g": 10.6,
                                "carbs_g": 1.1, "fiber_g": 0, "estimated": True, **stamps})
        self.assertEqual((banana["id"], banana["name"], str(banana["carbs_g"])), ("f2", "一根香蕉", "27"))
        self.assertEqual(Records(self.home).read()["food"], [eggs, banana])
        self.assertEqual(self.log(items=[EGGS])["data"]["saved"][0]["id"], "f3")

    def test_day_and_time(self):
        before = datetime.now(ZoneInfo(ZONE))
        today = self.log(items=[EGGS])["data"]["saved"][0]
        after = datetime.now(ZoneInfo(ZONE))
        self.assertIn((today["date"], today["time"]),
                      [(now.date().isoformat(), now.strftime("%H:%M")) for now in (before, after)])
        yesterday = self.log(items=[EGGS], days_ago=1)["data"]["saved"][0]
        self.assertEqual(yesterday["date"], (after.date() - timedelta(days=1)).isoformat())
        self.assertIsNone(yesterday["time"])

    def test_rejected_input_saves_nothing(self):
        cases = [({"items": [EGGS, {**EGGS, "kcal": -1}]}, "items[1].kcal"),
                 ({"items": [{**EGGS, "kcal": "155"}]}, "items[0].kcal"),
                 ({"items": [{**EGGS, "fat_g": float("nan")}]}, "items[0].fat_g"),
                 ({"items": [{**EGGS, "name": " "}]}, "items[0].name"),
                 ({"items": [{**EGGS, "date": "2026-03-10"}]}, "items[0].date"),
                 ({"items": [{"name": "eggs"}]}, "items[0].kcal"),
                 ({"items": []}, "items"),
                 ({}, "items"),
                 ({"items": [EGGS], "meal": "lunch"}, "meal"),
                 ({"items": [EGGS], "date": "2026-02-30"}, "date"),
                 ({"items": [EGGS], "date": "2026-03-10", "days_ago": 1}, "days_ago"),
                 ({"items": [EGGS], "days_ago": -1}, "days_ago"),
                 ({"items": [EGGS], "time": "8:10"}, "time")]
        for arguments, parameter in cases:
            with self.subTest(parameter=parameter, arguments=arguments):
                answer = self.log(**arguments)
                self.assertEqual((answer["status"], answer.get("error"), answer.get("parameter")),
                                 ("rejected", "invalid_parameter", parameter))
        self.assertFalse((self.home / "diet").exists())

    def test_records_are_private(self):
        self.log(items=[EGGS])
        folder = self.home / "diet"
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        for name in ("records.json", "records.lock"):
            self.assertEqual(stat.S_IMODE((folder / name).stat().st_mode), 0o600, name)


if __name__ == "__main__":
    unittest.main()
