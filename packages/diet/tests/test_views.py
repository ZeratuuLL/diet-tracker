"""The dashboard's answers for the example records and for none, whole."""
import contextlib
import io
import json
import os
import shutil
import unittest
from datetime import date
from unittest import mock

from packages.diet import http, records_cli, views
from packages.diet.store import MEASURES, TARGETS, Records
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
            "split": {"protein_pct": 27, "fat_pct": 33, "carbs_pct": 40,
                      "protein_kcal": 128, "fat_kcal": 153, "carbs_kcal": 189},
            "targets": [],
            "food": saved["food"][:3], "exercise": saved["exercise"][:1],
            "weight": {"value": 82.4, "unit": "kg"}, "weights": saved["weight"][:1], "summary": None,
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
        self.assertEqual(self.get("day/2026-03-10"), {**before, "energy": energy(1730, "2026-03-10", 410, 2140, -1670)})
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
        self.assertEqual(after, {**before, "energy": after["energy"]})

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
            "weight_change": None,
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
        self.records.add_many("exercise", [{**run, "name": name, "time": time} for name, time in
                                           (("a", None), ("b", "18:00"), ("c", "07:00"), ("d", "18:00"), ("e", None))])
        self.assertEqual([r["name"] for r in self.get("day/2026-03-10")["exercise"]], ["c", "b", "d", "a", "e"])

    def test_an_exercise_from_before_types_reads_as_null(self):
        run = {"date": "2026-03-10", "time": None, "name": "5 km run", "kcal": 400, "estimated": True, "type": "running"}
        saved = self.records.add_many("exercise", [run])[0]
        document = self.records.read()
        for field in ("type", "minutes", "distance", "distance_unit"):
            del document["exercise"][0][field]
        self.assertEqual(views.day(document, "2026-03-10")["exercise"], [{**saved, "type": None}])
        self.assertNotIn("type", document["exercise"][0])

    def test_scans_with_missing_measures(self):
        self.records.add_many("scan", [{"date": "2026-03-01", "unit": "lb", "total_mass": 180, "body_fat_pct": 24},
                                       {"date": "2026-01-01", "unit": "kg", "total_mass": 82.1, "fat_mass": 20},
                                       {"date": "2026-03-05", "body_fat_pct": 23.5}])
        body = self.get("scans")
        self.assertEqual((body["unit"], [(s["id"], s["saved_unit"], s["total_mass"]) for s in body["scans"]]),
                         ("lb", [("s2", "kg", 181), ("s1", "lb", 180), ("s3", None, None)]))
        self.assertEqual(body["change"], {"from": "2026-01-01", "to": "2026-03-05", **dict.fromkeys(MEASURES)})
        self.assertIsNone(views.scans(self.records.read(), from_date="2026-04-01")["unit"])


if __name__ == "__main__":
    unittest.main()
