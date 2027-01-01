"""The dashboard's answers for the example records and for none, whole."""
import contextlib
import io
import json
import os
import shutil
import unittest
from datetime import date
from unittest import mock

from packages.diet import http, records_cli, schema, views
from packages.diet.calc import NUTRIENTS
from packages.diet.schema import MEASURES, TARGETS
from packages.diet.store import Records
from packages.diet.tests import example
from packages.paths import HOME_SETTING
from packages.testing import scratch

NOT_ESTIMATED = {"eaten": False, "burned": False, "net": False}
ESTIMATED = {"eaten": True, "burned": True, "net": True}
NOTHING = {"kcal_eaten": 0, "kcal_burned": 0, "kcal_net": 0, "protein_g": 0, "fat_g": 0, "carbs_g": 0, "fiber_g": 0,
           "estimated": NOT_ESTIMATED}
TENTH = {"kcal_eaten": 470, "kcal_burned": 410, "kcal_net": 60, "protein_g": 33.9, "fat_g": 18, "carbs_g": 50.1,
         "fiber_g": 8.1, "estimated": ESTIMATED}
NINTH = {"kcal_eaten": 650, "kcal_burned": 140, "kcal_net": 510, "protein_g": 35, "fat_g": 20, "carbs_g": 80,
         "fiber_g": 4, "estimated": ESTIMATED}


def energy(resting, since, exercise, burned, net):
    return {"resting": resting, "resting_since": since, "exercise": exercise, "burned": burned, "net": net}


class Views(unittest.TestCase):
    def setUp(self):
        self.maxDiff = None
        self.home = scratch()
        self.addCleanup(shutil.rmtree, self.home)
        self.records = Records(self.home)

    def get(self, path):
        status, body = http.handle(path.split("/"), self.home)
        self.assertEqual(status, 200, body)
        return body

    def example(self):
        example.write(self.records, date(2026, 3, 10))


class Example(Views):
    def setUp(self):
        super().setUp()
        self.example()

    def test_day(self):
        saved = self.records.read()
        self.assertEqual(self.get("day/2026-03-10"), {
            "date": "2026-03-10", "weekday": "Tuesday", "has_records": True, "totals": TENTH,
            "energy": energy(None, None, 410, None, None),
            "calories": {"whole": "eaten", "total": 470, "slices": [
                {"name": "protein", "kcal": 128, "pct": 27}, {"name": "fat", "kcal": 153, "pct": 33},
                {"name": "carbs", "kcal": 189, "pct": 40}]},
            "split": {"protein_pct": 27, "fat_pct": 33, "carbs_pct": 40},
            "targets": [],
            "food": [
                {**saved["food"][0], "title": "Breakfast", "icon": "breakfast", "beside": "two boiled eggs",
                 "detail": "two boiled eggs", "more": "Breakfast"},
                {**saved["food"][1], "title": "Breakfast", "icon": "breakfast", "beside": "a banana", "detail": "a banana",
                 "more": "Breakfast"},
                {**saved["food"][2], "title": "Snack", "icon": "snack", "beside": "a protein bar", "detail": "a protein bar",
                 "more": "Snack"}],
            "exercise": [{**saved["exercise"][0], "title": "Running", "icon": "running", "beside": "5 km · 30 min",
                          "detail": "5 km · 30 min", "more": "Running", "name": "treadmill", "distance": 5, "distance_unit": "km"}],
            "weight": {"value": 82.4, "unit": "kg"}, "weights": saved["weight"][:1], "summary": None,
            "flow": {"low": -410, "high": 60, "steps": [
                {"kind": "exercise", "id": "e1", "title": "Running", "icon": "running", "detail": "5 km · 30 min",
                 "name": "treadmill", "type": "running", "kcal": -410, "from": 0, "to": -410},
                {"kind": "food", "id": "f1", "title": "Breakfast", "icon": "breakfast", "detail": "two boiled eggs",
                 "name": "two boiled eggs", "type": None, "kcal": 155, "from": -410, "to": -255},
                {"kind": "food", "id": "f2", "title": "Breakfast", "icon": "breakfast", "detail": "a banana",
                 "name": "a banana", "type": None, "kcal": 105, "from": -255, "to": -150},
                {"kind": "food", "id": "f3", "title": "Snack", "icon": "snack", "detail": "a protein bar",
                 "name": "a protein bar", "type": None, "kcal": 210, "from": -150, "to": 60}]},
            "weight_change": {"value": -0.5, "since": "2026-03-09"},
            "weight_trend": {"days": 14, "start": "2026-02-25", "end": "2026-03-10", "unit": "kg",
                             "points": [{"date": "2026-03-09", "value": 82.9}, {"date": "2026-03-10", "value": 82.4}]}})
        self.assertEqual([r["name"] for r in saved["food"][:3]], ["two boiled eggs", "a banana", "a protein bar"])

    def test_periods(self):
        for days, start in ((7, "2026-03-04"), (30, "2026-02-09")):
            with self.subTest(days=days):
                body = self.get(f"period/2026-03-10/{days}")
                per_day = body.pop("per_day")
                self.assertEqual(body, {
                    "start": start, "end": "2026-03-10", "days": days, "days_with_records": 2,
                    "sums": {"kcal_eaten": 1120, "kcal_burned": 550, "protein_g": 68.9, "fat_g": 38,
                             "carbs_g": 130.1, "fiber_g": 12.1},
                    "averages": {"kcal_eaten": 560, "kcal_burned": 275, "protein_g": 34.5, "fat_g": 19,
                                 "carbs_g": 65.1, "fiber_g": 6.1},
                    "estimated": ESTIMATED, "energy": {"net_average": None, "net_days": 0},
                    "weight": {"unit": "kg", "points": [{"date": "2026-03-09", "value": 82.9},
                                                        {"date": "2026-03-10", "value": 82.4}], "change": -0.5}})
                self.assertEqual(len(per_day), days)
                self.assertEqual([entry["date"] for entry in per_day], sorted({entry["date"] for entry in per_day}))
                self.assertEqual(per_day[0]["date"], start)
                self.assertEqual(per_day[-3:], [
                    {"date": "2026-03-08", "weekday": "Sunday", "has_records": False, **NOTHING,
                     "energy": energy(None, None, 0, None, None)},
                    {"date": "2026-03-09", "weekday": "Monday", "has_records": True, **NINTH,
                     "energy": energy(None, None, 140, None, None)},
                    {"date": "2026-03-10", "weekday": "Tuesday", "has_records": True, **TENTH,
                     "energy": energy(None, None, 410, None, None)}])

    def test_scans(self):
        self.assertEqual(self.get("scans"), {
            "unit": "kg",
            "scans": [{"id": "s1", "date": "2025-12-10", "method": "DEXA", "saved_unit": "kg", "total_mass": 84,
                       "body_fat_pct": 24.8, "fat_mass": 20.8, "lean_mass": 60.2, "bone_mineral_content": 3,
                       "visceral_fat": 0.9, "note": None},
                      {"id": "s2", "date": "2026-03-07", "method": "DEXA", "saved_unit": "kg", "total_mass": 82.8,
                       "body_fat_pct": 23.1, "fat_mass": 19.1, "lean_mass": 60.6, "bone_mineral_content": 3.1,
                       "visceral_fat": 0.7, "note": None}],
            "change": {"from": "2025-12-10", "to": "2026-03-07", "total_mass": -1.2, "body_fat_pct": -1.7,
                       "fat_mass": -1.7, "lean_mass": 0.4, "bone_mineral_content": 0.1, "visceral_fat": -0.2}})
        later = views.scans(self.records.read(), from_date="2025-12-11")
        self.assertEqual(([scan["id"] for scan in later["scans"]], later["change"]), (["s2"], None))

    def test_whole_numbers_have_no_decimal_point(self):
        for path in ("day/2026-03-10", "period/2026-03-10/30", "scans"):
            self.assertNotRegex(json.dumps(self.get(path)), r"\d\.0\b")

    def test_saved_summary_is_shown(self):
        self.records.open_close("2026-03-10", "chat:1")
        summary = self.records.save_summary("2026-03-10", "Eggs, a banana, a bar and a run.", "chat:2")
        self.assertEqual(self.get("day/2026-03-10")["summary"],
                         {"text": "Eggs, a banana, a bar and a run.", "totals": TENTH,
                          "confirmed_at": summary["confirmed_at"]})

    def test_targets(self):
        before = self.get("day/2026-03-10")
        self.records.set_targets("2026-03-08", {"kcal": 600, "fiber_g": 30})
        self.records.set_targets("2026-03-10", {"protein_g": 30, "fiber_g": None})
        starts = views.target_starts(self.records.read(), "2026-03-10")
        self.assertEqual(starts, {"kcal": "2026-03-08", "protein_g": "2026-03-10", "fat_g": None, "carbs_g": None,
                                  "fiber_g": "2026-03-10"})
        self.assertEqual(views.target_starts(self.records.read(), "2026-03-07"), dict.fromkeys(TARGETS))
        self.assertEqual(self.get("day/2026-03-10"), {
            **before,
            "calories": {"whole": "budget", "total": 1010, "slices": [
                {"name": "protein", "kcal": 128, "pct": 13}, {"name": "fat", "kcal": 153, "pct": 15},
                {"name": "carbs", "kcal": 189, "pct": 19}, {"name": "left", "kcal": 540, "pct": 53}]},
            "targets": [
            {"name": "kcal", "unit": "kcal", "kind": "limit", "target": 600, "extra": 410, "budget": 1010,
             "eaten": 470, "pct": 47, "left": 540, "over": 0, "estimated": True},
            {"name": "protein_g", "unit": "g", "kind": "reach", "target": 30, "extra": 0, "budget": 30,
             "eaten": 33.9, "pct": 113, "left": 0, "over": 3.9, "estimated": True}]})
        self.assertEqual([(row["name"], row["eaten"], row["left"]) for row in self.get("day/2026-03-09")["targets"]],
                         [("kcal", 650, 90), ("fiber_g", 4, 26)])
        self.assertEqual([(row["eaten"], row["extra"], row["left"], row["estimated"])
                          for row in self.get("day/2026-03-08")["targets"]], [(0, 0, 600, False), (0, 0, 30, False)])
        self.assertEqual(self.get("day/2026-03-07")["targets"], [])
        self.records.set_targets("2026-03-11", {name: None for name in TARGETS})
        self.assertEqual(self.get("day/2026-03-11")["targets"], [])
        self.records.set_targets("2026-03-11", {name: 100 for name in reversed(TARGETS)})
        self.assertEqual([(row["name"], row["kind"]) for row in self.get("day/2026-03-11")["targets"]],
                         [("kcal", "limit"), ("protein_g", "reach"), ("fat_g", "limit"), ("carbs_g", "limit"),
                          ("fiber_g", "reach")])

    def test_resting_burn(self):
        before = self.get("day/2026-03-10")
        self.records.set_resting("2026-03-10", 1730)
        after = self.get("day/2026-03-10")
        self.assertEqual(after, {**before, "energy": energy(1730, "2026-03-10", 410, 2140, -1670), "flow": after["flow"]})
        self.assertEqual(self.get("day/2026-03-09")["energy"], energy(None, None, 140, None, None))
        self.records.set_resting("2026-03-08", 500)   # backdated: the past days follow, the later entry stays
        self.assertEqual(self.get("day/2026-03-08")["energy"], energy(500, "2026-03-08", 0, 500, None))
        for days in (7, 30):
            with self.subTest(days=days):
                body = self.get(f"period/2026-03-10/{days}")
                self.assertEqual([entry["energy"] for entry in body["per_day"][-4:]], [
                    energy(None, None, 0, None, None), energy(500, "2026-03-08", 0, 500, None),
                    energy(500, "2026-03-08", 140, 640, 10), energy(1730, "2026-03-10", 410, 2140, -1670)])
                self.assertEqual(body["energy"], {"net_average": -830, "net_days": 2})
        self.records.set_resting("2026-03-10", None)
        self.assertEqual(self.get("day/2026-03-10")["energy"], energy(None, "2026-03-10", 410, None, None))
        self.records.delete_resting("2026-03-10")
        self.assertEqual(self.get("day/2026-03-10")["energy"], energy(500, "2026-03-08", 410, 910, -440))

    def test_a_confirmed_summary_stays_when_the_resting_burn_changes_afterwards(self):
        self.records.set_resting("2026-03-10", 1730)
        self.records.open_close("2026-03-10", "chat:1")
        self.records.save_summary("2026-03-10", "Eggs, a banana, a bar and a run.", "chat:2")
        before = self.get("day/2026-03-10")
        self.records.set_resting("2026-03-01", 1690)
        self.records.delete_resting("2026-03-10")
        after = self.get("day/2026-03-10")
        self.assertEqual((before["energy"]["net"], after["energy"]["net"]), (-1670, -1630))
        self.assertEqual(after, {**before, "energy": after["energy"], "flow": after["flow"]})

    def test_days_with_a_net_and_days_with_records_are_counted_apart(self):
        self.records.set_resting("2026-03-01", 1700)
        self.records.delete("f4")   # the only food of 2026-03-09, which keeps its exercise
        body = self.get("period/2026-03-10/7")
        self.assertEqual((body["days_with_records"], body["energy"]), (2, {"net_average": -1640, "net_days": 1}))

    def test_resting_burn_does_not_enlarge_the_budget(self):
        self.records.set_targets("2026-03-10", {"kcal": 1800})
        before = self.get("day/2026-03-10")
        self.records.set_resting("2026-03-10", 1730)
        after = self.get("day/2026-03-10")
        self.assertEqual((after["targets"], after["calories"]), (before["targets"], before["calories"]))

    def test_records_command(self):
        self.records.set_targets("2026-03-09", {"kcal": 2000})
        self.records.set_targets("2026-03-10", {"kcal": 1900, "fat_g": 60})
        self.records.set_resting("2026-03-09", 1730)
        self.records.open_close("2026-03-09", "chat:1")
        self.records.save_summary("2026-03-09", "Noodles and yoga.", "chat:2")
        saved = self.records.read()
        self.assertEqual(saved["day_summary"][0]["totals"].pop("kcal_net"), 510)   # saved, but not printed
        del saved["day_summary"][0]["totals"]["estimated"]["net"]
        kinds = ("food", "exercise", "weight", "scan", "day_summary", "resting")
        with mock.patch.dict(os.environ, {HOME_SETTING: str(self.home)}):
            for argv, day in (([], None), (["--date", "2026-03-09"], "2026-03-09")):
                with contextlib.redirect_stdout(io.StringIO()) as printed:
                    self.assertEqual(records_cli.main(argv), 0)
                def shown(entries):
                    return [entry for entry in entries if day in (None, entry["date"])]
                self.assertEqual(json.loads(printed.getvalue()), {
                    **{kind: shown(saved[kind]) for kind in kinds},
                    "targets": {name: shown(entries) for name, entries in saved["targets"].items()}})


class Edges(Views):
    def test_empty_folder(self):
        self.assertEqual(self.get("day/2026-03-10"), {
            "date": "2026-03-10", "weekday": "Tuesday", "has_records": False, "totals": NOTHING,
            "energy": energy(None, None, 0, None, None),
            "calories": {"whole": "eaten", "total": 0, "slices": []}, "split": None,
            "targets": [], "food": [], "exercise": [], "weight": None, "weights": [], "summary": None,
            "flow": {"low": 0, "high": 0, "steps": []}, "weight_change": None,
            "weight_trend": {"days": 14, "start": "2026-02-25", "end": "2026-03-10", "unit": None, "points": []}})
        body = self.get("period/2026-03-10/7")
        self.assertEqual(body["per_day"][0], {"date": "2026-03-04", "weekday": "Wednesday", "has_records": False,
                                              **NOTHING, "energy": energy(None, None, 0, None, None)})
        self.assertEqual((body["days_with_records"], body["averages"], body["estimated"], body["weight"]),
                         (0, None, NOT_ESTIMATED, {"unit": None, "points": [], "change": None}))
        self.assertEqual(self.get("scans"), {"unit": None, "scans": [], "change": None})
        self.assertIsNone(views.latest_weight(self.records.read()))
        self.assertEqual(list(self.home.iterdir()), [])

    def test_bad_requests(self):
        for path, status in (("day/2026-02-30", 400), ("day/today", 400), ("period/2026-3-10/7", 400),
                             ("period/2026-03-10/0", 400), ("period/2026-03-10/31", 400),
                             ("period/2026-03-10/week", 400), ("period/0001-01-05/30", 400),
                             ("day", 404), ("scans/1", 404), ("goals", 404)):
            with self.subTest(path=path):
                got, body = http.handle(path.split("/"), self.home)
                self.assertEqual((got, body["error"]["code"]), (status, "invalid_request" if status == 400 else "not_found"))

    def test_weights_show_in_the_unit_of_the_latest_record(self):
        self.records.add_many("weight", [
            {"date": "2026-03-10", "time": "21:00", "value": 180, "unit": "lb"},
            {"date": "2026-03-10", "time": "07:00", "value": 82.1, "unit": "kg"},
            {"date": "2026-03-09", "time": None, "value": 82.1, "unit": "kg"}])
        document = self.records.read()
        self.assertEqual(views.latest_weight(document)["id"], "w1")
        day = self.get("day/2026-03-10")
        self.assertEqual((day["weight"], day["has_records"]), ({"value": 180, "unit": "lb"}, False))
        self.assertEqual([(r["id"], r["unit"]) for r in day["weights"]], [("w2", "kg"), ("w1", "lb")])
        self.assertEqual(self.get("period/2026-03-10/7")["weight"],
                         {"unit": "lb", "points": [{"date": "2026-03-09", "value": 181},
                                                   {"date": "2026-03-10", "value": 180}], "change": -1})
        self.records.add_many("weight", [{"date": "2026-03-11", "time": None, "value": 82, "unit": "kg"}])
        self.assertEqual(self.get("day/2026-03-10")["weight"], {"value": 81.6, "unit": "kg"})

    def test_weight_change_since_the_last_earlier_day_with_a_weight(self):
        def weight(day, value, unit="kg", time=None):
            return {"date": f"2026-03-{day}", "time": time, "value": value, "unit": unit}
        for name, weights, expected in (
                ("the day before", [weight("09", 82.9), weight("10", 82.4)], {"value": -0.5, "since": "2026-03-09"}),
                ("several days back", [weight("01", 84), weight("06", 82), weight("10", 82.4)],
                 {"value": 0.4, "since": "2026-03-06"}),
                ("none that day", [weight("09", 82.9), weight("11", 82.4)], None),
                ("no earlier one", [weight("10", 82.4), weight("11", 82)], None),
                ("several in a day", [weight("09", 83, time="21:00"), weight("09", 82, time="07:00"),
                                      weight("10", 81, time="20:00"), weight("10", 82.5, time="06:00")],
                 {"value": -2, "since": "2026-03-09"}),
                ("equal", [weight("09", 82.4), weight("10", 82.4)], {"value": 0, "since": "2026-03-09"}),
                # 82.1 and 81.9 kg show as 181 and 180.6 lb, so the change is that of these two.
                ("in the shown unit", [weight("08", 82.1), weight("10", 81.9), weight("11", 180, "lb")],
                 {"value": -0.4, "since": "2026-03-08"}),
                ("from another unit", [weight("09", 180, "lb"), weight("10", 82)], {"value": 0.4, "since": "2026-03-09"})):
            with self.subTest(name):
                self.assertEqual(views.weight_change({"weight": weights}, "2026-03-10"), expected)

    def test_weight_trend_is_the_fourteen_days_up_to_the_day(self):
        def weight(day, value, unit="kg", time=None):
            return {"date": day, "time": time, "value": value, "unit": unit}
        before, first, on, after = "2026-02-24", "2026-02-25", "2026-03-10", "2026-03-11"
        for name, weights, unit, expected in (
                ("skipped days and both ends", [weight(before, 84), weight(first, 83.5), weight("2026-03-02", 83), weight(on, 82.4),
                                                weight(after, 82)], "kg", [(first, 83.5), ("2026-03-02", 83), (on, 82.4)]),
                ("one, not on the day", [weight("2026-03-04", 83)], "kg", [("2026-03-04", 83)]),
                ("none in the window", [weight(before, 84), weight(after, 82)], None, []),
                ("the last of a day", [weight(on, 82.5, time="21:00"), weight(on, 82, time="07:00")], "kg", [(on, 82.5)]),
                ("in the unit of the latest", [weight(first, 82.1), weight(on, 81.9), weight(after, 180, "lb")], "lb",
                 [(first, 181), (on, 180.6)])):
            with self.subTest(name):
                self.assertEqual(views.weight_trend({"weight": weights}, on), {
                    "days": 14, "start": first, "end": on, "unit": unit,
                    "points": [{"date": day, "value": value} for day, value in expected]})

    def test_day_order_is_time_then_creation(self):
        run = {"date": "2026-03-10", "kcal": 100, "estimated": False, "type": "running"}
        self.records.add_many("exercise", [{**run, "note": name, "time": time} for name, time in
                                           (("a", None), ("b", "18:00"), ("c", "07:00"), ("d", "18:00"), ("e", None))])
        self.assertEqual([r["note"] for r in self.get("day/2026-03-10")["exercise"]], ["c", "b", "d", "a", "e"])

    def test_scans_with_missing_measures(self):
        self.records.add_many("scan", [{"date": "2026-03-01", "unit": "lb", "total_mass": 180, "body_fat_pct": 24},
                                       {"date": "2026-01-01", "unit": "kg", "total_mass": 82.1, "fat_mass": 20},
                                       {"date": "2026-03-05", "body_fat_pct": 23.5}])
        body = self.get("scans")
        self.assertEqual((body["unit"], [(s["id"], s["saved_unit"], s["total_mass"]) for s in body["scans"]]),
                         ("lb", [("s2", "kg", 181), ("s1", "lb", 180), ("s3", None, None)]))
        self.assertEqual(body["change"], {"from": "2026-01-01", "to": "2026-03-05", **dict.fromkeys(MEASURES)})
        self.assertIsNone(views.scans(self.records.read(), from_date="2026-04-01")["unit"])


class Words(Views):
    def shown(self, kind, **fields):
        record = {**dict.fromkeys(schema.RECORDS[kind]), "kind": kind, **fields}
        return views._in_words(record)

    def test_exercise(self):
        every = {"distance_km": 5, "minutes": 28, "steps": 6000, "incline_pct": 2, "elevation_gain_m": 120, "pack_weight_kg": 9.1,
                 "intensity": "hard", "avg_heart_rate": 152, "note": "treadmill"}
        for fields, beside, detail, more, old in (
                ({"type": "swimming"}, "", "", "Swimming", ("Swimming", None, None)),
                ({"type": "swimming", "note": "20 laps"}, "20 laps", "20 laps", "Swimming", ("20 laps", None, None)),
                ({"type": "running", "distance_km": 5, "note": "5 km run"}, "5 km", "5 km", "Running", ("5 km run", 5, "km")),
                ({"type": "running", "distance_km": 5, "avg_heart_rate": 160}, "5 km", "5 km · 160 bpm", "Running · 160 bpm",
                 ("Running", 5, "km")),
                ({"type": "running", "avg_heart_rate": 160, "note": "intervals"}, "160 bpm", "160 bpm", "Running",
                 ("intervals", None, None)),
                ({"type": "running", **every}, "5 km · 28 min",
                 "5 km · 28 min · 6000 steps · 2% incline · 120 m up · 9.1 kg pack · hard · 152 bpm",
                 "Running · 6000 steps · 2% incline · 120 m up · 9.1 kg pack · hard · 152 bpm", ("treadmill", 5, "km")),
                ({"type": "walking", "distance_km": 9.656}, "9.66 km", "9.66 km", "Walking", ("Walking", 9.66, "km")),
                ({"type": "walking", "distance_km": 0.4, "steps": 500}, "400 m · 500 steps", "400 m · 500 steps", "Walking",
                 ("Walking", 0.4, "km")),
                ({"type": "other", "note": "stretching"}, "stretching", "stretching", "Other", ("stretching", None, None)),
                ({"type": "other", "minutes": 60, "note": "badminton"}, "badminton", "badminton · 60 min", "Other · 60 min",
                 ("badminton", None, None))):
            with self.subTest(fields=fields):
                shown = self.shown("exercise", **fields)
                self.assertEqual((shown["beside"], shown["detail"], shown["more"]), (beside, detail, more))
                self.assertEqual((shown["name"], shown["distance"], shown["distance_unit"]), old)

    def test_every_type_has_its_title_and_icon(self):
        for kind in ("food", "exercise"):
            for entry in schema.TYPES[kind]:
                shown = self.shown(kind, type=entry["id"], name="x", note="x")
                self.assertEqual((shown["title"], shown["icon"]), (entry["name"], entry["icon"]))

    def test_base_and_net(self):
        self.example()
        self.records.set_resting("2026-03-10", 1730)
        steps = self.get("day/2026-03-10")["flow"]["steps"]
        self.assertEqual(steps[0], {"kind": "base", "id": None, "title": "Base burn", "icon": "base", "detail": "since Mar 10",
                                    "name": None, "type": None, "kcal": -1730, "from": 0, "to": -1730})
        self.assertEqual(steps[-1], {"kind": "net", "id": None, "title": "Net", "icon": None, "detail": "",
                                     "name": None, "type": None, "kcal": -1670, "from": 0, "to": -1670})

        for start, words in (("2026-01-02", "since Jan 2"), ("2025-12-28", "since Dec 28, 2025")):
            self.records.delete_resting(self.records.read()["resting"][0]["date"])
            self.records.set_resting(start, 1730)
            self.assertEqual(self.get("day/2026-03-10")["flow"]["steps"][0]["detail"], words)

    def test_alcohol_in_the_ring(self):
        self.records.add_many("food", [{"date": "2026-03-10", "name": name, "type": type_, "kcal": kcal, "protein_g": grams, "fat_g": 0,
                                        "carbs_g": 0, "fiber_g": 0, "estimated": True}
                                       for name, type_, kcal, grams in (("bar", "snack", 100, 25), ("vodka", "alcohol", 100, 0))])
        self.assertEqual([(part["name"], part["kcal"]) for part in self.get("day/2026-03-10")["calories"]["slices"]],
                         [("protein", 100), ("other", 100)])

    def test_a_file_that_cannot_be_used_is_503(self):
        self.example()
        for text, code in (("{", "records_invalid"), ('{"version": 1}', "records_unconverted")):
            self.records.path.write_text(text)
            for path in ("day/2026-03-10", "period/2026-03-10/7", "scans"):
                status, body = http.handle(path.split("/"), self.home)
                self.assertEqual((status, body["error"]["code"]), (503, code))


class Flow(Views):
    """The day as steps. Each record is (kind, name, kcal, time) with, when it matters, its creation."""
    DAY = "2026-03-10"
    MONTH_END = [("food", "yogurt", 249, "08:00"), ("food", "poke bowl", 738, "12:30"),
                 ("food", "milk tea", 319, "15:00"), ("exercise", "run", 399, "18:30")]

    def shown(self, records, resting=None):
        document = schema.empty()
        document["resting"] = [{"date": "2026-03-01", "kcal": resting}]
        for index, (kind, name, kcal, time, *created) in enumerate(records, 1):
            document[kind].append({
                **dict.fromkeys(schema.RECORDS[kind]),
                "id": f"{kind[0]}{index}", "kind": kind, "date": self.DAY, "time": time, "kcal": kcal,
                "estimated": True, "created_at": f"2026-03-10T20:00:{created[0] if created else index:02}Z",
                **({"type": "running", "note": name} if kind == "exercise" else
                   {"type": "snack", "name": name, **dict.fromkeys(NUTRIENTS, 0)})})
        return views.on_screen(views.day(document, self.DAY))

    def spans(self, *given):
        found = self.shown(*given)["flow"]
        return found["low"], found["high"], [(s["name"] or s["kind"], s["kcal"], s["from"], s["to"]) for s in found["steps"]]

    def test_each_step_starts_where_the_one_before_ended(self):
        no_food = self.MONTH_END[3:]
        for name, records, resting, expected in (
                ("all", self.MONTH_END, 1730, (-1730, 0, [
                    ("base", -1730, 0, -1730), ("yogurt", 249, -1730, -1481), ("poke bowl", 738, -1481, -743),
                    ("milk tea", 319, -743, -424), ("run", -399, -424, -823), ("net", -823, 0, -823)])),
                ("no base burn", self.MONTH_END, None, (0, 1306, [
                    ("yogurt", 249, 0, 249), ("poke bowl", 738, 249, 987), ("milk tea", 319, 987, 1306),
                    ("run", -399, 1306, 907)])),
                ("no food", no_food, 1730, (-2129, 0, [("base", -1730, 0, -1730), ("run", -399, -1730, -2129)])),
                ("only exercise", no_food, None, (-399, 0, [("run", -399, 0, -399)])),
                ("positive net", [("food", "a", 900, "08:00"), ("food", "b", 1100, "12:00")], 1730, (-1730, 270, [
                    ("base", -1730, 0, -1730), ("a", 900, -1730, -830), ("b", 1100, -830, 270), ("net", 270, 0, 270)])),
                ("0 kcal", [("food", "water", 0, "08:00"), ("exercise", "stretch", 0, "09:00")], 1730, (-1730, 0, [
                    ("base", -1730, 0, -1730), ("water", 0, -1730, -1730), ("stretch", 0, -1730, -1730),
                    ("net", -1730, 0, -1730)])),
                ("no food or exercise", [], 1730, (0, 0, []))):
            with self.subTest(name):
                self.assertEqual(self.spans(records, resting), expected)

    def test_order_is_time_then_creation_then_food_first(self):
        records = [("food", "no time, created last", 1, None, 50), ("food", "no time", 2, None, 10),
                   ("food", "same time, created later", 3, "12:00", 40), ("food", "tie", 4, "09:00", 30),
                   ("food", "tie, second in its list", 5, "09:00", 30),
                   ("exercise", "no time, in between", 6, None, 20), ("exercise", "same time, created first", 7, "12:00", 35),
                   ("exercise", "tie, exercise", 8, "09:00", 30), ("exercise", "first", 9, "07:00", 60)]
        shown = self.shown(records)
        self.assertEqual([step["name"] for step in shown["flow"]["steps"]], [
            "first", "tie", "tie, second in its list", "tie, exercise", "same time, created first",
            "same time, created later", "no time", "no time, in between", "no time, created last"])
        self.assertEqual([record["name"] for record in shown["exercise"]], [
            "first", "tie, exercise", "same time, created first", "no time, in between"])


if __name__ == "__main__":
    unittest.main()
