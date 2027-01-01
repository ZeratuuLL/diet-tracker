"""The week's answer for a made-up month, November 30 to December 30, 2026, and for weeks of a few records.

``month.json`` has the month: food as date, type, calories, protein, fat, carbs and fiber; exercise as date, type,
calories, minutes and kilometres; weight as date, value and unit.
"""
import json
import unittest
from pathlib import Path

from packages.diet import http, schema, views
from packages.diet.tests.test_views import Views

PROTEIN, FAT, CARBS, FIBER = range(4)   # the trackers
NO_CALORIE_GOAL = "No calorie goal set. You can set one in chat."
NO_GOALS = "No goals set, so there are no percentages to show. You can set one in chat."
FOOD = ("date", "type", "kcal", "protein_g", "fat_g", "carbs_g", "fiber_g")
EXERCISE = ("date", "type", "kcal", "minutes", "distance_km")


def food(*row):
    return {**dict(zip(FOOD, row)), "name": "x", "estimated": True}


def exercise(*row):
    return {**dict(zip(EXERCISE, row)), "note": "x", "estimated": True}


def weight(day, value, unit="kg"):
    return {"date": day, "time": None, "value": value, "unit": unit}


def rows(part):
    return [(row["title"], row["count"], row["kcal"], row.get("pct", row.get("detail"))) for row in part["rows"]]


def of_days(part, key):
    return [day[key] for day in part["days"]]


def card(part):
    """Each day of the Calories card as burned, eaten, net, budget and how far over it."""
    return [(day["burned"] and day["burned"]["kcal"], day["eaten"] and day["eaten"]["kcal"], day["net"], day["budget"],
             day["goal"] and day["goal"]["over"]) for day in part["days"]]


def goals(part):
    """Each day of the Calories card against its budget: the percent and what a tap on it says."""
    return [day["goal"] and (day["goal"]["note"], day["goal"]["detail"]) for day in part["days"]]


def parts(bar):
    return [(part["type"], part["kcal"]) for part in bar["parts"]]


class Month(Views):
    def setUp(self):
        super().setUp()
        month = json.loads((Path(__file__).parent / "month.json").read_text())
        for kind, make in (("food", food), ("exercise", exercise), ("weight", weight)):
            self.records.add_many(kind, [make(*row) for row in month[kind]])
        self.records.set_targets("2026-11-30", {"kcal": 1800, "protein_g": 130, "fat_g": 60, "carbs_g": 180, "fiber_g": 28})
        self.records.set_resting("2026-11-30", 1740)
        self.records.set_resting("2026-12-28", 1730)

    def week(self, day="2026-12-21"):
        return self.get(f"week/{day}/2026-12-31")

    def test_a_past_week(self):
        week = self.week()
        self.assertEqual(week, self.week("2026-12-27"))
        self.assertEqual({key: week[key] for key in ("start", "end", "today", "title", "previous", "next", "empty", "counted",
                                                     "partial", "net", "weight", "weight_line", "no_goals")}, {
            "start": "2026-12-21", "end": "2026-12-27", "today": "2026-12-31", "title": "Last week",
            "previous": "2026-12-14", "next": "2026-12-28", "empty": False, "counted": 6,
            "partial": "6 of 7 days counted: 1 without food.",
            "net": {"value": -1283, "unit": "kcal", "days": 6, "note": "6 of 7 days"},
            "weight": {"value": 82.1, "unit": "kg", "date": "2026-12-27", "note": "82.1 kg on Dec 27",
                       "change": {"value": -0.7, "since": "2026-12-20"}},
            "weight_line": {
                "unit": "kg", "low": 81.5, "high": 82.5,
                "ticks": [{"value": 81.5, "label": "81.5"}, {"value": 82, "label": "82.0"}, {"value": 82.5, "label": "82.5"}],
                "points": [None, None, *({"value": value, "label": f"{value} kg"} for value in (82.4, 82.4, 81.9, 81.6, 82.1))]},
            "no_goals": None})
        self.assertEqual(rows(week["food_types"]), [("Dinner", 6, 3784, 38), ("Lunch", 6, 3670, 36), ("Breakfast", 6, 1946, 19),
                                                    ("Snack", 4, 519, 5), ("Drink", 1, 200, 2)])
        self.assertEqual(week["food_types"]["kcal"], 10119)
        self.assertEqual(week["food_types"]["rows"][0],
                         {"type": "dinner", "title": "Dinner", "icon": "dinner", "count": 6, "kcal": 3784, "pct": 38})
        self.assertEqual(week["exercise"], {"count": 3, "kcal": 962, "rows": [
            {"type": "swimming", "title": "Swimming", "icon": "swimming", "count": 2, "kcal": 589, "detail": "60 min"},
            {"type": "running", "title": "Running", "icon": "running", "count": 1, "kcal": 373, "detail": "5 km"}]})

    def test_its_trackers_and_days(self):
        week = self.week()
        self.assertEqual(week["days"], [{"date": f"2026-12-{day}", "state": "empty" if day == 22 else "counted"} for day in range(21, 28)])
        protein = {**week["trackers"][PROTEIN]}
        self.assertEqual(protein.pop("days")[:2], [{"amount": 100, "goal": 130, "pct": 77, "detail": "77% · 100 of 130 g"},
                                                   {"amount": None, "goal": 130, "pct": None, "detail": ""}])
        self.assertEqual(protein, {"name": "protein_g", "title": "Protein", "unit": "g", "kind": "reach", "no_goal": None,
                                   "average": 100.9, "pct": 78, "pct_note": None, "goal": 130, "goal_days": 6,
                                   "high": 130, "high_pct": 100})
        self.assertEqual([(one["name"], one["title"], one["unit"], one["kind"], one["average"], one["pct"])
                          for one in week["trackers"]],
                         [("protein_g", "Protein", "g", "reach", 100.9, 78), ("fat_g", "Fat", "g", "limit", 62.5, 104),
                          ("carbs_g", "Carbs", "g", "limit", 180.2, 100), ("fiber_g", "Fiber", "g", "reach", 20.8, 74)])

    def test_its_calories_card(self):
        calories = self.week()["calories"]
        base = {"type": "base", "title": "Base burn", "icon": "base", "kcal": 1740, "detail": "Base burn, 1740 kcal"}
        self.assertEqual(calories["days"][:2], [
            {"date": "2026-12-21", "state": "counted", "net": -157, "budget": 2069, "note": None,
             "burned": {"kcal": 2009, "parts": [
                 base, {"type": "swimming", "title": "Swimming", "icon": "swimming", "kcal": 269, "detail": "Swimming, 269 kcal"}]},
             "eaten": {"kcal": 1852, "parts": [
                 {"type": "breakfast", "title": "Breakfast", "icon": "breakfast", "kcal": 251, "detail": "Breakfast, 251 kcal"},
                 {"type": "lunch", "title": "Lunch", "icon": "lunch", "kcal": 731, "detail": "Lunch, 731 kcal"},
                 {"type": "dinner", "title": "Dinner", "icon": "dinner", "kcal": 761, "detail": "Dinner, 761 kcal"},
                 {"type": "snack", "title": "Snack", "icon": "snack", "kcal": 109, "detail": "Snack, 109 kcal"}]},
             "goal": {"pct": 90, "note": "90%", "over": 0, "detail": "1852 of 2069 kcal · 217 left",
                      "spoken": "90% of budget, 1852 of 2069 kcal, 217 left"}},
            {"date": "2026-12-22", "state": "empty", "net": None, "budget": None, "note": "no food",
             "burned": {"kcal": 1740, "parts": [base]}, "eaten": None, "goal": None}])
        self.assertEqual(card(calories)[2:], [(1740, 1919, 179, 1800, 119), (1740, 1720, -20, 1800, 0), (2113, 1448, -665, 2173, 0),
                                              (2060, 1599, -461, 2120, 0), (1740, 1581, -159, 1800, 0)])
        self.assertEqual(calories["days"][2]["goal"], {"pct": 107, "note": "107%", "over": 119, "detail": "1919 of 1800 kcal · 119 over",
                                                         "spoken": "107% of budget, 1919 of 1800 kcal, 119 over"})
        self.assertEqual([day and day[0] for day in goals(calories)], ["90%", None, "107%", "96%", "67%", "75%", "88%"])
        self.assertEqual(parts(calories["days"][3]["eaten"]), [("breakfast", 370), ("lunch", 551), ("dinner", 599), ("drink", 200)])
        del calories["days"]
        self.assertEqual(calories, {"average": 1687, "pct": 86, "goal_days": 6, "high": 2113, "high_pct": 107,
                                    "share": "86% of budget", "no_goal": None,
                                    "headline": {"met": 5, "days": 6, "note": "5 of 6 days on goal"}})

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
                    calories, *others = shown["targets"]
                    self.assertEqual((day["eaten"]["kcal"], day["budget"], day["goal"]["over"]),
                                     (calories["eaten"], calories["budget"], calories["over"]))
                    self.assertEqual([(t["days"][index]["amount"], t["days"][index]["goal"], t["days"][index]["pct"])
                                      for t in week["trackers"]],
                                     [(row["eaten"], row["budget"], row["pct"]) for row in others])

    def test_the_current_week(self):
        week = self.week("2026-12-28")
        self.assertEqual((week["title"], week["next"], week["partial"], week["net"]["value"], week["net"]["note"]),
                         ("This week", None, "3 of 7 days counted: today is still open, 3 to come.", -2229, "3 of 7 days"))
        self.assertEqual(week["weight"], {"value": 81.2, "unit": "kg", "date": "2026-12-30", "note": "now 81.2 kg",
                                          "change": {"value": -0.9, "since": "2026-12-27"}})
        self.assertEqual([tick["value"] for tick in week["weight_line"]["ticks"]], [81, 81.5, 82])
        self.assertEqual([point and point["value"] for point in week["weight_line"]["points"]], [None, 81.7, 81.2] + [None] * 4)
        calories = week["calories"]
        self.assertEqual((calories["average"], calories["pct"], calories["high"], calories["high_pct"], calories["share"],
                          calories["headline"]["note"]), (1345, 62, 2132, 100, "62% of budget", "3 of 3 days on goal"))
        self.assertEqual(card(calories), [(2003, 1454, -549, 2073, 0), (2132, 1275, -857, 2202, 0), (2129, 1306, -823, 2199, 0),
                                          (1730, None, None, None, None)] + [(None,) * 5] * 3)
        self.assertEqual(calories["days"][4], {"date": "2027-01-01", "state": "future", "net": None, "budget": None, "note": None,
                                               "burned": None, "eaten": None, "goal": None})
        self.assertIsNone(calories["days"][3]["note"])
        self.assertEqual(rows(week["food_types"]),
                         [("Lunch", 3, 1911, 47), ("Breakfast", 3, 925, 23), ("Dinner", 2, 880, 22), ("Drink", 1, 319, 8)])
        self.assertEqual(rows(week["exercise"]), [("Running", 2, 801, "10 km"), ("Swimming", 1, 273, "30 min")])
        self.assertEqual((week["exercise"]["count"], week["exercise"]["kcal"]), (3, 1074))
        self.assertEqual([day["state"] for day in week["days"]], ["counted"] * 3 + ["today"] + ["future"] * 3)
        self.assertEqual(week["trackers"][PROTEIN]["days"][4], {"amount": None, "goal": 130, "pct": None, "detail": ""})

        # What is eaten and done today is there to draw and changes nothing else.
        self.records.add_many("food", [food("2026-12-31", "snack", 2105, 1.3, 0.4, 27, 3.1)])
        self.records.add_many("exercise", [exercise("2026-12-31", "walking", 200, 45, None)])
        after = self.week("2026-12-28")
        self.assertEqual(after["trackers"][CARBS]["days"][3], {"amount": 27, "goal": 180, "pct": 15, "detail": "15% · 27 of 180 g"})
        self.assertEqual(card(after["calories"])[3], (1930, 2105, 175, 2000, 105))
        self.assertEqual(goals(after["calories"])[3], ("105%", "2105 of 2000 kcal · 105 over"))
        self.assertEqual(after["calories"].pop("high_pct"), week["calories"].pop("high_pct") + 5)
        for one in (week, after):
            for part in (one["calories"], *one["trackers"]):
                part["days"].pop(3)
        self.assertEqual(after, week)

    def test_weeks_add_up(self):
        weeks = [self.week(monday) for monday in ("2026-11-30", "2026-12-07", "2026-12-14", "2026-12-21", "2026-12-28")]
        self.assertEqual([week["weight"]["change"] for week in weeks], [
            {"value": value, "since": since} for value, since in
            ((-0.5, "2026-11-30"), (0, "2026-12-06"), (-0.5, "2026-12-13"), (-0.7, "2026-12-20"), (-0.9, "2026-12-27"))])
        first, second = weeks[:2]
        self.assertEqual((first["partial"], first["net"]["value"], first["net"]["note"], first["title"]),
                         (None, -1398, "7 of 7 days", None))
        self.assertEqual([tick["label"] for tick in first["weight_line"]["ticks"]], ["82.5", "83.0", "83.5", "84.0"])
        self.assertEqual((second["weight"]["note"], second["net"]["note"]), ("83.3 kg on Dec 13", "6 of 7 days"))
        self.assertEqual([week["calories"]["headline"]["note"] for week in weeks[:3]],
                         ["6 of 7 days on goal", "6 of 6 days on goal", "7 of 7 days on goal"])
        self.assertEqual([day["date"] for day in first["calories"]["days"] if day["goal"]["over"] == 74], ["2026-12-05"])
        self.assertEqual(second["calories"]["days"][4]["note"], "no food")

    def test_a_week_without_records(self):
        week = self.week("2026-11-23")
        self.assertEqual((week["empty"], week["previous"], week["next"], week["partial"]),
                         (True, "2026-11-16", "2026-11-30", "No day counted yet: 7 without food."))
        self.assertEqual(week["weight"], {"value": None, "unit": None, "date": None, "note": "No weigh-in", "change": None})
        self.assertIsNone(week["calories"])
        self.assertEqual((week["weight_line"], week["trackers"], week["food_types"], week["exercise"]),
                         (None, [], {"kcal": 0, "rows": []}, {"count": 0, "kcal": 0, "rows": []}))

    def test_goals_that_change_inside_the_week(self):
        before = self.week()
        self.records.set_targets("2026-12-24", {"kcal": 2000, "protein_g": 120})
        week = self.week()
        calories, protein = week["calories"], week["trackers"][PROTEIN]
        self.assertEqual((calories["average"], calories["pct"], of_days(calories, "budget")),
                         (1687, 81, [2069, None, 1800, 2000, 2373, 2320, 2000]))
        self.assertEqual((protein["pct"], of_days(protein, "pct")[0], of_days(protein, "pct")[3]), (82, 77, 97))
        self.assertEqual(of_days(protein, "goal"), [130] * 3 + [120] * 4)
        for key in ("net", "weight", "food_types", "exercise"):
            self.assertEqual(week[key], before[key])

    def test_alcohol_sweets_and_other(self):
        self.records.add_many("food", [food("2026-12-27", "alcohol", 150, 2, 0, 13, 0), food("2026-12-27", "sweets", 320, 4, 14, 45, 0)])
        self.records.add_many("exercise", [exercise("2026-12-24", "other", 350, 60, None)])
        week = self.week()
        calories = week["calories"]
        self.assertEqual((week["net"]["value"], calories["average"], calories["pct"]), (-1163, 1765, 87))
        self.assertEqual((calories["headline"]["note"], goals(calories)[6]), ("4 of 6 days on goal", ("114%", "2051 of 1800 kcal · 251 over")))
        self.assertEqual(parts(calories["days"][6]["eaten"]),
                         [("breakfast", 363), ("lunch", 538), ("dinner", 680), ("sweets", 320), ("alcohol", 150)])
        self.assertEqual(parts(calories["days"][3]["burned"]), [("base", 1740), ("other", 350)])
        self.assertEqual([(title, kcal, pct) for title, _, kcal, pct in rows(week["food_types"])], [
            ("Dinner", 3784, 36), ("Lunch", 3670, 35), ("Breakfast", 1946, 18), ("Snack", 519, 5), ("Sweets", 320, 3),
            ("Drink", 200, 2), ("Alcohol", 150, 1)])
        self.assertEqual(rows(week["exercise"]), [("Swimming", 2, 589, "60 min"), ("Running", 1, 373, "5 km"), ("Other", 1, 350, "60 min")])
        self.assertEqual((week["exercise"]["count"], week["exercise"]["kcal"]), (4, 1312))

    def test_a_goal_for_part_of_the_week(self):
        before = self.week()
        self.records.delete_targets("2026-11-30", ["protein_g", "fiber_g"])
        self.records.set_targets("2026-12-24", {"protein_g": 120})
        week = self.week()
        protein, fiber = week["trackers"][PROTEIN], week["trackers"][FIBER]
        self.assertEqual((protein["average"], protein["pct"], protein["pct_note"], protein["goal"], protein["goal_days"], protein["no_goal"]),
                         (100.9, 85, "4 days", 120, 4, None))
        self.assertEqual(of_days(protein, "pct"), [None, None, None, 97, 76, 88, 81])
        self.assertEqual((protein["days"][0]["detail"], protein["days"][1]["detail"]), ("100 g", ""))
        self.assertEqual((fiber["average"], fiber["pct"], fiber["pct_note"], fiber["goal"], fiber["goal_days"], fiber["no_goal"]),
                         (20.8, None, None, None, 0, "No goal set"))
        self.assertEqual(of_days(fiber, "goal"), [None] * 7)
        self.assertEqual(week["trackers"][FAT:FIBER], before["trackers"][FAT:FIBER])
        self.assertIsNone(week["no_goals"])

    def test_no_goal_at_all(self):
        before = self.week()
        self.records.delete_targets("2026-11-30", list(schema.TARGETS))
        week = self.week()
        self.assertEqual([tracker["average"] for tracker in week["trackers"]], [100.9, 62.5, 180.2, 20.8])
        for tracker in week["trackers"]:
            self.assertEqual((of_days(tracker, "goal"), tracker["pct"], tracker["high_pct"], tracker["no_goal"]),
                             ([None] * 7, None, 100, "No goal set"))
        self.assertEqual(week["no_goals"], NO_GOALS)
        calories = week["calories"]
        self.assertEqual({key: value for key, value in calories.items() if key != "days"}, {
            "average": 1687, "pct": None, "goal_days": 0, "high": 2113, "high_pct": 100, "share": None, "no_goal": NO_CALORIE_GOAL,
            "headline": None})
        self.assertEqual(goals(calories), [None] * 7)
        self.assertEqual(card(calories)[2], (1740, 1919, 179, None, None))

        self.records.set_targets("2026-11-30", {"kcal": 1800})   # the calorie budget is no goal of a tracker
        week = self.week()
        self.assertEqual((week["no_goals"], week["calories"]), (NO_GOALS, before["calories"]))
        for key in ("net", "weight", "weight_line", "food_types", "exercise"):
            self.assertEqual(week[key], before[key])


class FewRecords(Views):
    """Weeks asked on Wednesday, March 11, 2026, when not said otherwise."""

    def week(self, day="2026-03-11", today="2026-03-11"):
        return self.get(f"week/{day}/{today}")

    def eat(self, day, kcal, *grams, type_="lunch"):
        self.records.add_many("food", [food(f"2026-03-{day}", type_, kcal, *(grams or (0, 0, 0, 0)))])

    def test_the_first_day(self):
        self.records.add_many("weight", [weight("2026-03-11", 80)])
        week = self.week()
        self.assertEqual(week["weight"], {"value": 80, "unit": "kg", "date": "2026-03-11", "note": "first weigh-in", "change": None})
        self.assertEqual([tick["label"] for tick in week["weight_line"]["ticks"]], ["79.5", "80.0", "80.5"])
        self.assertEqual((week["net"], week["empty"]), ({"value": None, "unit": "kcal", "days": 0, "note": "No finished day with food"}, False))
        self.assertEqual((week["calories"], week["trackers"], week["food_types"]["rows"], week["exercise"]["rows"]), (None, [], [], []))

        self.eat("11", 450, 30, 15, 45, 4)
        week = self.week()
        self.assertEqual([tracker["days"][2]["detail"] for tracker in week["trackers"]], ["30 g", "15 g", "45 g", "4 g"])
        self.assertEqual([tracker["average"] for tracker in week["trackers"]], [None] * 4)
        self.assertEqual((card(week["calories"])[2], week["calories"]["average"], week["calories"]["high"]),
                         ((None, 450, None, None, None), None, 450))
        self.assertEqual((week["counted"], week["food_types"]["rows"]), (0, []))
        self.assertEqual(week["partial"], "No day counted yet: 2 without food, today is still open, 4 to come.")

        self.records.set_targets("2026-03-11", {"kcal": 400})   # only today has food: drawn, and not counted
        calories = self.week()["calories"]
        self.assertEqual(goals(calories), [None, None, ("113%", "450 of 400 kcal · 50 over")] + [None] * 4)
        self.assertEqual([calories[key] for key in ("headline", "share", "no_goal", "pct", "goal_days", "high_pct")],
                         [None, None, None, None, 0, 113])

        self.records.set_targets("2026-03-11", {"protein_g": 120})
        week = self.week()
        protein = week["trackers"][PROTEIN]
        self.assertEqual((of_days(protein, "goal"), protein["pct"], protein["pct_note"], protein["goal_days"]),
                         ([None, None] + [120] * 5, None, None, 0))
        self.assertEqual(protein["days"][2]["detail"], "25% · 30 of 120 g")
        self.assertEqual([tracker["no_goal"] for tracker in week["trackers"]], [None] + ["No goal set"] * 3)
        self.assertIsNone(week["no_goals"])

    def test_zero_is_an_amount(self):
        self.eat("10", 0, type_="drink")
        week = self.week()
        self.assertEqual([(t["average"], t["high"], t["days"][0]["detail"], t["days"][1]["detail"]) for t in week["trackers"]],
                         [(0, 1, "", "0 g")] * 4)
        self.assertEqual((week["counted"], week["calories"]["average"], week["calories"]["high"]), (1, 0, 1))
        self.assertEqual((week["calories"]["days"][1]["eaten"]["kcal"], parts(week["calories"]["days"][1]["eaten"])), (0, [("drink", 0)]))
        self.assertEqual(rows(week["food_types"]), [("Drink", 1, 0, None)])
        self.assertEqual(week["net"], {"value": None, "unit": "kcal", "days": 0, "note": "No base burn on days with food"})
        self.records.set_targets("2026-03-10", {"fiber_g": 28, "kcal": 1800})
        calories = self.week()["calories"]
        self.assertEqual((goals(calories)[1], calories["headline"]["note"], calories["share"], calories["high_pct"]),
                         (("0%", "0 of 1800 kcal · 1800 left"), "1 of 1 day on goal", "0% of budget", 100))
        self.assertEqual(self.week()["trackers"][FIBER]["days"][1]["detail"], "0% · 0 of 28 g")
        self.records.set_resting("2026-03-10", 1700)
        self.assertEqual(self.week()["net"], {"value": -1700, "unit": "kcal", "days": 1, "note": "1 of 7 days"})

    def test_a_base_burn_that_starts_after_the_first_food(self):
        self.eat("02", 1500)
        self.eat("04", 1600)
        self.records.set_resting("2026-03-04", 1700)
        week = self.week("2026-03-02")
        self.assertEqual((week["counted"], week["net"]), (2, {"value": -100, "unit": "kcal", "days": 1, "note": "1 of 7 days"}))

    def test_on_monday_and_on_sunday(self):
        self.eat("09", 500)
        monday = self.week("2026-03-09", "2026-03-09")
        self.assertEqual((monday["counted"], monday["partial"], monday["food_types"]["rows"], len(monday["trackers"])),
                         (0, "No day counted yet: today is still open, 6 to come.", [], 4))
        for day in range(10, 15):
            self.eat(str(day), 500)
        sunday = self.week("2026-03-09", "2026-03-15")
        self.assertEqual((sunday["counted"], sunday["partial"]), (6, "6 of 7 days counted: today is still open."))
        self.assertEqual(self.week("2026-03-09", "2026-03-16")["partial"], "6 of 7 days counted: 1 without food.")

    def test_a_goal_that_ends(self):
        for day in ("02", "03", "04"):
            self.eat(day, 1000)
        self.records.set_targets("2026-03-02", {"kcal": 2000})
        self.records.set_targets("2026-03-03", {"kcal": None})
        calories = self.week("2026-03-02")["calories"]
        self.assertEqual((of_days(calories, "budget"), calories["pct"], calories["goal_days"], calories["headline"]),
                         ([2000] + [None] * 6, 50, 1, {"met": 1, "days": 1, "note": "1 of 1 day on goal"}))
        self.assertEqual((goals(calories), calories["share"], calories["no_goal"]),
                         ([("50%", "1000 of 2000 kcal · 1000 left")] + [None] * 6, "50% of budget", None))

    def test_a_goal_that_starts_and_days_at_and_far_above_it(self):
        for day, kcal in (("02", 1000), ("04", 1800), ("05", 1801), ("06", 9000)):
            self.eat(day, kcal)
        self.records.set_targets("2026-03-04", {"kcal": 1800})
        calories = self.week("2026-03-02")["calories"]
        self.assertEqual(goals(calories), [None, None, ("100%", "1800 of 1800 kcal"), ("100%", "1801 of 1800 kcal · 1 over"),
                                           ("500%", "9000 of 1800 kcal · 7200 over"), None, None])
        self.assertEqual(calories["days"][2]["goal"]["spoken"], "100% of budget, 1800 of 1800 kcal")
        self.assertEqual((calories["headline"]["note"], calories["share"], calories["high_pct"], calories["high"]),
                         ("1 of 3 days on goal", "233% of budget", 500, 9000))
        self.records.delete_targets("2026-03-04", ["kcal"])
        self.records.set_targets("2026-03-08", {"kcal": 1800})   # a goal, and no food on its only day
        calories = self.week("2026-03-02")["calories"]
        self.assertEqual((calories["no_goal"], calories["headline"], goals(calories)), (None, None, [None] * 7))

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
        self.assertEqual((card(week["calories"])[1], week["calories"]["days"][1]["note"]), ((None,) * 5, "no food"))
        self.records.set_resting("2026-03-02", 1700)
        self.assertEqual(parts(self.week()["calories"]["days"][1]["burned"]), [("base", 1700), ("running", 300), ("strength", 200)])
        self.assertIsNone(self.week("2026-03-02")["calories"])   # base burn alone makes no card

    def test_the_weight_scale(self):
        for values, ticks in (((82.5,), ["82.0", "82.5", "83.0"]), ((82.4,), ["82.0", "82.5"]),
                              ((80, 82), ["80.0", "80.5", "81.0", "81.5", "82.0"]), ((79.9, 82.3), ["80.0", "81.0", "82.0"])):
            with self.subTest(values):
                document = {**schema.empty(), "weight": [weight(f"2026-03-{9 + index:02}", value) for index, value in enumerate(values)]}
                self.assertEqual([tick["label"] for tick in views.week(document, "2026-03-11", "2026-03-11")["weight_line"]["ticks"]], ticks)

    def test_the_year_of_a_weigh_in(self):
        document = {**schema.empty(), "weight": [weight("2026-12-20", 82), weight("2026-12-30", 81)]}
        self.assertEqual(views.week(document, "2026-12-30", "2027-01-07")["weight"]["note"], "81 kg on Dec 30, 2026")

    def test_a_bad_day(self):
        for path in ("week/2026-02-30/2026-03-11", "week/2026-03-11/today"):
            self.assertEqual(http.handle(path.split("/"), self.home)[0], 400)


del Views   # else its name here would make unittest run it again

if __name__ == "__main__":
    unittest.main()
