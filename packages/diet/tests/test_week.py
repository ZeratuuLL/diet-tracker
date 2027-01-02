"""The answer for a range: weeks and the last 7 days over a made-up month, November 30 to December 30, 2026, and weeks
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


class AMonth(Views):
    """Ranges asked on December 31, 2026, when not said otherwise."""

    def setUp(self):
        super().setUp()
        month = json.loads((Path(__file__).parent / "month.json").read_text())
        for kind, make in (("food", food), ("exercise", exercise), ("weight", weight)):
            self.records.add_many(kind, [make(*row) for row in month[kind]])
        self.records.set_targets("2026-11-30", {"kcal": 1340, "protein_g": 130, "fat_g": 60, "carbs_g": 180, "fiber_g": 28})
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
            "weight_unit": "kg", "kind": "week", "length": 7, "start": "2026-12-21", "end": "2026-12-27", "today": "2026-12-31",
            "title": "Last week", "previous": "2026-12-20", "next": "2026-12-28", "empty": False, "counted": 6,
            "partial": "6 of 7 days counted: 1 without a food record.",
            "days": [{"date": f"2026-12-{day}", "state": "empty" if day == 22 else "counted"} for day in range(21, 28)],
            "net": {"value": -1283, "unit": "kcal", "days": 6, "note": "6 of 7 days"},
            "weight": {"value": 82.1, "unit": "kg", "date": "2026-12-27", "note": "82.1 kg on Dec 27",
                       "change": {"value": -0.7, "since": "2026-12-20", "note": "since Dec 20"}},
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
        protein = {**trackers[PROTEIN]}
        self.assertEqual(protein.pop("days")[:3], [{"amount": 100, "goal": 130, "detail": "100 g"}, {"amount": None, "goal": 130, "detail": "no record"},
                                                   {"amount": 95.8, "goal": 130, "detail": "95.8 g"}])
        self.assertEqual(protein, {"name": "protein_g", "title": "Protein", "unit": "g", "average": 100.9, "high": 130})
        self.assertEqual([(one["name"], one["title"], one["unit"], one["average"]) for one in trackers],
                         [("protein_g", "Protein", "g", 100.9), ("fat_g", "Fat", "g", 62.5),
                          ("carbs_g", "Carbs", "g", 180.2), ("fiber_g", "Fiber", "g", 20.8)])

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
             "line": "Eaten 1852 · Burned 2009 · Net −157 kcal"},
            {"date": "2026-12-22", "state": "empty", "net": None, "note": "no record",
             "burned": {"kcal": 1740, "parts": [base]}, "eaten": None, "line": "No record · Burned 1740 kcal"}])
        self.assertEqual(card(calories)[2:], [(1740, 1919, 179), (1740, 1720, -20), (2113, 1448, -665), (2060, 1599, -461), (1740, 1581, -159)])
        self.assertEqual(calories["days"][2]["line"], "Eaten 1919 · Burned 1740 · Net +179 kcal")
        self.assertEqual(parts(calories["days"][3]["eaten"]), [("breakfast", 370), ("lunch", 551), ("dinner", 599), ("drink", 200)])
        del calories["days"]
        self.assertEqual(calories, {"average": 1687, "high": 2113})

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

    def test_this_week_and_the_last_7_days(self):
        week, last7 = self.week("2026-12-28"), self.span("last7")
        for found, expected in ((week, ("This week", "2026-12-28", "2027-01-03", "2026-12-27", None, 3)),
                                (last7, ("Last 7 days", "2026-12-25", "2026-12-31", "2026-12-24", None, 6))):
            self.assertEqual(tuple(found[key] for key in ("title", "start", "end", "previous", "next", "counted")), expected)
            self.assertEqual(found["weight"]["note"], "now 81.2 kg")
        self.assertEqual(of_days(week, "state"), ["counted"] * 3 + ["today"] + ["future"] * 3)
        self.assertEqual(of_days(last7, "state"), ["counted"] * 6 + ["today"])
        self.assertEqual(week["partial"], "3 of 7 days counted: today is still open, 3 to come.")
        self.assertEqual(last7["partial"], "6 of 7 days counted: today is still open.")
        self.assertEqual([(found["net"]["value"], found["calories"]["average"]) for found in (week, last7)], [(-2229, 1345), (-3514, 1444)])
        self.assertEqual([tracker["average"] for tracker in last7["trackers"]], [88.9, 53.9, 150.8, 18.6])
        self.assertEqual(of_days(week["calories"], "line")[3:], ["No record so far · Burned 1730 kcal"] + [None] * 3)
        self.assertEqual(of_days(week["trackers"][FAT], "detail")[3:], ["no record so far"] + [None] * 3)
        self.assertEqual(of_days(week["trackers"][FAT], "goal"), [60] * 7)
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
                                         ("last7", "2026-12-31", -2.7, ["179.0", "179.5", "180.0", "180.5", "181.0"])):
            with self.subTest(kind):
                found = self.span(kind, day)
                points = [point and (point["value"], point["label"]) for point in found["weight_line"]["points"]]
                shown = [self.get(f"day/{one['date']}")["weight"] for one in found["days"]]
                self.assertEqual(points, [one and (one["value"], f"{one['value']} lb") for one in shown])
                self.assertEqual((found["weight"]["unit"], found["weight_line"]["unit"], found["weight"]["change"]["value"]), ("lb", "lb", change))
                self.assertEqual([tick["label"] for tick in found["weight_line"]["ticks"]], ticks)

    def test_a_week_without_records(self):
        week = self.week("2026-11-23")
        self.assertEqual((week["empty"], week["previous"], week["next"], week["partial"]),
                         (True, "2026-11-22", "2026-11-30", "No day counted yet: 7 without a food record."))
        self.assertEqual(week["weight"], {"value": None, "unit": None, "date": None, "note": "No weigh-in", "change": None})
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
        self.assertEqual(week["weight"], {"value": 80, "unit": "kg", "date": "2026-03-11", "note": "first weigh-in", "change": None})
        self.assertEqual([tick["label"] for tick in week["weight_line"]["ticks"]], ["79.5", "80.0", "80.5"])
        self.assertEqual((week["net"], week["empty"]), ({"value": None, "unit": "kcal", "days": 0, "note": "No finished day is counted yet"}, False))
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
        self.assertEqual(of_days(self.week()["calories"], "line")[2], "Eaten 450 · Burned 1700 · Net −1250 kcal so far")

    def test_zero_is_an_amount(self):
        self.eat("10", 0, type_="drink")
        week = self.week()
        self.assertEqual([(t["average"], t["high"], t["days"][0]["detail"], t["days"][1]["detail"]) for t in week["trackers"]],
                         [(0, 1, "no record", "0 g")] * 4)
        self.assertEqual((week["counted"], week["calories"]["average"], week["calories"]["high"]), (1, 0, 1))
        self.assertEqual((week["calories"]["days"][1]["eaten"]["kcal"], parts(week["calories"]["days"][1]["eaten"])), (0, [("drink", 0)]))
        self.assertEqual(rows(week["food_types"]), [("Drink", 1, 0, None)])
        self.assertEqual(week["net"], {"value": None, "unit": "kcal", "days": 0, "note": "No base burn on the counted days"})
        self.records.set_resting("2026-03-10", 1700)
        self.assertEqual(self.week()["net"], {"value": -1700, "unit": "kcal", "days": 1, "note": "1 of 7 days"})

    def test_a_base_burn_that_starts_after_the_first_food(self):
        self.eat("02", 1500)
        self.eat("04", 1700)
        self.records.set_resting("2026-03-04", 1700)
        week = self.week("2026-03-02")
        self.assertEqual((week["counted"], week["net"]), (2, {"value": 0, "unit": "kcal", "days": 1, "note": "1 of 7 days"}))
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

    def test_the_year_of_a_weigh_in(self):
        document = {**schema.empty(), "weight": [saved_weight("2026-12-20", 82), saved_weight("2026-12-30", 81)]}
        self.assertEqual(views.date_range(document, "week", "2026-12-30", "2027-01-07")["weight"]["note"], "81 kg on Dec 30, 2026")

    def test_a_bad_day(self):
        for path in ("range/week/2026-02-30/2026-03-11", "range/week/2026-03-11/today", "range/year/2026-03-11/2026-03-11",
                     "range/last7/2026-03-12/2026-03-11"):
            self.assertEqual(http.handle(path.split("/"), self.home)[0], 400)


del Views   # else its name here would make unittest run it again

if __name__ == "__main__":
    unittest.main()
