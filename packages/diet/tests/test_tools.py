"""The assistant's tools on a scratch store: known arguments in, answers and saved records out."""
import shutil
import stat
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from packages.diet import tools, views
from packages.diet.store import KINDS, TARGETS, Records
from packages.testing import scratch

ZONE = "Pacific/Kiritimati"   # UTC+14, so its date is ahead of most desktops' for much of the day
DAY = "2026-03-10"
EGGS = {"name": "two boiled eggs", "kcal": 154.5, "protein_g": 12.55, "fat_g": 10.6, "carbs_g": 1.1,
        "fiber_g": 0, "estimated": True}
BANANA = {"name": "一根香蕉", "kcal": 105, "protein_g": 1.3, "fat_g": 0.4, "carbs_g": 27.0, "fiber_g": 3.1,
          "estimated": True}
RUN = {"name": "5 km run", "kcal": 410, "estimated": True, "type": "running", "distance": 5, "distance_unit": "km"}


def for_chat(day):
    """The dashboard's day without what only older apps read."""
    totals = {key: value for key, value in day["totals"].items() if key != "kcal_net"}
    totals["estimated"] = {key: value for key, value in totals["estimated"].items() if key != "net"}
    return {**{key: value for key, value in day.items() if key != "split"}, "totals": totals,
            "target_starts": dict.fromkeys(TARGETS)}


class Tools(unittest.TestCase):
    def setUp(self):
        self.home = scratch()
        self.addCleanup(shutil.rmtree, self.home)

    def answer(self, tool, turn="chat:1", **arguments):
        return tools.call(tool, arguments, home=self.home, zone=ZONE, turn=turn)

    def data(self, tool, turn="chat:1", **arguments):
        answer = self.answer(tool, turn, **arguments)
        self.assertEqual(answer["status"], "ok", answer)
        return answer["data"]

    def document(self):
        return Records(self.home).read()

    def rejected(self, tool, cases):
        before = self.document()
        for arguments, parameter in cases:
            with self.subTest(tool=tool, parameter=parameter, arguments=arguments):
                answer = self.answer(tool, **arguments)
                self.assertEqual((answer["status"], answer.get("error"), answer.get("parameter")),
                                 ("rejected", "invalid_parameter", parameter))
        self.assertEqual(self.document(), before)


class Registry(unittest.TestCase):
    def test_every_tool_is_named_labelled_and_runs(self):
        self.assertEqual(tools.names(), ["log_food", "log_exercise", "log_weight", "log_scan", "update_record",
                                         "delete_record", "get_day", "get_period", "get_scans", "get_latest_weight",
                                         "set_targets", "delete_targets", "set_resting_burn", "delete_resting_burn",
                                         "recap_day", "save_day_summary"])
        self.assertEqual(set(tools._RUN), set(tools.names()))
        self.assertEqual([d["name"] for d in tools.DEFINITIONS if d["read_only"]],
                         ["get_day", "get_period", "get_scans", "get_latest_weight"])
        self.assertEqual([tools.label(name) for name in ("recap_day", "set_resting_burn", "delete_resting_burn", "nope")],
                         ["Day recap", "Set base burn", "Delete base burn", "Unknown tool"])


class Logging(Tools):
    def test_food_is_saved_with_rounded_numbers(self):
        eggs, banana = self.data("log_food", items=[EGGS, BANANA], date=DAY, time="08:10")["saved"]
        stamps = {"created_at": eggs["created_at"], "updated_at": eggs["created_at"]}
        self.assertEqual(eggs, {"id": "f1", "kind": "food", "date": DAY, "time": "08:10",
                                "name": "two boiled eggs", "kcal": 155, "protein_g": 12.6, "fat_g": 10.6,
                                "carbs_g": 1.1, "fiber_g": 0, "estimated": True, **stamps})
        self.assertEqual((banana["id"], banana["name"], str(banana["carbs_g"])), ("f2", "一根香蕉", "27"))
        self.assertEqual(self.document()["food"], [eggs, banana])

    def test_day_and_time(self):
        before = datetime.now(ZoneInfo(ZONE))
        today = self.data("log_exercise", **RUN)["saved"][0]
        after = datetime.now(ZoneInfo(ZONE))
        self.assertIn((today["date"], today["time"]),
                      [(now.date().isoformat(), now.strftime("%H:%M")) for now in (before, after)])
        yesterday = self.data("log_exercise", **RUN, days_ago=1)["saved"][0]
        self.assertEqual((yesterday["date"], yesterday["time"]),
                         ((after.date() - timedelta(days=1)).isoformat(), None))

    def test_exercise_weight_and_scan(self):
        run = self.data("log_exercise", **RUN, date=DAY)["saved"][0]
        weight = self.data("log_weight", value=82.4, unit="kg", date=DAY, time="07:30")["saved"][0]
        scan = self.data("log_scan", date=DAY, method="DEXA", unit="kg", total_mass=84.0, body_fat_pct=24.8)["saved"][0]
        self.assertEqual([run[field] for field in ("type", "minutes", "distance", "distance_unit")], ["running", None, 5, "km"])
        self.assertEqual((run["kcal"], run["time"], weight["value"], weight["time"]), (410, None, 82.4, "07:30"))
        self.assertEqual((scan["date"], scan["total_mass"], scan["lean_mass"]), (DAY, 84, None))
        document = self.document()
        self.assertEqual([document[kind] for kind in KINDS], [[], [run], [weight], [scan]])

    def test_rejected_input_saves_nothing(self):
        self.rejected("log_food", [
            ({"items": [EGGS, {**EGGS, "kcal": -1}]}, "items[1].kcal"),
            ({"items": [{**EGGS, "kcal": "155"}]}, "items[0].kcal"),
            ({"items": [{**EGGS, "fat_g": float("nan")}]}, "items[0].fat_g"),
            ({"items": [{**EGGS, "name": " "}]}, "items[0].name"),
            ({"items": [{**EGGS, "date": DAY}]}, "items[0].date"),
            ({"items": [{"name": "eggs"}]}, "items[0].kcal"),
            ({"items": []}, "items"), ({}, "items"),
            ({"items": [EGGS], "meal": "lunch"}, "meal"),
            ({"items": [EGGS], "date": "2026-02-30"}, "date"),
            ({"items": [EGGS], "date": DAY, "days_ago": 1}, "days_ago"),
            ({"items": [EGGS], "days_ago": -1}, "days_ago"),
            ({"items": [EGGS], "time": "8:10"}, "time")])
        self.rejected("log_exercise", [({"name": "run", "kcal": 400}, "estimated"),
                                       ({"name": "run", "kcal": 400, "estimated": True}, "type"),
                                       ({**RUN, "type": "jogging"}, "type"), ({**RUN, "type": None}, "type"),
                                       ({**RUN, "distance_unit": "m"}, "distance_unit")])
        self.rejected("log_weight", [({"value": 82.4}, "unit"), ({"value": 82.4, "unit": "stone"}, "unit")])
        self.rejected("log_scan", [({"date": DAY, "total_mass": 84}, "unit"), ({"date": DAY}, "total_mass"),
                                   ({"body_fat_pct": 20, "time": "08:00"}, "time")])
        self.assertFalse((self.home / "diet").exists())

    def test_records_are_private(self):
        self.data("log_food", items=[EGGS])
        folder = self.home / "diet"
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        for name in ("records.json", "records.lock"):
            self.assertEqual(stat.S_IMODE((folder / name).stat().st_mode), 0o600, name)


class Changing(Tools):
    def setUp(self):
        super().setUp()
        self.data("log_food", items=[EGGS], date=DAY)
        self.data("log_scan", date=DAY, unit="kg", total_mass=82.8, visceral_fat=0.8)

    def test_update(self):
        updated = self.data("update_record", id="f1", changes={"name": "three boiled eggs", "kcal": 233})["updated"]
        self.assertEqual((updated["id"], updated["name"], updated["kcal"], updated["protein_g"]),
                         ("f1", "three boiled eggs", 233, 12.6))
        self.assertEqual(self.document()["food"], [updated])
        moved = self.data("update_record", id="f1", changes={"days_ago": 0})["updated"]
        self.assertGreater(moved["date"], DAY)
        self.assertIsNone(self.data("update_record", id="s1", changes={"visceral_fat": None})["updated"]["visceral_fat"])

    def test_delete(self):
        self.assertEqual(self.data("delete_record", id="f1")["deleted"]["name"], "two boiled eggs")
        self.assertEqual(self.document()["food"], [])

    def test_refusals(self):
        self.rejected("update_record", [
            ({"id": "f1", "changes": {"kcal": -1}}, "changes.kcal"), ({"id": "f1", "changes": {"value": 80}}, "changes.value"),
            ({"id": "f1", "changes": {"date": DAY, "days_ago": 1}}, "changes.days_ago"),
            ({"id": "f1", "changes": {"meal": "lunch"}}, "changes.meal"), ({"id": "f1", "changes": {}}, "changes"),
            ({"id": "f1"}, "changes")])
        for tool, arguments in (("update_record", {"id": "f9", "changes": {"kcal": 1}}), ("delete_record", {"id": "w1"})):
            answer = self.answer(tool, **arguments)
            self.assertEqual((answer["status"], answer["error"]), ("error", "not_found"))


class Reading(Tools):
    def test_answers_are_the_dashboards_views(self):
        self.data("log_food", items=[EGGS, BANANA], date=DAY)
        weight = self.data("log_weight", value=82.4, unit="kg", date=DAY)["saved"][0]
        self.data("log_scan", date=DAY, body_fat_pct=24.8)
        document = self.document()
        self.assertEqual(self.data("get_day", date=DAY), for_chat(views.day(document, DAY)))
        week, shown = self.data("get_period", days=7, end_date=DAY), views.period(document, DAY, 7)
        self.assertEqual({**week, "per_day": None, "estimated": None}, {**shown, "per_day": None, "estimated": None})
        self.assertEqual(week["per_day"][-1]["kcal_eaten"], 260)
        self.assertEqual(self.data("get_scans"), views.scans(document))
        self.assertEqual(self.data("get_scans", from_date="2026-03-11")["scans"], [])
        self.assertEqual(self.data("get_latest_weight"), {"weight": weight})
        today, earlier = self.data("get_period", days=1)["end"], self.data("get_period", days=1, end_days_ago=2)["end"]
        self.assertEqual((datetime.fromisoformat(today) - datetime.fromisoformat(earlier)).days, 2)
        self.assertEqual(self.document(), document)

    def test_no_weight(self):
        self.assertEqual(self.data("get_latest_weight"), {"weight": None})

    def test_rejected_input(self):
        self.rejected("get_period", [({"days": 31}, "days"), ({}, "days"), ({"days": 7, "end_date": "today"}, "end_date"),
                                     ({"days": 7, "end_date": DAY, "end_days_ago": 1}, "end_days_ago")])
        self.rejected("get_scans", [({"from_date": "March"}, "from_date")])


class Targets(Tools):
    def test_set_and_delete_return_every_entry(self):
        before = datetime.now(ZoneInfo(ZONE)).date().isoformat()
        first = self.data("set_targets", kcal=1800, protein_g=120)["targets"]
        today = first["kcal"][0]["date"]
        self.assertIn(today, (before, datetime.now(ZoneInfo(ZONE)).date().isoformat()))
        self.assertEqual(first, {"kcal": [{"date": today, "value": 1800}], "protein_g": [{"date": today, "value": 120}],
                                 "fat_g": [], "carbs_g": [], "fiber_g": []})
        backdated = self.data("set_targets", kcal=1700, fat_g=None, date=DAY)["targets"]
        self.assertEqual(backdated, {**first, "kcal": [{"date": DAY, "value": 1700}, {"date": today, "value": 1800}],
                                     "fat_g": [{"date": DAY, "value": None}]})
        self.assertEqual(self.data("delete_targets", names=["kcal", "fat_g"], date=DAY)["targets"], first)
        self.assertEqual(self.data("set_targets", fiber_g=30, days_ago=2)["targets"]["fiber_g"][0]["value"], 30)
        self.assertEqual(self.data("delete_targets", names=["fiber_g"], days_ago=2)["targets"], first)

    def test_rejected_input(self):
        self.rejected("set_targets", [({}, "targets"), ({"kcal": 0}, "kcal"), ({"fat_g": "60"}, "fat_g"),
                                      ({"kcal": 1800, "date": "2026-02-30"}, "date"), ({"weight": 80}, "weight"),
                                      ({"date": DAY}, "targets")])
        self.data("set_targets", kcal=1800, date=DAY)
        self.rejected("delete_targets", [({"names": ["kcal"], "date": "2026-03-11"}, "date"), ({"names": [], "date": DAY}, "names"),
                                         ({"names": ["weight"], "date": DAY}, "names"), ({"date": DAY}, "names")])

    def test_a_day_and_its_recap_carry_the_rows(self):
        Records(self.home).set_targets(DAY, {"kcal": 2000})
        self.data("log_food", items=[EGGS], date=DAY)
        day = self.data("get_day", date=DAY)
        self.assertEqual((day["calories"]["total"], "split" in day), (2000, False))
        rows = day["targets"]
        self.assertEqual([(row["name"], row["eaten"], row["left"]) for row in rows], [("kcal", 155, 1845)])
        recap = self.data("recap_day", date=DAY)
        self.assertEqual((recap["targets"], recap["target_starts"]), (rows, {**dict.fromkeys(TARGETS), "kcal": DAY}))


class Resting(Tools):
    def test_set_and_delete_return_every_entry(self):
        before = datetime.now(ZoneInfo(ZONE)).date().isoformat()
        now = self.data("set_resting_burn", kcal=1700)["resting"]
        self.assertIn(now, [[{"date": day, "kcal": 1700}] for day in (before, datetime.now(ZoneInfo(ZONE)).date().isoformat())])
        backdated = self.data("set_resting_burn", kcal=1740, date=DAY)["resting"]
        self.assertEqual(backdated, [{"date": DAY, "kcal": 1740}, *now])
        self.assertEqual(self.data("delete_resting_burn", date=DAY)["resting"], now)
        yesterday = (datetime.fromisoformat(now[0]["date"]) - timedelta(days=1)).date().isoformat()
        self.assertEqual(self.data("set_resting_burn", kcal=1720, days_ago=1)["resting"], [{"date": yesterday, "kcal": 1720}, *now])
        self.assertEqual(self.data("delete_resting_burn", days_ago=1)["resting"], now)
        self.assertEqual(self.data("set_resting_burn", kcal=None, date=now[0]["date"])["resting"], [{**now[0], "kcal": None}])

    def test_rejected_input(self):
        self.rejected("set_resting_burn", [({}, "kcal"), ({"kcal": 0}, "kcal"), ({"kcal": "1700"}, "kcal"),
                                           ({"kcal": 1700, "date": "2026-02-30"}, "date")])
        self.data("set_resting_burn", kcal=1740, date=DAY)
        self.rejected("delete_resting_burn", [({"date": "2026-03-11"}, "date")])
        self.assertEqual(self.answer("delete_resting_burn", date="2026-03-11")["message"],
                         f"No base burn entry starts on 2026-03-11. Start dates: {DAY}.")

    def test_no_answer_has_the_old_net(self):
        self.data("log_food", items=[EGGS], date=DAY)
        self.data("log_exercise", **RUN, date=DAY)
        self.data("set_resting_burn", kcal=1740, date=DAY)
        recap = self.data("recap_day", "chat:1", date=DAY)
        saved = self.data("save_day_summary", "chat:2", text="Eggs and a run.", date=DAY)
        day, week = self.data("get_day", date=DAY), self.data("get_period", days=7, end_date=DAY)
        self.assertEqual(day["energy"], {"resting": 1740, "resting_since": DAY, "exercise": 410, "burned": 2150, "net": -1995})
        self.assertEqual((recap["energy"], week["per_day"][-1]["energy"]), (day["energy"], day["energy"]))
        self.assertEqual(self.document()["day_summary"][0]["totals"]["kcal_net"], -255)   # its format is kept
        for answer in (recap, saved, day, week):
            self.assertNotIn("kcal_net", str(answer))
            self.assertNotIn("'net': True", str(answer))


class Closing(Tools):
    def setUp(self):
        super().setUp()
        self.data("log_food", items=[EGGS], date=DAY)

    def refused(self, reason, turn):
        answer = self.answer("save_day_summary", turn, text="Two boiled eggs.", date=DAY)
        self.assertEqual((answer["status"], answer["error"], answer["reason"]), ("error", "close_refused", reason))
        self.assertEqual(self.document()["day_summary"], [])

    def test_close(self):
        self.refused("no_recap", "chat:1")
        recap = self.data("recap_day", "chat:1", date=DAY)
        self.assertEqual(recap, {**for_chat(views.day(self.document(), DAY)), "close": "open"})
        self.refused("same_turn", "chat:1")
        self.refused("other_chat", "other:2")
        self.data("log_exercise", "chat:2", **RUN, date=DAY)
        self.refused("records_changed", "chat:3")
        totals = self.data("recap_day", "chat:3", date=DAY)["totals"]
        summary = self.data("save_day_summary", "chat:4", text="Two boiled eggs and a run.", date=DAY)["summary"]
        self.assertEqual((summary["text"], summary["totals"]), ("Two boiled eggs and a run.", totals))
        self.assertEqual([s["text"] for s in self.document()["day_summary"]], [summary["text"]])

    def test_writes_say_when_a_shown_recap_is_out_of_date(self):
        self.data("log_exercise", **RUN, date="2026-03-09")
        self.assertNotIn("close_open", self.data("log_food", items=[EGGS], date=DAY))
        self.data("recap_day", date=DAY)
        for tool, arguments in (("log_food", {"items": [EGGS], "date": DAY}), ("log_weight", {"value": 82, "unit": "kg", "date": DAY}),
                                ("update_record", {"id": "f1", "changes": {"kcal": 200}}),
                                ("update_record", {"id": "f1", "changes": {"date": "2026-03-01"}}),
                                ("delete_record", {"id": "f2"})):
            with self.subTest(tool=tool, arguments=arguments):
                self.assertIs(self.data(tool, **arguments).get("close_open"), True)
        for tool, arguments in (("log_exercise", {**RUN, "date": "2026-03-09"}), ("delete_record", {"id": "e1"}),
                                ("log_scan", {"date": DAY, "body_fat_pct": 20})):
            with self.subTest(tool=tool, arguments=arguments):
                self.assertNotIn("close_open", self.data(tool, **arguments))


if __name__ == "__main__":
    unittest.main()
