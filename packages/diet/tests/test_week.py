"""The answer for a range: weeks and the past 7 days over a made-up month, November 30 to December 30, 2026, and weeks
of a few records.

``month.json`` has the month: food as date, type, calories, protein, fat, carbs and fiber; exercise as date, type,
calories, minutes and kilometres; weight as date, value and unit.
"""
import json
import unittest
from pathlib import Path

from packages.diet import http, schema, views
from packages.diet.tests.test_views import Views

PROTEIN, FAT, CARBS, FIBER = range(4)   # the trackers
FOOD = ("date", "type", "kcal", "protein_g", "fat_g", "carbs_g", "fiber_g")
EXERCISE = ("date", "type", "kcal", "minutes", "distance_km")


def food(*row):
    return {**dict(zip(FOOD, row)), "name": "x", "estimated": True}


def exercise(*row):
    return {**dict(zip(EXERCISE, row)), "note": "x", "estimated": True}


def weight(day, value, unit="kg"):
    return {"date": day, "time": None, "value": value, "unit": unit}


def saved_weight(day, kg):
    return {"kind": "weight", "date": day, "time": None, "kg": kg}


def rows(part):
    return [(row["title"], row["count"], row["kcal"], row.get("pct", row.get("detail"))) for row in part["rows"]]


def of_days(part, key):
    return [day[key] for day in part["days"]]


def card(part):
    """Each day of the calories as burned, eaten and net."""
    return [(day["burned"] and day["burned"]["kcal"], day["eaten"] and day["eaten"]["kcal"], day["net"]) for day in part["days"]]


def parts(bar):
    return [(part["type"], part["kcal"]) for part in bar["parts"]]


def drawn(part):
    """Each row of a month's Breakdown: its figure, its direction, its scale and its ticks."""
    return [(row["title"], row["figure"], row["up"], row["low"], row["high"], list(zip((tick["value"] for tick in row["ticks"]), labels_of(row))))
            for row in part["rows"]]


def values(part, day):
    return [row["values"][day - 1] for row in part["rows"]]


def labels(found):
    return [(index + 1, day["label"]) for index, day in enumerate(found["days"]) if day["label"] is not None]


def labels_of(chart):
    return [tick["label"] + (f" {tick['side']}" if "side" in tick else "") for tick in chart["ticks"]]


class AMonth(Views):
    """Ranges asked on December 31, 2026, when not said otherwise."""

    def setUp(self):
        super().setUp()
        month = json.loads((Path(__file__).parent / "month.json").read_text())
        for kind, make in (("food", food), ("exercise", exercise), ("weight", weight)):
            self.records.add_many(kind, [make(*row) for row in month[kind]])
        self.records.set_name("Test user")
        self.records.set_targets("2026-11-30", {"net_kcal": -400, "protein_g": 130, "fat_g": 60, "carbs_g": 180, "fiber_g": 28})
        self.records.set_resting("2026-11-30", 1740)
        self.records.set_resting("2026-12-28", 1730)

    def span(self, kind, day="2026-12-31", today="2026-12-31"):
        return self.get(f"range/{kind}/{day}/{today}")

    def week(self, day="2026-12-21"):
        return self.span("week", day)

    def test_a_past_week(self):
        week = self.week()
        self.assertEqual(week, self.week("2026-12-27"))
        self.assertEqual({key: value for key, value in week.items() if key not in ("calories", "trackers", "food_types", "exercise")}, {
            "profile_name": "Test user", "weight_unit": "kg", "kind": "week", "length": 7, "start": "2026-12-21", "end": "2026-12-27", "today": "2026-12-31",
            "title": "Last week", "previous": "2026-12-20", "next": "2026-12-28", "empty": False, "counted": 6,
            "partial": "6 of 7 days counted: 1 without a food record.",
            "days": [{"date": f"2026-12-{day}", "state": "empty" if day == 22 else "counted", "nothing_eaten": False, "label": None} for day in range(21, 28)],
            "net": {"value": -1283, "unit": "kcal", "figure": "1283 kcal deficit", "days": 6, "detail": "6 of 7 days"},
            "weight": {"unit": "kg", "from": {"value": 82.8, "date": "2026-12-20"}, "to": {"value": 82.1, "date": "2026-12-27"},
                       "change": -0.7, "way": "down", "detail": "Dec 20 to Dec 27"},
            "weight_line": {
                "unit": "kg", "low": 81.5, "high": 82.5,
                "ticks": [{"value": 81.5, "label": "81.5"}, {"value": 82, "label": "82.0"}, {"value": 82.5, "label": "82.5"}],
                "points": [None, None, *({"value": value, "label": f"{value} kg"} for value in (82.4, 82.4, 81.9, 81.6, 82.1))]}})
        self.assertEqual(rows(week["food_types"]), [("Dinner", 6, 3784, 38), ("Lunch", 6, 3670, 36), ("Breakfast", 6, 1946, 19),
                                                    ("Snack", 4, 519, 5), ("Drink", 1, 200, 2)])
        self.assertEqual(week["food_types"]["kcal"], 10119)
        self.assertEqual(week["food_types"]["rows"][0],
                         {"type": "dinner", "title": "Dinner", "icon": "dinner", "count": 6, "kcal": 3784, "pct": 38})
        self.assertEqual(week["exercise"], {"count": 3, "kcal": 962, "rows": [
            {"type": "swimming", "title": "Swimming", "icon": "swimming", "count": 2, "kcal": 589, "detail": "60 min"},
            {"type": "running", "title": "Running", "icon": "running", "count": 1, "kcal": 373, "detail": "5 km"}]})

    def test_its_trackers(self):
        trackers = self.week()["trackers"]
        protein, goal = {**trackers[PROTEIN]}, {"goal": 130, "rule": "ge"}
        self.assertEqual(protein.pop("days")[:3], [
            {"amount": 100, **goal, "pct": 77, "met": False, "level": 0.7692, "cut": False, "detail": "100 g · 77% of 130 g"},
            {"amount": None, **goal, "pct": None, "met": None, "level": None, "cut": False, "detail": "no record"},
            {"amount": 95.8, **goal, "pct": 74, "met": False, "level": 0.7369, "cut": False, "detail": "95.8 g · 74% of 130 g"}])
        self.assertEqual(protein, {"name": "protein_g", "title": "Protein", "unit": "g", "average": 100.9, "goals": None, "high": 130,
                                   "target": {"value": 130, "rule": "ge", "label": "≥ 130 g"}})
        self.assertEqual([(one["name"], one["title"], one["unit"], one["average"], one["target"]["label"], one["high"]) for one in trackers],
                         [("protein_g", "Protein", "g", 100.9, "≥ 130 g", 130), ("fat_g", "Fat", "g", 62.5, "≤ 60 g", 70.6),
                          ("carbs_g", "Carbs", "g", 180.2, "≤ 180 g", 266.5), ("fiber_g", "Fiber", "g", 20.8, "≥ 28 g", 28)])
        fat = trackers[FAT]["days"][5]
        self.assertEqual((fat["pct"], fat["met"], fat["level"]), (118, False, 0))

    def test_its_net(self):
        net = self.week()["calories"]["net"]
        days = net.pop("days")
        self.assertEqual(net, {
            "up": "negative", "low": -700, "high": 200, "ticks": [{"value": 0, "label": "0"}, {"value": -400, "label": "400", "side": "deficit", "goal": True}],
            "headline": {"met": 2, "days": 6, "note": "2 of 6 days met"}, "notice": None, "goals": None, "sides": {"up": None, "down": "surplus"}})
        self.assertEqual(days[1], {"value": None, "figure": None, "goal": -400, "rule": "le", "met": None, "level": None, "cut": False, "detail": "no record"})
        self.assertEqual(days[4], {"value": -665, "figure": "665 kcal deficit", "goal": -400, "rule": "le", "met": True, "level": 1, "cut": False,
                                   "detail": "665 kcal deficit · goal 400 deficit"})
        self.assertEqual([day["level"] for day in days], [0.3925, None, 0, 0.05, 1, 1, 0.3975])
        self.assertEqual([day["met"] for day in days], [False, None, False, False, True, True, False])

    def test_other_net_goals(self):
        self.records.set_targets("2026-12-21", {"net_kcal": 300})
        net = self.week()["calories"]["net"]
        self.assertEqual((net["up"], net["low"], net["high"], net["ticks"][1]["label"], net["headline"]["note"]), ("positive", -700, 300, "300", "0 of 6 days met"))
        self.assertEqual([day["level"] for day in net["days"]], [0, None, 0.5967, 0, 0, 0, 0])
        for value, rule, up, note in ((0, "le", "negative", "5 of 6 days met"), (0, "ge", "positive", "1 of 6 days met"),
                                      (-400, "ge", "negative", "4 of 6 days met"), (-160, "eq", "negative", "2 of 6 days met")):
            with self.subTest(value=value, rule=rule):
                self.records.set_targets("2026-12-21", {"net_kcal": value, "net_kcal_rule": rule})
                net = self.week()["calories"]["net"]
                self.assertEqual((net["up"], net["headline"]["note"]), (up, note))
                self.assertEqual(net["ticks"], [{"value": 0, "label": "0", "goal": True}] if value == 0 else [
                    {"value": 0, "label": "0"}, {"value": value, "label": str(-value), "side": "deficit", "goal": True}])
        self.records.set_targets("2026-12-24", {"net_kcal": None})   # the last goal counts; its days are compared
        net = self.week()["calories"]["net"]
        self.assertEqual((net["ticks"][1]["value"], net["headline"]["note"], net["notice"]), (-160, "1 of 2 days met", None))
        self.assertEqual((net["days"][3]["goal"], net["days"][3]["met"], net["days"][3]["detail"]), (None, None, "20 kcal deficit"))
        self.records.set_targets("2026-12-21", {"net_kcal": None})
        net = self.week()["calories"]["net"]
        self.assertEqual((net["up"], net["ticks"], net["headline"], net["notice"], net["days"][5]["detail"]), (
            "positive", [{"value": 0, "label": "0"}], None, "No net target set. You can set one in chat.", "461 kcal deficit"))

    def test_a_net_and_its_goal_in_words(self):
        """A size and the name of its side, wherever an answer writes a net or its goal."""
        week = self.week()
        net = week["calories"]["net"]
        self.assertEqual(of_days(net, "figure"), ["157 kcal deficit", None, "179 kcal surplus", "20 kcal deficit", "665 kcal deficit",
                                                  "461 kcal deficit", "159 kcal deficit"])
        self.assertEqual([of_days(net, "detail")[at] for at in (0, 2, 4)], [
            "157 kcal deficit · goal 400 deficit", "179 kcal surplus · goal 400 deficit", "665 kcal deficit · goal 400 deficit"])
        self.assertEqual([of_days(week["calories"], "line")[at] for at in (4, 2, 1)], [
            "Eaten 1448 · Burned 2113 · 665 kcal deficit", "Eaten 1919 · Burned 1740 · 179 kcal surplus", "No record · Burned 1740 kcal"])
        for day, words in (("2026-12-25", "665 kcal deficit"), ("2026-12-23", "179 kcal surplus")):
            steps = self.get(f"day/{day}")["flow"]["steps"]
            self.assertEqual([step["figure"] for step in steps], [None] * (len(steps) - 1) + [words])
        for value, rule, up, tick, sides, goal, met in (
                (300, None, "positive", {"value": 300, "label": "300", "side": "surplus", "goal": True}, (None, "deficit"), " · goal 300 surplus", 0),
                (0, "le", "negative", {"value": 0, "label": "0", "goal": True}, ("deficit", "surplus"), " · goal no surplus", 5),
                (0, "ge", "positive", {"value": 0, "label": "0", "goal": True}, ("surplus", "deficit"), " · goal no deficit", 1),
                (None, None, "positive", {"value": 0, "label": "0"}, ("surplus", "deficit"), "", None)):
            with self.subTest(value=value, rule=rule):
                for start in ("2026-11-30", "2026-12-21"):
                    self.records.set_targets(start, {"net_kcal": value, **({"net_kcal_rule": rule} if rule else {})})
                net = self.week()["calories"]["net"]
                self.assertEqual((net["up"], net["ticks"], net["sides"]), (
                    up, [{"value": 0, "label": "0"}, tick] if value else [tick], dict(zip(("up", "down"), sides))))
                self.assertEqual([of_days(net, "detail")[at] for at in (2, 4)], [f"179 kcal surplus{goal}", f"665 kcal deficit{goal}"])
                self.assertEqual(net["headline"] and net["headline"]["met"], met)

    def test_a_side_the_scale_does_not_reach_has_no_word(self):
        self.records.set_targets("2026-12-28", {"net_kcal": None})
        self.assertEqual(self.week("2026-12-28")["calories"]["net"]["sides"], {"up": None, "down": "deficit"})
        net = self.span("week", "2026-12-28", "2026-12-28")["calories"]["net"]   # no finished day yet
        self.assertEqual((net["low"], net["high"], net["sides"]), (-100, 100, {"up": "surplus", "down": "deficit"}))

    def test_an_open_today(self):
        self.records.add_many("food", [food("2026-12-31", "lunch", 907, 20, 10, 40, 5)])
        self.records.set_targets("2026-12-28", {"net_kcal": -390})
        last7, month = self.span("last7"), self.span("month")
        today = last7["calories"]["net"]["days"][6]
        self.assertEqual((today["figure"], today["detail"]), ("823 kcal deficit so far", "823 kcal deficit so far"))
        self.assertEqual(last7["calories"]["days"][6]["line"], "Eaten 907 · Burned 1730 · 823 kcal deficit so far")
        self.assertEqual(month["calories"]["days"][30]["line"], "Eaten 907 · Base burn 1730 · 823 kcal deficit so far")

    def goals(self, found, tracker=None):
        part = found["calories"]["net"] if tracker is None else found["trackers"][tracker]
        return part["goals"] and (part["goals"]["caption"], part["goals"]["starts"])

    def test_a_goal_that_changes_in_the_range(self):
        self.assertEqual([self.goals(self.span("month"), tracker) for tracker in (None, 0, 1, 2, 3)], [None] * 5)
        self.records.set_targets("2026-12-15", {"protein_g": 120})
        self.records.set_targets("2026-12-28", {"net_kcal": -390})
        month = self.span("month")
        net, protein = month["calories"]["net"], month["trackers"][PROTEIN]
        self.assertEqual(net["goals"], {"caption": "Goal: 400 deficit to Dec 27 · 390 deficit from Dec 28", "starts": [27]})
        self.assertEqual((labels_of(net), net["up"], net["low"], net["high"], net["headline"]["note"]), (["0", "390 deficit"], "negative", -900, 200, "11 of 28 days met"))
        self.assertEqual(protein["goals"], {"caption": "Goal: ≥ 130 g to Dec 14 · ≥ 120 g from Dec 15", "starts": [14]})
        self.assertEqual((protein["target"]["label"], protein["days"][22]["detail"]), ("≥ 120 g", "95.8 g · 80% of 120 g"))
        self.assertIsNone(self.goals(month, 1))
        self.assertIsNone(self.goals(self.week()))   # one goal on all of its days
        for drawn_only in ("goals", "sides"):
            self.assertNotIn(drawn_only, str(views.without_app_fields(month)))
        self.records.set_targets("2026-12-25", {"net_kcal": 300})
        net = self.span("last7")["calories"]["net"]
        self.assertEqual(net["goals"], {"caption": "Goal: 300 surplus to Dec 27 · 390 deficit from Dec 28", "starts": [3]})
        self.assertEqual((net["sides"], of_days(net, "detail")[0], of_days(net, "detail")[3]), (
            {"up": None, "down": "surplus"}, "665 kcal deficit · goal 300 surplus", "549 kcal deficit · goal 390 deficit"))
        self.assertEqual((self.span("last7")["net"]["figure"], self.span("last7")["title"]), ("3514 kcal deficit", "Past 7 days"))
        self.assertEqual((net["up"], net["low"], net["high"], labels_of(net), net["headline"]["note"]), ("negative", -900, 300, ["0", "390 deficit"], "3 of 6 days met"))
        self.assertEqual(of_days(net, "level"), [0, 0, 0, 1, 1, 1, None])
        self.records.set_targets("2026-12-26", {"net_kcal": None})
        self.assertEqual(self.goals(self.span("last7")), ("Goal: 300 surplus to Dec 25 · none Dec 26 to Dec 27 · 390 deficit from Dec 28", [1, 3]))
        self.records.set_targets("2026-12-27", {"net_kcal": 300})
        self.assertEqual(self.goals(self.span("last7")), ("Goal: Dec 25 300 surplus · Dec 26 none · Dec 27 300 surplus · Dec 28 390 deficit", [1, 2, 3]))

    def test_many_goals_and_days_without_one(self):
        self.records.set_targets("2026-12-10", {"net_kcal": -450})
        self.records.set_targets("2026-12-11", {"net_kcal": -390})
        self.assertEqual(self.goals(self.span("month")), ("Goal: 400 deficit to Dec 9 · 450 deficit on Dec 10 · 390 deficit from Dec 11", [9, 10]))
        self.records.delete_targets("2026-12-11", ["net_kcal"])
        self.records.set_targets("2026-12-05", {"net_kcal": -390})
        self.records.set_targets("2026-12-18", {"net_kcal": None})
        net = self.span("month")["calories"]["net"]
        self.assertEqual(net["goals"], {"caption": "Goal: Dec 1 400 deficit · Dec 5 390 deficit · Dec 10 450 deficit · Dec 18 none", "starts": [4, 9, 17]})
        self.assertEqual((labels_of(net), net["low"], net["high"], net["headline"]["note"]), (["0", "450 deficit"], -900, 200, "4 of 16 days met"))
        self.assertEqual([at + 1 for at, met in enumerate(of_days(net, "met")) if met], [1, 6, 8, 17])
        for day in ("2026-11-30", "2026-12-05", "2026-12-18"):
            self.records.delete_targets(day, ["net_kcal"])
        self.records.set_targets("2026-12-10", {"net_kcal": -400})
        self.assertEqual(self.goals(self.span("month")), ("Goal: none to Dec 9 · 400 deficit from Dec 10", [9]))
        self.records.set_resting("2026-11-30", None)
        self.records.set_resting("2026-12-28", None)
        self.assertEqual(self.goals(self.span("month")), None)   # there is no chart of the net

    def test_the_rule_of_a_goal_changes(self):
        for value, caption in ((0, "Goal: no surplus to Dec 23 · no deficit from Dec 24"), (-400, "Goal: at least 400 deficit to Dec 23 · at most 400 deficit from Dec 24")):
            self.records.set_targets("2026-11-30", {"net_kcal": value, "net_kcal_rule": "le"})
            self.records.set_targets("2026-12-24", {"net_kcal": value, "net_kcal_rule": "ge"})
            net = self.week()["calories"]["net"]
            self.assertEqual(net["goals"], {"caption": caption, "starts": [3]})
        self.assertEqual((net["up"], net["headline"]["note"], of_days(net, "level")), ("negative", "2 of 6 days met", [0.3925, None, 0, 0.95, 0, 0, 0.6025]))
        self.records.set_targets("2026-12-24", {"net_kcal": -300, "net_kcal_rule": "eq", "fiber_g": 25.5, "fiber_g_rule": "eq"})
        week = self.week()
        self.assertEqual((self.goals(week), self.goals(week, 3)), (("Goal: 400 deficit to Dec 23 · exactly 300 deficit from Dec 24", [3]),
                                                                   ("Goal: ≥ 28 g to Dec 23 · = 25.5 g from Dec 24", [3])))

    def test_a_target_that_starts_after_today_is_not_used(self):
        for name in ("net_kcal", "protein_g"):
            self.records.delete_targets("2026-11-30", [name])
        self.records.set_targets("2026-12-25", {"net_kcal": -400, "protein_g": 130})
        week = self.span("week", "2026-12-23", "2026-12-23")
        net, protein = week["calories"]["net"], week["trackers"][PROTEIN]
        self.assertEqual((net["up"], net["ticks"], net["notice"], of_days(net, "goal")), (
            "positive", [{"value": 0, "label": "0"}], "No net target set. You can set one in chat.", [None] * 7))
        self.assertEqual((protein["target"], of_days(protein, "goal")), (None, [None] * 7))
        self.records.set_targets("2026-12-22", {"net_kcal": 300})   # the later one still waits
        net = self.span("week", "2026-12-23", "2026-12-23")["calories"]["net"]
        self.assertEqual((net["up"], net["ticks"][1]["label"], of_days(net, "goal")), ("positive", "300", [None] + [300] * 6))
        self.assertEqual(self.span("week", "2026-12-23", "2026-12-25")["calories"]["net"]["up"], "negative")

    def test_a_far_day_is_cut(self):
        self.records.add_many("food", [food("2026-12-24", "sweets", 5610, 400, 0, 0, 0)])
        week = self.week()
        net = week["calories"]["net"]
        self.assertEqual((net["low"], net["high"], [day["cut"] for day in net["days"]], net["days"][3]["value"]),
                         (-700, 1200, [False] * 3 + [True] + [False] * 3, 5590))
        protein = week["trackers"][PROTEIN]
        self.assertEqual((protein["high"], [day["cut"] for day in protein["days"]]), (260, [False] * 3 + [True] + [False] * 3))

    def test_its_calories(self):
        calories = self.week()["calories"]
        base = {"type": "base", "title": "Base burn", "icon": "base", "kcal": 1740, "detail": "Base burn, 1740 kcal"}
        self.assertEqual(calories["days"][:2], [
            {"date": "2026-12-21", "state": "counted", "net": -157, "note": None,
             "burned": {"kcal": 2009, "parts": [
                 base, {"type": "swimming", "title": "Swimming", "icon": "swimming", "kcal": 269, "detail": "Swimming, 269 kcal"}]},
             "eaten": {"kcal": 1852, "parts": [
                 {"type": "breakfast", "title": "Breakfast", "icon": "breakfast", "kcal": 251, "detail": "Breakfast, 251 kcal"},
                 {"type": "lunch", "title": "Lunch", "icon": "lunch", "kcal": 731, "detail": "Lunch, 731 kcal"},
                 {"type": "dinner", "title": "Dinner", "icon": "dinner", "kcal": 761, "detail": "Dinner, 761 kcal"},
                 {"type": "snack", "title": "Snack", "icon": "snack", "kcal": 109, "detail": "Snack, 109 kcal"}]},
             "line": "Eaten 1852 · Burned 2009 · 157 kcal deficit"},
            {"date": "2026-12-22", "state": "empty", "net": None, "note": "no record",
             "burned": {"kcal": 1740, "parts": [base]}, "eaten": None, "line": "No record · Burned 1740 kcal"}])
        self.assertEqual(card(calories)[2:], [(1740, 1919, 179), (1740, 1720, -20), (2113, 1448, -665), (2060, 1599, -461), (1740, 1581, -159)])
        self.assertEqual(calories["days"][2]["line"], "Eaten 1919 · Burned 1740 · 179 kcal surplus")
        self.assertEqual(parts(calories["days"][3]["eaten"]), [("breakfast", 370), ("lunch", 551), ("dinner", 599), ("drink", 200)])
        del calories["days"], calories["net"]
        self.assertEqual(calories, {"average": 1687, "high": 2113, "rows": None})

    def test_each_day_is_as_day_shows_it(self):
        for monday in ("2026-12-14", "2026-12-21"):
            week = self.week(monday)
            for index, day in enumerate(week["calories"]["days"]):
                shown = self.get(f"day/{day['date']}")
                self.assertEqual((day["burned"]["kcal"], day["net"]), (shown["energy"]["burned"], shown["energy"]["net"]))
                for bar in (day["burned"], day["eaten"]):
                    if bar:
                        self.assertEqual(sum(part["kcal"] for part in bar["parts"]), bar["kcal"])
                if day["eaten"]:
                    self.assertEqual(day["eaten"]["kcal"], shown["totals"]["kcal_eaten"])
                    self.assertEqual([(t["days"][index]["amount"], t["days"][index]["goal"]) for t in week["trackers"]],
                                     [(row["eaten"], row["target"]) for row in shown["targets"][1:]])

    def test_the_calories_of_a_day_that_met_its_net(self):
        day = self.get("day/2026-12-25")
        row = day["targets"][0]
        self.assertEqual((row["target"], row["budget"], row["pct"], row["over"], row["met"], row["level"]), (1340, 1713, 85, 0, True, 1))
        self.assertEqual((day["energy"]["net_target"], day["energy"]["net_rule"], day["energy"]["net_met"]), (-400, "le", True))

    def test_this_week_and_the_past_7_days(self):
        week, last7 = self.week("2026-12-28"), self.span("last7")
        for found, expected in ((week, ("This week", "2026-12-28", "2027-01-03", "2026-12-27", None, 3)),
                                (last7, ("Past 7 days", "2026-12-25", "2026-12-31", "2026-12-24", None, 6))):
            self.assertEqual(tuple(found[key] for key in ("title", "start", "end", "previous", "next", "counted")), expected)
            self.assertEqual(found["weight"]["to"]["value"], 81.2)
        self.assertEqual(of_days(week, "state"), ["counted"] * 3 + ["today"] + ["future"] * 3)
        self.assertEqual(of_days(last7, "state"), ["counted"] * 6 + ["today"])
        self.assertEqual(week["partial"], "3 of 7 days counted: today is still open, 3 to come.")
        self.assertEqual(last7["partial"], "6 of 7 days counted: today is still open.")
        self.assertEqual([(found["net"]["value"], found["calories"]["average"]) for found in (week, last7)], [(-2229, 1345), (-3514, 1444)])
        self.assertEqual([tracker["average"] for tracker in last7["trackers"]], [88.9, 53.9, 150.8, 18.6])
        self.assertEqual(of_days(week["calories"], "line")[3:], ["No record so far · Burned 1730 kcal"] + [None] * 3)
        self.assertEqual(of_days(week["trackers"][FAT], "detail")[3:], ["no record so far"] + [None] * 3)
        self.assertEqual(of_days(week["trackers"][FAT], "goal"), [60] * 7)
        net = week["calories"]["net"]
        self.assertEqual((of_days(net, "goal"), of_days(net, "detail")[3:]), ([-400] * 7, ["no record so far"] + [None] * 3))
        self.records.add_many("food", [food("2026-12-31", "lunch", 1274, 62.5, 0, 0, 0)])   # today is not compared yet
        week = self.week("2026-12-28")
        today, protein = week["calories"]["net"]["days"][3], week["trackers"][PROTEIN]["days"][3]
        self.assertEqual(today, {"value": -456, "figure": "456 kcal deficit so far", "goal": -400, "rule": "le", "met": None, "level": None, "cut": False, "detail": "456 kcal deficit so far"})
        self.assertEqual((protein["met"], protein["level"], protein["detail"]), (None, 0.4808, "62.5 g so far · 48% of 130 g"))
        self.assertEqual(week["calories"]["net"]["headline"], net["headline"])
        self.assertEqual(of_days(week["calories"], "note"), [None] * 7)
        self.assertEqual((self.span("last7", "2026-12-24")["title"], self.span("last7", "2026-12-18")["end"]), (None, "2026-12-24"))

    def test_exercise_on_a_day_without_a_food_record(self):
        self.records.add_many("exercise", [exercise("2026-12-22", "swimming", 300, 30, None), exercise("2026-12-31", "walking", 120, 30, None)])
        for index, found, line, words in ((1, self.week(), "No food record · Burned 2040 kcal", "no food record"),
                                          (6, self.span("last7"), "No food record so far · Burned 1850 kcal", "no food record so far")):
            self.assertEqual((of_days(found["calories"], "line")[index], of_days(found["trackers"][FAT], "detail")[index]), (line, words))
        week = self.week()
        self.assertEqual((of_days(week["calories"], "note")[1], week["partial"], week["counted"]),
                         ("no record", "6 of 7 days counted: 1 without a food record.", 6))
        self.assertEqual((week["exercise"]["count"], week["exercise"]["kcal"], week["net"]["value"]), (4, 1262, -1283))

    def test_pounds(self):
        self.records.set_weight_unit("lb")
        for kind, day, change, ticks in (("week", "2026-12-27", -1.5, ["179.0", "180.0", "181.0", "182.0"]),
                                         ("last7", "2026-12-31", -2.7, ["179.0", "179.5", "180.0", "180.5", "181.0"]),
                                         ("month", "2026-12-31", -5.7, ["178.0", "180.0", "182.0", "184.0"])):
            with self.subTest(kind):
                found = self.span(kind, day)
                points = [point and (point["value"], point["label"]) for point in found["weight_line"]["points"]]
                shown = [self.get(f"day/{one['date']}")["weight"] for one in found["days"]]
                self.assertEqual(points, [one and (one["value"], f"{one['value']} lb") for one in shown])
                self.assertEqual((found["weight"]["unit"], found["weight_line"]["unit"], found["weight"]["change"]), ("lb", "lb", change))
                self.assertEqual([tick["label"] for tick in found["weight_line"]["ticks"]], ticks)

    def test_a_month(self):
        past, month = self.span("past-month"), self.span("month")
        self.assertEqual((past.pop("kind"), past.pop("title"), month.pop("kind"), month.pop("title")),
                         ("past-month", "Past month", "month", "This month"))
        self.assertEqual((labels(month), labels(past)), ([(1, "1"), (8, "8"), (15, "15"), (22, "22"), (29, "29")],
                                                         [(1, "Dec 1"), (8, "8"), (15, "15"), (22, "22"), (29, "29")]))
        for day in (*past["days"], *month["days"]):
            del day["label"]
        self.assertEqual(past, month)
        self.assertEqual((month["length"], len(month["days"]), month["previous"], month["next"]), (31, 31, "2026-11-30", None))
        self.assertEqual(month["partial"], "28 of 31 days counted: 2 without a food record, today is still open.")
        self.assertEqual(month["net"], {"value": -8127, "unit": "kcal", "figure": "8127 kcal deficit", "days": 28, "detail": "28 of 31 days"})
        self.assertEqual(month["weight"], {"unit": "kg", "from": {"value": 83.8, "date": "2026-11-30"}, "to": {"value": 81.2, "date": "2026-12-30"},
                                           "change": -2.6, "way": "down", "detail": "Nov 30 to Dec 30"})
        net = month["calories"]["net"]
        self.assertEqual((net["up"], net["low"], net["high"], net["headline"]["note"]), ("negative", -900, 200, "11 of 28 days met"))
        self.assertEqual([(one["average"], one["high"], one["target"]["label"]) for one in month["trackers"]],
                         [(96.9, 130, "≥ 130 g"), (60.6, 77.5, "≤ 60 g"), (181.3, 266.5, "≤ 180 g"), (19.9, 29.7, "≥ 28 g")])
        self.assertEqual([self.span("month", day)["title"] for day in ("2026-11-30", "2026-10-31")], ["Last month", None])
        self.assertTrue(self.span("month", "2026-10-10")["empty"])

    def test_the_rows_and_words_of_a_month(self):
        calories = self.span("month")["calories"]
        self.assertEqual(drawn(calories), [("Eaten", "1658 kcal a day", "positive", 0, 2000, [(2000, "2000")]),
                                           ("Exercise", "5873 kcal", "positive", 0, 500, [(500, "500")]),
                                           ("Net", "8127 kcal deficit", "negative", -900, 200, [(0, "0"), (-900, "900 deficit")])])
        self.assertEqual([row["name"] for row in calories["rows"]], ["eaten", "exercise", "net"])
        self.assertEqual([values(calories, day) for day in (1, 3, 22)], [[1681, 387, -446], [1786, None, 46], [None] * 3])
        self.assertEqual([of_days(calories, "line")[day - 1] for day in (23, 25, 22, 31)], [
            "Eaten 1919 · Base burn 1740 · 179 kcal surplus", "Eaten 1448 · Exercise 373 · Base burn 1740 · 665 kcal deficit",
            "No record", "No record so far"])
        self.records.add_many("exercise", [exercise("2026-12-22", "swimming", 300, 30, None)])
        self.records.add_many("food", [food("2026-12-31", "lunch", 330, 20, 10, 40, 5)])
        calories = self.span("month")["calories"]   # the net of an open today is not in the scale
        self.assertEqual((values(calories, 31), drawn(calories)[2][2:5]), ([330, None, -1400], ("negative", -900, 200)))
        self.assertEqual([of_days(calories, "line")[day - 1] for day in (22, 31)],
                         ["No food record · Exercise 300 kcal", "Eaten 330 · Base burn 1730 · 1400 kcal deficit so far"])
        self.records.set_targets("2026-11-30", {"net_kcal": 300})
        calories = self.span("month")["calories"]
        self.assertEqual(drawn(calories)[2], ("Net", "8127 kcal deficit", "positive", -900, 300, [(0, "0"), (-900, "900 deficit")]))

    def test_a_day_on_which_nothing_was_eaten(self):
        before = self.span("week", "2026-12-07")
        self.assertEqual((before["net"]["value"], before["calories"]["net"]["headline"]["note"]), (-1542, "2 of 6 days met"))
        self.records.set_nothing_eaten("2026-12-11", "2026-12-31", True)
        month = self.span("month")
        self.assertEqual((month["net"]["value"], month["net"]["figure"], month["net"]["detail"], month["calories"]["average"]),
                         (-9867, "9867 kcal deficit", "29 of 31 days", 1601))
        self.assertEqual(month["partial"], "29 of 31 days counted: 1 without a food record, today is still open.")
        net = month["calories"]["net"]
        self.assertEqual((net["headline"]["note"], net["low"], net["high"]), ("12 of 29 days met", -1200, 200))
        self.assertEqual(net["days"][10], {"value": -1740, "figure": "1740 kcal deficit", "goal": -400, "rule": "le", "met": True, "level": 1, "cut": True,
                                           "detail": "1740 kcal deficit · goal 400 deficit"})
        self.assertEqual([one["average"] for one in month["trackers"]], [93.6, 58.5, 175.1, 19.2])
        self.assertEqual([(one["days"][10]["amount"], one["days"][10]["level"]) for one in month["trackers"]], [(0, 0), (0, 1), (0, 1), (0, 0)])
        self.assertEqual(month["trackers"][PROTEIN]["days"][10]["detail"], "0 g · 0% of 130 g")
        self.assertEqual((values(month["calories"], 11), month["calories"]["days"][10]["line"]),
                         ([0, None, -1740], "Eaten 0 · Base burn 1740 · 1740 kcal deficit"))
        self.assertEqual([one["date"] for one in month["days"] if one["nothing_eaten"]], ["2026-12-11"])
        week = self.span("week", "2026-12-07")
        self.assertEqual((week["net"]["value"], week["net"]["figure"], week["net"]["detail"], week["partial"], week["calories"]["average"]),
                         (-3282, "3282 kcal deficit", "7 of 7 days", None, 1479))
        self.assertEqual(week["calories"]["net"]["headline"]["note"], "3 of 7 days met")
        day = week["calories"]["days"][4]
        self.assertEqual((day["eaten"], day["note"], day["line"], day["state"]),
                         ({"kcal": 0, "parts": []}, "0 kcal", "Eaten 0 · Burned 1740 · 1740 kcal deficit", "counted"))
        self.assertEqual(week["food_types"], before["food_types"])
        period = self.get("period/2026-12-13/7")
        self.assertEqual((period["days_with_records"], period["averages"]["kcal_eaten"], period["per_day"][4]["energy"]["net"]), (7, 1479, -1740))
        self.assertTrue(period["per_day"][4]["nothing_eaten"])

    def test_today_marked_as_nothing_eaten(self):
        self.records.set_nothing_eaten("2026-12-31", "2026-12-31", True)
        week = self.week("2026-12-31")
        self.assertEqual((week["counted"], week["net"]["value"], week["days"][3]), (3, -2229, {
            "date": "2026-12-31", "state": "today", "nothing_eaten": True, "label": None}))
        self.assertEqual((week["calories"]["days"][3]["line"], week["calories"]["net"]["days"][3]["met"], week["trackers"][FAT]["days"][3]["detail"]),
                         ("Eaten 0 · Burned 1730 · 1730 kcal deficit so far", None, "0 g so far · 0% of 60 g"))

    def test_the_day_on_which_nothing_was_eaten(self):
        before = self.get("day/2026-12-11")
        self.assertEqual((before["has_records"], before["nothing_eaten"], before["eaten_known"], before["energy"]["net"]), (False, False, False, None))
        self.assertEqual({row["level"] for row in before["targets"]}, {None})
        self.records.set_nothing_eaten("2026-12-11", "2026-12-31", True)
        day = self.get("day/2026-12-11")
        self.assertEqual((day["has_records"], day["nothing_eaten"], day["eaten_known"], day["energy"]["net"], day["energy"]["net_met"]),
                         (True, True, True, -1740, True))
        self.assertEqual([(row["eaten"], row["pct"], row["met"], row["level"]) for row in day["targets"]],
                         [(0, 0, True, 1), (0, 0, False, 0), (0, 0, True, 1), (0, 0, True, 1), (0, 0, False, 0)])
        self.assertEqual(day["calories"], {"whole": "budget", "total": 1340, "slices": [{"name": "left", "kcal": 1340, "pct": 100}]})
        self.assertEqual([(step["kind"], step["title"], step["kcal"], step["from"], step["to"], step["figure"]) for step in day["flow"]["steps"]], [
            ("base", "Base burn", -1740, 0, -1740, None), ("nothing", "Nothing eaten", 0, -1740, -1740, None),
            ("net", "Net", -1740, 0, -1740, "1740 kcal deficit")])
        self.assertEqual((day["flow"]["low"], day["flow"]["high"], day["split"]), (-1740, 0, None))

    def test_a_month_that_runs(self):
        month = self.span("month", "2026-12-20", "2026-12-20")
        self.assertEqual((month["title"], month["counted"], month["net"]["value"], month["weight"]["change"]), ("This month", 18, -4159, -1))
        self.assertEqual(month["partial"], "18 of 31 days counted: 1 without a food record, today is still open, 11 to come.")
        calories = month["calories"]
        self.assertEqual(of_days(calories, "line")[19:], ["Eaten 1673 · Exercise 389 · Base burn 1740 · 456 kcal deficit so far"] + [None] * 11)
        self.assertEqual(calories["net"]["headline"]["note"], "5 of 18 days met")
        self.assertEqual([values(calories, day) for day in (20, 21)], [[1673, 389, -456], [None] * 3])

    def test_a_past_month_over_two_months(self):
        past = self.span("past-month", "2027-01-05", "2027-01-05")
        self.assertEqual([past[key] for key in ("start", "end", "length", "previous", "next", "counted")],
                         ["2026-12-06", "2027-01-05", 31, "2026-12-05", None, 23])
        before = self.span("past-month", past["previous"], "2027-01-05")
        self.assertEqual([before[key] for key in ("start", "end", "title", "next")], ["2026-11-06", "2026-12-05", None, "2026-12-06"])
        for day, today, expected in (("2027-01-15", "2027-01-15", ["Dec 16", "23", "30", "Jan 6", "13"]),
                                     ("2027-01-02", "2027-01-02", ["Dec 3", "10", "17", "24", "31"]),
                                     ("2027-02-10", "2027-03-30", ["Jan 31", "Feb 7", "14", "21", "28"])):
            with self.subTest(day=day, today=today):
                self.assertEqual(labels(self.span("past-month", day, today)), list(zip((1, 8, 15, 22, 29), expected)))

    def test_what_the_chat_gets_of_a_month(self):
        shown = views.without_app_fields(self.span("month"))["calories"]
        self.assertEqual(sorted(shown), ["average", "days", "net"])
        self.assertEqual(shown["days"][24], {"date": "2026-12-25", "state": "counted", "net": -665, "note": None,
                                             "line": "Eaten 1448 · Exercise 373 · Base burn 1740 · 665 kcal deficit"})
        self.assertIn("burned", views.without_app_fields(self.week())["calories"]["days"][4])

    def test_a_week_without_records(self):
        week = self.week("2026-11-23")
        self.assertEqual((week["empty"], week["previous"], week["next"], week["partial"]),
                         (True, "2026-11-22", "2026-11-30", "No day counted yet: 7 without a food record."))
        self.assertEqual(week["weight"], {"unit": "kg", "from": None, "to": None, "change": None, "way": None, "detail": "No weigh-in"})
        self.assertEqual(week["net"], {"value": None, "unit": "kcal", "figure": None, "days": 0, "detail": "—"})
        self.assertEqual((week["calories"], week["weight_line"], week["trackers"], week["food_types"], week["exercise"]),
                         (None, None, [], {"kcal": 0, "rows": []}, {"count": 0, "kcal": 0, "rows": []}))

    def test_numbers_that_change_inside_the_week(self):
        before = self.week()
        self.records.set_targets("2026-12-24", {"protein_g": 120, "fiber_g": None})
        self.records.set_resting("2026-12-26", 1900)
        week = self.week()
        self.assertEqual(of_days(week["trackers"][PROTEIN], "goal"), [130] * 3 + [120] * 4)
        self.assertEqual(of_days(week["trackers"][FIBER], "goal"), [28] * 3 + [None] * 4)
        self.assertEqual(of_days(week["calories"], "net"), [-157, None, 179, -20, -665, -621, -319])
        self.assertEqual(week["calories"]["average"], 1687)
        for key in ("weight", "food_types", "exercise"):
            self.assertEqual(week[key], before[key])

    def test_alcohol_sweets_and_other(self):
        self.records.add_many("food", [food("2026-12-27", "alcohol", 150, 2, 0, 13, 0), food("2026-12-27", "sweets", 320, 4, 14, 45, 0)])
        self.records.add_many("exercise", [exercise("2026-12-24", "other", 350, 60, None)])
        week = self.week()
        calories = week["calories"]
        self.assertEqual((week["net"]["value"], calories["average"]), (-1163, 1765))
        self.assertEqual(parts(calories["days"][6]["eaten"]),
                         [("breakfast", 363), ("lunch", 538), ("dinner", 680), ("sweets", 320), ("alcohol", 150)])
        self.assertEqual(parts(calories["days"][3]["burned"]), [("base", 1740), ("other", 350)])
        self.assertEqual([(title, kcal, pct) for title, _, kcal, pct in rows(week["food_types"])], [
            ("Dinner", 3784, 36), ("Lunch", 3670, 35), ("Breakfast", 1946, 18), ("Snack", 519, 5), ("Sweets", 320, 3),
            ("Drink", 200, 2), ("Alcohol", 150, 1)])
        self.assertEqual(rows(week["exercise"]), [("Swimming", 2, 589, "60 min"), ("Running", 1, 373, "5 km"), ("Other", 1, 350, "60 min")])
        self.assertEqual((week["exercise"]["count"], week["exercise"]["kcal"]), (4, 1312))


class FewRecords(Views):
    """Weeks asked on Wednesday, March 11, 2026, when not said otherwise."""

    def week(self, day="2026-03-11", today="2026-03-11"):
        return self.get(f"range/week/{day}/{today}")

    def eat(self, day, kcal, *grams, type_="lunch"):
        self.records.add_many("food", [food(f"2026-03-{day}", type_, kcal, *(grams or (0, 0, 0, 0)))])

    def test_the_first_day(self):
        self.records.add_many("weight", [weight("2026-03-11", 80)])
        week = self.week()
        self.assertEqual(week["weight"], {"unit": "kg", "from": None, "to": {"value": 80, "date": "2026-03-11"}, "change": None, "way": None,
                                          "detail": "Mar 11, first weigh-in"})
        self.assertEqual([tick["label"] for tick in week["weight_line"]["ticks"]], ["79.5", "80.0", "80.5"])
        self.assertEqual((week["net"], week["empty"]), ({"value": None, "unit": "kcal", "figure": None, "days": 0, "detail": "No finished day yet"}, False))
        self.assertEqual((week["calories"], week["trackers"], week["food_types"]["rows"], week["exercise"]["rows"]), (None, [], [], []))

        self.eat("11", 450, 30, 15, 45, 4)
        week = self.week()
        self.assertEqual([tracker["days"][2]["detail"] for tracker in week["trackers"]], [f"{amount} g so far" for amount in (30, 15, 45, 4)])
        self.assertEqual([tracker["average"] for tracker in week["trackers"]], [None] * 4)
        self.assertEqual((card(week["calories"])[2], week["calories"]["average"], week["calories"]["high"]),
                         ((None, 450, None), None, 450))
        self.assertEqual(of_days(week["calories"], "line")[:3], ["No record", "No record", "Eaten 450 kcal so far"])
        self.assertEqual((week["counted"], week["food_types"]["rows"]), (0, []))
        self.assertEqual(week["partial"], "No day counted yet: 2 without a food record, today is still open, 4 to come.")
        self.records.set_resting("2026-03-11", 1700)
        self.assertEqual(of_days(self.week()["calories"], "line")[2], "Eaten 450 · Burned 1700 · 1250 kcal deficit so far")

    def test_zero_is_an_amount(self):
        self.eat("10", 0, type_="drink")
        week = self.week()
        self.assertEqual([(t["average"], t["high"], t["days"][0]["detail"], t["days"][1]["detail"]) for t in week["trackers"]],
                         [(0, 1, "no record", "0 g")] * 4)
        self.assertEqual((week["counted"], week["calories"]["average"], week["calories"]["high"]), (1, 0, 1))
        self.assertEqual((week["calories"]["days"][1]["eaten"]["kcal"], parts(week["calories"]["days"][1]["eaten"])), (0, [("drink", 0)]))
        self.assertEqual(rows(week["food_types"]), [("Drink", 1, 0, None)])
        self.assertEqual(week["net"], {"value": None, "unit": "kcal", "figure": None, "days": 0, "detail": "No base burn on the counted days"})
        self.assertEqual(week["calories"]["net"], {"up": None, "low": None, "high": None, "ticks": [], "sides": None, "headline": None, "goals": None,
                                                   "notice": "No base burn set. You can set it in chat.", "days": None})
        self.records.set_resting("2026-03-10", 1700)
        self.assertEqual(self.week()["net"], {"value": -1700, "unit": "kcal", "figure": "1700 kcal deficit", "days": 1, "detail": "1 of 7 days"})

    def test_a_base_burn_that_starts_after_the_first_food(self):
        self.eat("02", 1500)
        self.eat("04", 1700)
        self.records.set_resting("2026-03-04", 1700)
        week = self.week("2026-03-02")
        self.assertEqual((week["counted"], week["net"]), (2, {"value": 0, "unit": "kcal", "figure": "0 kcal", "days": 1, "detail": "1 of 7 days"}))
        self.assertEqual(of_days(week["calories"]["net"], "detail")[:3], ["no base burn, so no net", "no record", "0 kcal"])
        self.assertIn(" · Net 0 kcal", of_days(week["calories"], "line")[2])
        self.assertEqual(of_days(week["calories"], "line")[:3], ["Eaten 1500 kcal", "No record", "Eaten 1700 · Burned 1700 · Net 0 kcal"])

    def test_on_monday_and_on_sunday(self):
        self.eat("09", 500)
        monday = self.week("2026-03-09", "2026-03-09")
        self.assertEqual((monday["counted"], monday["partial"], monday["food_types"]["rows"], len(monday["trackers"])),
                         (0, "No day counted yet: today is still open, 6 to come.", [], 4))
        for day in range(10, 15):
            self.eat(str(day), 500)
        sunday = self.week("2026-03-09", "2026-03-15")
        self.assertEqual((sunday["counted"], sunday["partial"]), (6, "6 of 7 days counted: today is still open."))
        self.eat("15", 500)
        self.assertEqual((self.week("2026-03-09", "2026-03-16")["counted"], self.week("2026-03-09", "2026-03-16")["partial"]), (7, None))

    def test_shares_add_up_and_equals_keep_the_order_of_the_types(self):
        for type_ in ("drink", "dinner", "breakfast"):
            self.eat("10", 100, type_=type_)
        self.assertEqual(rows(self.week()["food_types"]), [("Breakfast", 1, 100, 34), ("Dinner", 1, 100, 33), ("Drink", 1, 100, 33)])

    def test_exercise_that_not_all_state(self):
        self.records.add_many("exercise", [
            exercise("2026-03-09", "running", 300, 30, 5), exercise("2026-03-10", "running", 300, 25, None),
            exercise("2026-03-10", "strength", 200, None, None)])
        week = self.week()
        self.assertEqual(rows(week["exercise"]), [("Running", 2, 600, "5 km in 1 of 2 · 55 min"), ("Strength", 1, 200, "")])
        self.assertEqual((week["empty"], week["trackers"]), (False, []))
        # Without a base burn there is no burned bar; with one, exercise is a part of it.
        self.assertEqual((card(week["calories"])[1], of_days(week["calories"], "line")[1]), ((None,) * 3, "No food record"))
        self.records.set_resting("2026-03-02", 1700)
        self.assertEqual(parts(self.week()["calories"]["days"][1]["burned"]), [("base", 1700), ("running", 300), ("strength", 200)])
        self.assertIsNone(self.week("2026-03-02")["calories"])   # base burn alone makes no card

    def test_the_weight_scale(self):
        for values, ticks in (((82.5,), ["82.0", "82.5", "83.0"]), ((82.4,), ["82.0", "82.5"]),
                              ((80, 82), ["80.0", "80.5", "81.0", "81.5", "82.0"]), ((79.9, 82.3), ["79.0", "80.0", "81.0", "82.0", "83.0"]),
                              ((83.8, 82, 81), ["81.0", "82.0", "83.0", "84.0"]), ((82, 181), ["50.0", "100.0", "150.0", "200.0"])):
            with self.subTest(values):
                document = {**schema.empty(), "weight": [saved_weight(f"2026-03-{9 + index:02}", value) for index, value in enumerate(values)]}
                self.assertEqual([tick["label"] for tick in views.date_range(document, "week", "2026-03-11", "2026-03-11")["weight_line"]["ticks"]], ticks)

    def test_the_change_of_weight(self):
        for first, last, way, detail in ((("2026-12-20", 82), ("2027-01-02", 81), "down", "Dec 20, 2026 to Jan 2"),
                                         (("2026-12-28", 81), ("2026-12-30", 82), "up", "Dec 28 to Dec 30"),
                                         (("2026-12-20", 82), ("2026-12-30", 82), "level", "Dec 20 to Dec 30")):
            with self.subTest(way):
                document = {**schema.empty(), "weight": [saved_weight(*first), saved_weight(*last)]}
                weight_ = views.date_range(document, "week", "2026-12-30", "2027-01-07")["weight"]
                self.assertEqual(weight_, {"unit": "kg", "from": {"value": first[1], "date": first[0]}, "to": {"value": last[1], "date": last[0]},
                                           "change": last[1] - first[1], "way": way, "detail": detail})

    def test_a_bad_day(self):
        for path in ("range/week/2026-02-30/2026-03-11", "range/week/2026-03-11/today", "range/year/2026-03-11/2026-03-11",
                     "range/last7/2026-03-12/2026-03-11"):
            self.assertEqual(http.handle(path.split("/"), self.home)[0], 400)


del Views   # else its name here would make unittest run it again

if __name__ == "__main__":
    unittest.main()
