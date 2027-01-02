"""The assistant's tools on a scratch store: known arguments in, answers and saved records out."""
import shutil
import stat
import unittest
from datetime import datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from packages.diet import dates, tools, views
from packages.diet.schema import KINDS, RECORDS, TAKEN, TARGETS, TYPES
from packages.diet.store import Records
from packages.testing import scratch

ZONE = "Pacific/Kiritimati"   # UTC+14, so its date is ahead of most desktops' for much of the day
DAY = "2026-03-10"
EGGS = {"name": "two boiled eggs", "type": "breakfast", "kcal": 154.5, "protein_g": 12.55, "fat_g": 10.6, "carbs_g": 1.1,
        "fiber_g": 0, "estimated": True}
BANANA = {"name": "一根香蕉", "type": "snack", "kcal": 105, "protein_g": 1.3, "fat_g": 0.4, "carbs_g": 27.0, "fiber_g": 3.1,
          "estimated": True}
RUN = {"kcal": 410, "estimated": True, "type": "running", "distance": 5, "distance_unit": "km"}


def for_chat(day):
    """The dashboard's day without what only the apps read, which here is no level."""
    totals = {key: value for key, value in day["totals"].items() if key != "kcal_net"}
    totals["estimated"] = {key: value for key, value in totals["estimated"].items() if key != "net"}
    return {**{key: value for key, value in day.items() if key not in ("split", "profile_name")}, "totals": totals,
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
                                         "delete_record", "set_nothing_eaten", "get_day", "get_range", "get_period", "get_records", "get_scans", "get_latest_weight", "set_weight_unit",
                                         "set_targets", "delete_targets", "set_resting_burn", "delete_resting_burn",
                                         "recap_day", "save_day_summary"])
        self.assertEqual(set(tools._RUN), set(tools.names()))
        self.assertEqual([d["name"] for d in tools.DEFINITIONS if d["read_only"]],
                         ["get_day", "get_range", "get_period", "get_records", "get_scans", "get_latest_weight"])
        self.assertEqual([tools.label(name) for name in ("recap_day", "set_resting_burn", "delete_resting_burn", "nope")],
                         ["Day recap", "Set base burn", "Delete base burn", "Unknown tool"])


    def test_inputs_follow_the_schema(self):
        inputs = {d["name"]: d["input_schema"]["properties"] for d in tools.DEFINITIONS}
        food, exercise = inputs["log_food"]["items"]["items"], inputs["log_exercise"]
        self.assertEqual(food["required"], list(food["properties"]))
        self.assertEqual({*food["properties"], "date", "time"}, set(RECORDS["food"]))
        taken = {TAKEN[field][0] if field in TAKEN else field for field in RECORDS["exercise"]}
        self.assertEqual({*exercise} - {"days_ago", "distance_unit", "elevation_gain_unit", "pack_weight_unit"}, taken)
        for form, kind in ((food["properties"]["type"], "food"), (exercise["type"], "exercise")):
            self.assertEqual(form["enum"], [entry["id"] for entry in TYPES[kind]])
            for entry in TYPES[kind]:
                self.assertIn(f"{entry['id']} (written {entry['name']}): {entry['covers']}", form["description"])


class RecordsOfAType(Tools):
    def test_sums_and_records(self):
        for day, item in (("2026-03-02", EGGS), ("2026-03-01", BANANA), ("2026-02-28", EGGS), ("2026-03-03", EGGS)):
            self.data("log_food", items=[item], date=day)
        run = {"type": "running", "estimated": False}
        for day, fields in (("2026-03-02", {"kcal": 300, "distance": 5, "distance_unit": "km", "minutes": 30}),
                            ("2026-03-01", {"kcal": 200, "distance": 3.1, "distance_unit": "mi"}),
                            ("2026-03-03", {"kcal": 100}), ("2026-03-03", {"kcal": 50, "type": "other", "note": "yoga", "minutes": 20})):
            self.data("log_exercise", **{**run, **fields}, date=day)
        span = {"from_date": "2026-03-01", "to_date": "2026-03-31"}
        eggs = self.data("get_records", kind="food", type="breakfast", **span)
        self.assertEqual({key: eggs[key] for key in eggs if key != "records"}, {
            "kind": "food", "type": "breakfast", **span, "count": 2, "kcal": 310, "protein_g": 25.2, "fat_g": 21.2, "carbs_g": 2.2,
            "fiber_g": 0, "estimated": True, "nothing_eaten": []})
        self.assertEqual([record["id"] for record in eggs["records"]], ["f1", "f4"])
        runs = self.data("get_records", kind="exercise", type="running", **span)
        none = {"steps": {"sum": None, "records": 0}, "elevation_gain_m": {"sum": None, "records": 0}}
        sums = {"count": 3, "kcal": 600, "minutes": {"sum": 30, "records": 1}, "distance_km": {"sum": 9.989, "records": 2}, **none,
                "estimated": False}
        self.assertEqual({key: runs[key] for key in sums}, sums)
        self.assertEqual([record["id"] for record in runs["records"]], ["e2", "e1", "e3"])
        every = self.data("get_records", kind="exercise", **span)
        self.assertEqual((every["count"], every["kcal"], every["minutes"]), (4, 650, {"sum": 50, "records": 2}))
        self.assertEqual(every["by_type"], [
            {"type": "running", **sums},
            {"type": "other", "count": 1, "kcal": 50, "minutes": {"sum": 20, "records": 1}, "distance_km": {"sum": None, "records": 0},
             **none, "estimated": False}])
        self.assertEqual(self.data("get_records", kind="food", from_date="2026-03-03")["count"], 1)   # up to today

    def test_at_most_100_records(self):
        self.data("log_food", items=[EGGS] * 20, date=DAY)
        for _ in range(4):
            self.data("log_food", items=[EGGS] * 20, date=DAY)
        self.assertEqual(len(self.data("get_records", kind="food", from_date=DAY, to_date=DAY)["records"]), 100)
        self.data("log_food", items=[BANANA], date=DAY)
        answer = self.data("get_records", kind="food", from_date=DAY, to_date=DAY)
        self.assertEqual((answer["count"], answer["records"]), (101, None))

    def test_refused(self):
        self.rejected("get_records", [({"kind": "food", "from_date": DAY, **more}, parameter) for more, parameter in (
            ({"kind": "weight"}, "kind"), ({"type": "running"}, "type"), ({"type": "brunch"}, "type"), ({"from_date": "March"}, "from_date"),
            ({"to_date": "2026-02-01"}, "from_date"), ({"from_date": "2025-01-01", "to_date": "2026-01-02"}, "from_date"))])
        self.assertEqual(self.data("get_records", kind="food", from_date="2024-01-01", to_date="2024-12-31")["count"], 0)


class Logging(Tools):
    def test_food_is_saved_with_rounded_numbers(self):
        eggs, banana = self.data("log_food", items=[EGGS, BANANA], date=DAY, time="08:10")["saved"]
        stamps = {"created_at": eggs["created_at"], "updated_at": eggs["created_at"]}
        self.assertEqual(eggs, {"id": "f1", "kind": "food", "date": DAY, "time": "08:10",
                                "name": "two boiled eggs", "type": "breakfast", "kcal": 155, "protein_g": 12.6,
                                "fat_g": 10.6, "carbs_g": 1.1, "fiber_g": 0, "estimated": True, **stamps})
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
        self.assertEqual([run[field] for field in ("type", "minutes", "distance_km", "note")], ["running", None, 5, None])
        self.assertEqual((run["kcal"], run["time"], weight["value"], weight["time"]), (410, None, 82.4, "07:30"))
        self.assertEqual((scan["date"], scan["total_mass"], scan["lean_mass"]), (DAY, 84, None))
        document = self.document()
        self.assertEqual([[views.in_shown_unit(document, record) for record in document[kind]] for kind in KINDS],
                         [[], [run], [weight], [scan]])

    def test_weights_in_the_unit_set_in_the_app(self):
        self.assertEqual(self.data("set_weight_unit", unit="lb"), {"weight_unit": "lb"})
        for value, unit, shown in ((180.2, "not_stated", 180.2), (82, "kg", 180.8)):
            saved = self.data("log_weight", value=value, unit=unit, date=DAY)["saved"][0]
            self.assertEqual((saved["value"], saved["unit"], "kg" in saved), (shown, "lb", False))
        self.assertEqual(self.data("update_record", id="w1", changes={"value": 82.5, "unit": "kg"})["updated"]["value"], 181.9)
        scan = self.data("log_scan", date=DAY, unit="lb", total_mass=180.4, fat_mass=39.6, lean_mass=133.5, body_fat_pct=22)["saved"][0]
        self.assertEqual([scan[name] for name in ("unit", "total_mass", "fat_mass", "lean_mass", "body_fat_pct", "visceral_fat")],
                         ["lb", 180.4, 39.6, 133.5, 22, None])
        stored = self.document()["scan"][0]
        updated = self.data("update_record", id="s1", changes={"fat_mass": 18.2, "unit": "kg"})["updated"]
        self.assertEqual((updated["fat_mass"], updated["total_mass"], updated["lean_mass"]), (40.1, 180.4, 133.5))
        now = self.document()["scan"][0]
        self.assertEqual(now, {**stored, "fat_mass_kg": 18.2, "updated_at": now["updated_at"]})
        self.assertEqual(self.data("delete_record", id="w1")["deleted"]["value"], 181.9)
        latest = self.data("get_latest_weight")
        self.assertEqual((latest["weight"]["value"], latest["weight"]["unit"], latest["weight_unit"]), (180.8, "lb", "lb"))
        self.data("set_weight_unit", unit="kg")
        self.assertEqual(self.data("get_latest_weight")["weight"]["value"], 82)
        other, add, change = Records(self.home), Records.add_many, Records.change
        def between(write):   # the setting changes after the tool was called, and again right after its write
            def act(records, *arguments):
                other.set_weight_unit("lb")
                saved = write(records, *arguments)
                other.set_weight_unit("kg")
                return saved
            return act
        with mock.patch.object(Records, "add_many", between(add)), mock.patch.object(Records, "change", between(change)):
            weight = self.data("log_weight", value=180.2, unit="not_stated", date=DAY)["saved"][0]
            scan = self.data("log_scan", total_mass=180.4, unit="not_stated", date=DAY)["saved"][0]
            changed = self.data("update_record", id=weight["id"], changes={"value": 180, "unit": "not_stated"})["updated"]
        self.assertEqual([(weight["value"], weight["unit"]), (scan["total_mass"], scan["unit"]), (changed["value"], changed["unit"])],
                         [(180.2, "lb"), (180.4, "lb"), (180, "lb")])
        self.assertEqual((self.document()["weight"][-1]["kg"], self.document()["scan"][-1]["total_mass_kg"]), (81.647, 81.828))
        self.rejected("set_weight_unit", [({"unit": "stone"}, "unit"), ({"unit": "not_stated"}, "unit"), ({}, "unit")])
        self.rejected("update_record", [({"id": "w2", "changes": {"value": 80}}, "changes.unit"),
                                        ({"id": "s1", "changes": {"unit": "lb"}}, "changes.unit")])

    def test_an_exercise_in_the_persons_units(self):
        given = {"type": "walking", "kcal": 700, "estimated": True, "date": DAY}
        walk = self.data("log_exercise", **given, distance=6, distance_unit="mi", elevation_gain=1500, elevation_gain_unit="ft",
                         pack_weight=20, pack_weight_unit="lb", incline=2.04, minutes=150.4, steps=14000, intensity="hard",
                         avg_heart_rate=141, note="hike")["saved"][0]
        self.assertEqual({field: walk[field] for field in RECORDS["exercise"]}, {
            "date": DAY, "time": None, "type": "walking", "minutes": 150, "distance_km": 9.656, "steps": 14000, "incline_pct": 2,
            "elevation_gain_m": 457, "pack_weight_kg": 9.1, "intensity": "hard", "avg_heart_rate": 141, "note": "hike",
            "kcal": 700, "estimated": True})
        self.assertEqual(self.data("log_exercise", **given, distance=400, distance_unit="m")["saved"][0]["distance_km"], 0.4)
        changed = self.data("update_record", id="e1", changes={"distance": 5, "distance_unit": "km", "pack_weight": None,
                                                               "steps": None, "type": "running"})["updated"]
        self.assertEqual(changed, {**walk, "distance_km": 5, "pack_weight_kg": None, "steps": None, "type": "running",
                                   "updated_at": changed["updated_at"]})
        self.rejected("log_exercise", [({**given, **more}, parameter) for more, parameter in (
            ({"distance": 5}, "distance_unit"), ({"distance_unit": "km"}, "distance_unit"),
            ({"distance": 5, "distance_unit": "ft"}, "distance_unit"), ({"distance": 0, "distance_unit": "km"}, "distance"),
            ({"distance": 1e300, "distance_unit": "mi"}, "distance"), ({"distance": "5", "distance_unit": "mi"}, "distance"),
            ({"pack_weight": 5, "pack_weight_unit": "g"}, "pack_weight_unit"), ({"incline": 101}, "incline"),
            ({"avg_heart_rate": 29}, "avg_heart_rate"), ({"intensity": "brutal"}, "intensity"), ({"minutes": 0}, "minutes"),
            ({"type": "other"}, "note"))])

        least = self.data("log_exercise", **given, distance=1, distance_unit="m", pack_weight=0.1, pack_weight_unit="kg")["saved"][0]
        self.assertEqual((least["distance_km"], least["pack_weight_kg"]), (0.001, 0.1))

    def test_rejections_say_what_to_do(self):
        self.data("log_food", items=[EGGS], date=DAY)
        for tool, arguments, message in (
                ("log_food", {"items": [{**EGGS, "type": "supper club"}]},
                 "type must be one of breakfast, lunch, dinner, snack, sweets, drink, alcohol. Choose by what it was and when it "
                 "was eaten; food between meals is snack."),
                ("log_exercise", {**RUN, "type": "yoga"},
                 "type must be one of walking, running, cycling, swimming, strength, other. Use other, with the person's words in "
                 "note, for anything else."),
                ("log_exercise", {"kcal": 1, "estimated": True, "type": "other"},
                 "other needs note: what it was, in the person's own words."),
                ("log_exercise", {**RUN, "distance_unit": "ft"}, "distance_unit must be km, mi, m or yd, and goes with distance."),
                ("log_exercise", {**RUN, "distance": -5}, "distance must be a number from 0.001 to 100000 km with at most three "
                                                          "decimals or null."),
                ("update_record", {"id": "f1", "changes": {"type": None}}, "A record's type cannot be removed; give another one."),
                ("update_record", {"id": "f1", "changes": {"type": "running"}},
                 "type must be one of breakfast, lunch, dinner, snack, sweets, drink, alcohol. Choose by what it was and when it "
                 "was eaten; food between meals is snack.")):
            with self.subTest(message=message):
                before = Records(self.home).path.read_bytes()
                self.assertEqual(self.answer(tool, **arguments)["message"], message)
                self.assertEqual(Records(self.home).path.read_bytes(), before)

    def test_a_file_that_is_not_valid_is_reported_and_kept(self):
        self.data("log_food", items=[EGGS], date=DAY)
        path = Records(self.home).path
        broken = path.read_text().replace('"breakfast"', '"brunch"')
        path.write_text(broken)
        for tool, arguments in (("get_day", {}), ("log_food", {"items": [EGGS]}), ("recap_day", {"date": DAY})):
            answer = self.answer(tool, **arguments)
            self.assertEqual((answer["status"], answer["error"]), ("error", "records_invalid"))
            self.assertIn("food f1: type must be one of", answer["message"])
        self.assertEqual(path.read_text(), broken)

    def test_rejected_input_saves_nothing(self):
        self.rejected("log_food", [
            ({"items": [EGGS, {**EGGS, "kcal": -1}]}, "items[1].kcal"),
            ({"items": [{**EGGS, "kcal": "155"}]}, "items[0].kcal"),
            ({"items": [{**EGGS, "fat_g": float("nan")}]}, "items[0].fat_g"),
            ({"items": [{**EGGS, "name": " "}]}, "items[0].name"),
            ({"items": [{**EGGS, "date": DAY}]}, "items[0].date"),
            ({"items": [{"name": "eggs"}]}, "items[0].type"), ({"items": [{**EGGS, "kcal": -0.1}]}, "items[0].kcal"),
                                   ({"items": [{**EGGS, "fat_g": -0.04}]}, "items[0].fat_g"),
            ({"items": []}, "items"), ({}, "items"),
            ({"items": [EGGS], "meal": "lunch"}, "meal"),
            ({"items": [EGGS], "date": "2026-02-30"}, "date"),
            ({"items": [EGGS], "date": DAY, "days_ago": 1}, "days_ago"),
            ({"items": [EGGS], "days_ago": -1}, "days_ago"),
            ({"items": [EGGS], "time": "8:10"}, "time")])
        self.rejected("log_exercise", [({"kcal": 400, "type": "running"}, "estimated"),
                                       ({"kcal": 400, "estimated": True}, "type"),
                                       ({**RUN, "type": "jogging"}, "type"), ({**RUN, "type": None}, "type"),
                                       ({**RUN, "name": "run"}, "name")])
        self.rejected("log_weight", [({"value": 82.4}, "unit"), ({"value": 82.4, "unit": "stone"}, "unit")])
        self.rejected("log_scan", [({"date": DAY, "total_mass": 84}, "unit"), ({"date": DAY}, "total_mass"),
                                   ({"body_fat_pct": 20, "time": "08:00"}, "time")])
        self.assertFalse((self.home / "diet" / "records.json").exists())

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
        self.assertEqual({**week, "per_day": None, "estimated": None}, {
            **views.without_app_fields(shown), "per_day": None, "estimated": None})
        self.assertEqual(week["per_day"][-1]["kcal_eaten"], 260)
        self.assertEqual(self.data("get_scans"), views.without_app_fields(views.scans(document)))
        self.assertEqual(self.data("get_scans", from_date="2026-03-11")["scans"], [])
        self.assertEqual(self.data("get_latest_weight"), {"weight": weight, "weight_unit": "kg"})
        today, earlier = self.data("get_period", days=1)["end"], self.data("get_period", days=1, end_days_ago=2)["end"]
        self.assertEqual((datetime.fromisoformat(today) - datetime.fromisoformat(earlier)).days, 2)
        self.assertEqual(self.document(), document)

    def test_no_weight(self):
        self.assertEqual(self.data("get_latest_weight"), {"weight": None, "weight_unit": "kg"})

    def test_a_day_without_a_food_record_has_no_amounts_eaten(self):
        Records(self.home).set_resting(DAY, 1700)
        Records(self.home).set_targets(DAY, {"net_kcal": -400, "protein_g": 100})
        self.data("log_exercise", **RUN, date=DAY)
        for tool in ("get_day", "recap_day"):
            day = self.data(tool, date=DAY)
            self.assertEqual(day["totals"], {**dict.fromkeys(("kcal_eaten", "protein_g", "fat_g", "carbs_g", "fiber_g")), "kcal_burned": 410,
                                             "estimated": {"eaten": False, "burned": True}})
            self.assertEqual([(row["name"], row["budget"], row["eaten"], row["pct"], row["left"], row["met"]) for row in day["targets"]],
                             [("kcal", 1710, None, None, 1710, None), ("protein_g", 100, None, None, 100, None)])
            self.assertIsNone(day["calories"])
        saved = self.data("save_day_summary", "chat:2", text="A run.", date=DAY)["summary"]
        self.assertEqual(saved, {"date": DAY, "text": "A run.", "confirmed_at": saved["confirmed_at"]})
        self.assertEqual((self.document()["day_summary"][0]["totals"]["kcal_eaten"], views.day(self.document(), DAY)["summary"]["totals"]["kcal_eaten"]), (0, 0))
        unknown = dict.fromkeys(("kcal_eaten", "protein_g", "fat_g", "carbs_g", "fiber_g"))
        day, period = self.data("get_day", date=DAY), self.data("get_period", days=2, end_date=DAY)
        self.assertEqual(day["summary"], {"text": "A run.", "confirmed_at": saved["confirmed_at"]})
        for amounts in (day["totals"], *period["per_day"], period["sums"], period["averages"]):
            self.assertEqual({key: amounts[key] for key in unknown}, unknown)
        self.assertEqual(period["sums"]["kcal_burned"], 410)
        self.assertIsNone(self.data("get_range", kind="week", date=DAY)["food_types"]["kcal"])
        for asked in ({}, {"type": "breakfast"}):
            listed = self.data("get_records", kind="food", from_date=DAY, to_date=DAY, **asked)
            self.assertEqual([listed[key] for key in ("count", "records", "kcal", "protein_g", "fat_g", "carbs_g", "fiber_g")], [0, [], *[None] * 5])
        self.data("log_food", items=[{**EGGS, "kcal": 0}], date=DAY)
        day, period = self.data("get_day", date=DAY), self.data("get_period", days=2, end_date=DAY)
        self.assertEqual([one["kcal_eaten"] for one in (day["totals"], *period["per_day"], period["sums"])], [0, None, 0, 0])
        self.assertNotIn("totals", day["summary"])
        self.assertEqual(self.data("get_range", kind="week", date=DAY)["food_types"]["kcal"], 0)
        self.assertEqual([self.data("get_records", kind="food", from_date=DAY, to_date=DAY, **asked)["kcal"] for asked in
                          ({}, {"type": EGGS["type"]}, {"type": "drink"})], [0, 0, None])

    def test_rejected_input(self):
        self.rejected("get_period", [({"days": 31}, "days"), ({}, "days"), ({"days": 7, "end_date": "today"}, "end_date"),
                                     ({"days": 7, "end_date": DAY, "end_days_ago": 1}, "end_days_ago")])
        self.rejected("get_range", [({}, "kind"), ({"kind": "last30"}, "kind"), ({"kind": "week", "date": "last week"}, "date"),
                                    ({"kind": "last7", "date": "2999-01-01"}, "date"), ({"kind": "week", "ago": -1}, "ago"),
                                    ({"kind": "week", "ago": 10**9}, "ago"), ({"kind": "week", "date": DAY, "ago": 1}, "ago")])
        self.rejected("get_scans", [({"from_date": "March"}, "from_date")])

    def test_a_range_is_the_dashboards(self):
        self.data("log_food", items=[EGGS], date=DAY)
        Records(self.home).set_targets(DAY, {"net_kcal": 300, "protein_g": 100})
        Records(self.home).set_resting(DAY, 1700)
        self.assertEqual(self.data("get_range", kind="week", date=DAY)["food_types"]["rows"][0]["kcal"], 155)
        today = datetime.now(ZoneInfo(ZONE)).date().isoformat()

        def shown(day):
            found = views.without_app_fields(views.date_range(self.document(), kind, day, today))
            found["food_types"]["kcal"] = found["food_types"]["kcal"] if found["counted"] else None
            return found
        for kind in dates.RANGES:
            with self.subTest(kind=kind):
                current, before = self.data("get_range", kind=kind), self.data("get_range", kind=kind, ago=1)
                self.assertEqual(current, shown(today))
                self.assertEqual(self.data("get_range", kind=kind, ago=0), current)
                self.assertEqual(before, shown(current["previous"]))
                self.assertEqual(self.data("get_range", kind=kind, ago=2), shown(before["previous"]))
                self.assertEqual(self.data("get_range", kind=kind, date=DAY), shown(DAY))


class Targets(Tools):
    def test_set_and_delete_return_every_entry(self):
        before = datetime.now(ZoneInfo(ZONE)).date().isoformat()
        first = self.data("set_targets", net_kcal=-400, protein_g=120)["targets"]
        today = first["net_kcal"][0]["date"]
        self.assertIn(today, (before, datetime.now(ZoneInfo(ZONE)).date().isoformat()))
        self.assertEqual(first, {"net_kcal": [{"date": today, "value": -400, "rule": "le"}], "protein_g": [{"date": today, "value": 120, "rule": "ge"}],
                                 "fat_g": [], "carbs_g": [], "fiber_g": []})
        backdated = self.data("set_targets", net_kcal=300, fat_g=None, date=DAY)["targets"]
        self.assertEqual(backdated, {**first, "net_kcal": [{"date": DAY, "value": 300, "rule": "ge"}, *first["net_kcal"]],
                                     "fat_g": [{"date": DAY, "value": None, "rule": None}]})
        self.assertEqual(self.data("delete_targets", names=["net_kcal", "fat_g"], date=DAY),
                         {"deleted": {"date": DAY, "names": ["net_kcal", "fat_g"]}, "targets": first})
        self.assertEqual(self.data("set_targets", fiber_g=30, days_ago=2)["targets"]["fiber_g"][0]["value"], 30)
        self.assertEqual(self.data("delete_targets", names=["fiber_g"], days_ago=2)["targets"], first)

    def test_rules(self):
        saved = self.data("set_targets", date=DAY, net_kcal=-400, net_kcal_rule="ge", carbs_g=150, carbs_g_rule="ge", protein_g=180, protein_g_rule="eq",
                          fat_g=60)["targets"]
        self.assertEqual({name: entries[0]["rule"] for name, entries in saved.items() if entries},
                         {"net_kcal": "ge", "protein_g": "eq", "fat_g": "le", "carbs_g": "ge"})
        self.assertEqual(self.data("set_targets", date=DAY, net_kcal=-400, protein_g=130, fat_g=None, carbs_g=180, carbs_g_rule="eq")["saved"], {
            "date": DAY, "text": ["Net: at least 400 kcal deficit a day.", "Protein: at least 130 g a day.", "Fat: no target.",
                                  "Carbs: exactly 180 g a day, met within 18 g."]})
        self.assertEqual(self.data("set_targets", date=DAY, net_kcal=300, fiber_g=25.5, fiber_g_rule="eq")["saved"]["text"],
                         ["Net: at least 300 kcal surplus a day.", "Fiber: exactly 25.5 g a day, met within 2.55 g."])
        for value, rule, words in ((-400, "ge", "at most 400 kcal deficit a day"), (300, "le", "at most 300 kcal surplus a day"), (0, "ge", "no deficit"),
                                   (-400, "eq", "exactly 400 kcal deficit a day, met within 40 kcal"), (None, None, "no target")):
            given = {"net_kcal": value} if value is None else {"net_kcal": value, "net_kcal_rule": rule}
            self.assertEqual(self.data("set_targets", date=DAY, **given)["saved"]["text"], [f"Net: {words}."])
        self.data("set_resting_burn", kcal=1740, date=DAY)
        self.assertEqual(self.data("set_targets", eat_kcal=1740, net_kcal_rule="ge", date=DAY)["targets"]["net_kcal"],
                         [{"date": DAY, "value": 0, "rule": "ge"}])
        for given, name, message in (
                ({"carbs_g_rule": "ge"}, "carbs_g_rule", "Give carbs_g with its rule."),
                ({"carbs_g_rule": "ge", "fat_g": 60}, "carbs_g_rule", "Give carbs_g with its rule."),
                ({"carbs_g": None, "carbs_g_rule": "ge"}, "carbs_g_rule", "Give carbs_g with its rule."),
                ({"net_kcal_rule": "le", "fat_g": 60}, "net_kcal_rule", "Give net_kcal or eat_kcal with its rule."),
                ({"net_kcal": 0, "net_kcal_rule": "eq"}, "net_kcal_rule",
                 "A net target of exactly 0 has no percent. Say at most 0 or at least 0.")):
            with self.subTest(given=given):
                answer = self.answer("set_targets", **given)
                self.assertEqual((answer["parameter"], answer["message"]), (name, message))
        self.rejected("set_targets", [({"carbs_g": 150, "carbs_g_rule": ">"}, "carbs_g_rule"), ({"carbs_g_rule": "ge"}, "carbs_g_rule")])

    def test_calories_to_eat(self):
        self.assertEqual(self.answer("set_targets", eat_kcal=1340, date="2026-03-01")["message"],
                         "No base burn is set on 2026-03-01, so calories to eat cannot become a net target. Set the base burn first, or give the "
                         "net target itself.")
        self.data("set_resting_burn", kcal=1740, date="2026-03-01")
        self.data("set_resting_burn", kcal=1730, date=DAY)
        for day, eat, net, text in (
                ("2026-03-01", 1340, -400, "1340 kcal to eat a day is a net target of 400 kcal deficit with the base burn of 1740 kcal."),
                ("2026-03-05", 2040, 300, "2040 kcal to eat a day is a net target of 300 kcal surplus with the base burn of 1740 kcal."),
                ("2026-03-06", 1740, 0, "1740 kcal to eat a day is a net target of 0 kcal with the base burn of 1740 kcal."),
                (DAY, 1340, -390, "1340 kcal to eat a day is a net target of 390 kcal deficit with the base burn of 1730 kcal."),
                ("2026-03-12", 2030, 300, "2030 kcal to eat a day is a net target of 300 kcal surplus with the base burn of 1730 kcal.")):
            with self.subTest(day):
                answer = self.data("set_targets", eat_kcal=eat, date=day)
                self.assertEqual(answer["saved"]["text"], [
                    "Net: no surplus." if net == 0 else f"Net: at least {abs(net)} kcal {'surplus' if net == 300 else 'deficit'} a day."])
                self.assertEqual(answer["converted"], {"eat_kcal": eat, "resting": eat - net, "net_kcal": net,
                                                       "text": f"{text} Exercise adds to what can be eaten."})
                self.assertEqual(answer["targets"]["net_kcal"][-1], {"date": day, "value": net, "rule": "ge" if net == 300 else "le"})
        self.assertNotIn("converted", self.data("set_targets", net_kcal=0))

    def test_rejected_input(self):
        self.rejected("set_targets", [({}, "targets"), ({"net_kcal": "-400"}, "net_kcal"), ({"fat_g": "60"}, "fat_g"),
                                      ({"net_kcal": -400, "date": "2026-02-30"}, "date"), ({"weight": 80}, "weight"),
                                      ({"net_kcal": -400, "eat_kcal": 1340}, "eat_kcal"), ({"date": DAY}, "targets")])
        self.data("set_targets", net_kcal=-400, date=DAY)
        self.rejected("delete_targets", [({"names": ["net_kcal"], "date": "2026-03-11"}, "date"), ({"names": [], "date": DAY}, "names"),
                                         ({"names": ["weight"], "date": DAY}, "names"), ({"date": DAY}, "names")])

    def test_a_day_and_its_recap_carry_the_rows(self):
        Records(self.home).set_resting(DAY, 1700)
        Records(self.home).set_targets(DAY, {"net_kcal": 300})
        self.data("log_food", items=[EGGS], date=DAY)
        day = self.data("get_day", date=DAY)
        self.assertEqual((day["calories"]["total"], "split" in day), (2000, False))
        rows = day["targets"]
        self.assertEqual([(row["name"], row["eaten"], row["left"]) for row in rows], [("kcal", 155, 1845)])
        self.assertNotIn("level", rows[0])
        recap = self.data("recap_day", date=DAY)
        self.assertEqual((recap["targets"], recap["target_starts"]), (rows, {**dict.fromkeys(TARGETS), "net_kcal": DAY}))


class Resting(Tools):
    def test_set_and_delete_return_every_entry(self):
        before = datetime.now(ZoneInfo(ZONE)).date().isoformat()
        now = self.data("set_resting_burn", kcal=1700)["resting"]
        self.assertIn(now, [[{"date": day, "kcal": 1700}] for day in (before, datetime.now(ZoneInfo(ZONE)).date().isoformat())])
        backdated = self.data("set_resting_burn", kcal=1740, date=DAY)["resting"]
        self.assertEqual(backdated, [{"date": DAY, "kcal": 1740}, *now])
        self.assertEqual(self.data("delete_resting_burn", date=DAY), {"deleted": {"date": DAY}, "resting": now})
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
        energy = {"resting": 1740, "resting_since": DAY, "exercise": 410, "burned": 2150, "net": -1995}
        self.assertEqual([found["energy"] for found in (day, recap, week["per_day"][-1])], [{**energy, "net_target": None, "net_rule": None, "net_met": None}] * 2 + [energy])
        self.assertEqual(self.document()["day_summary"][0]["totals"]["kcal_net"], -255)   # its format is kept
        for answer in (recap, saved, day, week):
            self.assertNotIn("kcal_net", str(answer))
            self.assertNotIn("'net': True", str(answer))


class NothingEaten(Tools):
    def test_set_and_taken_back(self):
        self.data("recap_day", date=DAY)
        said = f"{dates.short(DAY, datetime.now(ZoneInfo(ZONE)).date().isoformat())}"
        for marked, changed, text in ((True, True, f"{said} is saved as a day on which nothing was eaten."),
                                      (True, False, f"{said} is saved as a day on which nothing was eaten."),
                                      (False, True, f"{said} is no longer marked as nothing eaten. It has no food record now."),
                                      (False, False, f"{said} was not marked as nothing eaten.")):
            self.assertEqual(self.data("set_nothing_eaten", marked=marked, date=DAY), {
                "date": DAY, "nothing_eaten": marked, "changed": changed, "text": text, **({"close_open": True} if changed else {})})
        self.rejected("set_nothing_eaten", [({"marked": True, "date": "2999-01-01"}, "date"), ({"date": DAY}, "marked"),
                                            ({"marked": "yes", "date": DAY}, "marked")])

    def test_a_marked_day_has_zeros_for_the_chat(self):
        self.data("set_nothing_eaten", marked=True, date=DAY)
        period = self.data("get_period", days=2, end_date=DAY)
        listed = [self.data("get_records", kind="food", to_date=DAY, **asked)["kcal"] for asked in
                  ({"from_date": DAY}, {"from_date": DAY, "type": "breakfast"}, {"from_date": "2026-03-09", "type": "breakfast"})]
        shown = [self.data("get_day", date=DAY)["totals"], *period["per_day"], period["sums"], period["averages"]]
        self.assertEqual([amounts["kcal_eaten"] for amounts in shown], [0, None, 0, 0, 0])
        self.assertEqual([amounts["protein_g"] for amounts in shown], [0, None, 0, 0, 0])
        self.assertEqual((listed, self.data("get_range", kind="week", date=DAY)["food_types"]["kcal"]), ([0, 0, None], 0))

    def test_food_on_a_marked_day(self):
        self.data("log_food", items=[EGGS], date="2026-03-08")
        self.rejected("set_nothing_eaten", [({"marked": True, "date": "2026-03-08"}, "date")])
        for day in ("2026-03-09", DAY):
            self.data("set_nothing_eaten", marked=True, date=day)
        self.assertEqual(self.data("get_records", kind="food", from_date="2026-03-01", to_date="2026-03-31")["nothing_eaten"], ["2026-03-09", DAY])
        self.assertNotIn("nothing_eaten", self.data("get_records", kind="exercise", from_date=DAY, to_date=DAY))
        self.assertIn(" was marked as nothing eaten. The mark is removed, because food is logged for it now.",
                      self.data("log_food", items=[{**EGGS, "kcal": 0}], date=DAY)["nothing_eaten_removed"])
        self.assertNotIn("nothing_eaten_removed", self.data("log_food", items=[EGGS], date=DAY))
        self.assertIn("nothing_eaten_removed", self.data("update_record", id="f1", changes={"date": "2026-03-09"}))
        self.assertEqual(self.document()["nothing_eaten"], [])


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
        self.data("recap_day", "chat:3", date=DAY)
        summary = self.data("save_day_summary", "chat:4", text="Two boiled eggs and a run.", date=DAY)["summary"]
        self.assertEqual(summary["text"], "Two boiled eggs and a run.")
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
