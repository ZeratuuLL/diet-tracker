"""The one definition of the records file: a valid document passes, and each fault is named."""
import copy
import unittest
from decimal import Decimal

from packages.diet import schema

STAMPS = {"created_at": "2026-03-10T08:10:00Z", "updated_at": "2026-03-10T08:10:00Z"}
DAY = "2026-03-10"


def valid():
    food = {"id": "f2", "kind": "food", "date": DAY, "time": None, "name": "eggs", "type": "breakfast", "kcal": 155,
            "protein_g": 12.6, "fat_g": 10.6, "carbs_g": 1.1, "fiber_g": 0, "estimated": True, **STAMPS}
    exercise = {"id": "e1", "kind": "exercise", **dict.fromkeys(schema.RECORDS["exercise"]), "date": DAY, "type": "other",
                "note": "badminton", "kcal": 400, "estimated": True, **STAMPS}
    scan = {"id": "s1", "kind": "scan", **dict.fromkeys(schema.RECORDS["scan"]), "date": DAY, "total_mass_kg": 82.814, **STAMPS}
    return {**schema.empty(), "next": {"food": 3, "exercise": 2, "weight": 2, "scan": 2}, "food": [food], "exercise": [exercise],
            "weight": [{"id": "w1", "kind": "weight", "date": DAY, "time": "07:30", "kg": 82.451, **STAMPS}],
            "scan": [scan], "nothing_eaten": ["2026-03-01", "2026-03-09"],
            "profile": {
                "name": "Sam", "weight_unit": "lb", "resting": [{"date": DAY, "kcal": 1700}],
                "targets": {**schema.empty()["profile"]["targets"],
                            "fat_g": [{"date": "2026-03-01", "value": 60.5, "rule": "eq"}, {"date": DAY, "value": None, "rule": None}],
                            "net_kcal": [{"date": "2026-03-01", "value": -400, "rule": "le"}, {"date": "2026-03-05", "value": 0, "rule": "ge"},
                                         {"date": DAY, "value": None, "rule": None}]}},
            "closes": {DAY: {"turn": "chat:1", "digest": "0f"}},
            "day_summary": [{"date": DAY, "text": "Eggs.", "confirmed_at": STAMPS["created_at"],
                             "totals": {"kcal_eaten": 155, "kcal_burned": 400, "kcal_net": -245, "protein_g": 12.6, "fat_g": 10.6,
                                        "carbs_g": 1.1, "fiber_g": 0, "estimated": {"eaten": True, "burned": True, "net": True}}}]}


class Document(unittest.TestCase):
    def test_valid(self):
        self.assertIsNone(schema.fault(valid()))
        self.assertIsNone(schema.fault(schema.empty()))

    def test_each_fault_is_named(self):
        def put(value, *path):
            def change(document):
                for key in path[:-1]:
                    document = document[key]
                document[path[-1]] = value
            return change
        def drop(*path):
            def change(document):
                for key in path[:-1]:
                    document = document[key]
                del document[path[-1]]
            return change
        food, exercise = ("food", 0), ("exercise", 0)
        for change, expected in (
                (put(2, "version"), "version must be 5."), (put([], "drinks"), "the file: drinks is not a field it can have."),
                (drop("profile", "resting"), "profile: resting is missing."), (put({}, "food"), "food must be a list."),
                (put("x", *food), "food number 1 in the list must be an object."),
                (put("lunch", *food, "meal"), "food f2: meal is not a field it can have."),
                (drop(*food, "type"), "food f2: type is missing."),
                (put("brunch", *food, "type"), "food f2: type must be one of breakfast, lunch, dinner, snack, sweets, drink, alcohol."),
                (put(None, *food, "type"), "food f2: type must be one of breakfast, lunch, dinner, snack, sweets, drink, alcohol."),
                (put(-1, *food, "kcal"), "food f2: kcal must be a whole number from 0 to 100000."),
                (put(155.5, *food, "kcal"), "food f2: kcal must be a whole number from 0 to 100000."),
                (put(155.0, *food, "kcal"), "food f2: kcal must be a whole number from 0 to 100000."),
                (put(True, *food, "kcal"), "food f2: kcal must be a whole number from 0 to 100000."),
                (put(float("nan"), *food, "fat_g"), "food f2: fat_g must be a number from 0 to 100000 with at most one decimal."),
                (put(" eggs", *food, "name"), "food f2: name must be text that is not empty."),
                (put("2026-02-30", *food, "date"), "food f2: date must be a calendar date written YYYY-MM-DD."),
                (put("8:10", *food, "time"), "food f2: time must be a 24-hour clock time written HH:MM or null."),
                (put(1, *food, "estimated"), "food f2: estimated must be true or false."),
                (put("2026-03-10", *food, "created_at"), "food f2: created_at must be a UTC time written YYYY-MM-DDTHH:MM:SSZ."),
                (put("exercise", *food, "kind"), "food f2: kind must be one of food."),
                (put("f3", *food, "id"), "food f3: id must be f and a number below 3."),
                (put("e1", *food, "id"), "food e1: id must be f and a number below 3."),
                (lambda d: d["food"].append(dict(d["food"][0])), "food f2: id is used twice."),
                (put(None, *exercise, "note"), "exercise e1: other needs note: what it was, in the person's own words."),
                (put("yoga", *exercise, "type"), "exercise e1: type must be one of walking, running, cycling, swimming, strength, other."),
                (put(0, *exercise, "distance_km"), "exercise e1: distance_km must be a number from 0.001 to 100000 km with at most "
                                                   "three decimals or null."),
                (put(251, *exercise, "avg_heart_rate"), "exercise e1: avg_heart_rate must be a whole number from 30 to 250 or null."),
                (put("max", *exercise, "intensity"), "exercise e1: intensity must be one of easy, moderate, hard or null."),
                (put("kg", "weight", 0, "unit"), "weight w1: unit is not a field it can have."),
                (put(0, "weight", 0, "kg"), "weight w1: kg must be a number from 0.001 to 100000 kg with at most three decimals."),
                (put(82.4511, "weight", 0, "kg"), "weight w1: kg must be a number from 0.001"),
                (put(None, "scan", 0, "total_mass_kg"), "scan s1: A scan needs at least one of total_mass,"),
                (put("stone", "profile", "weight_unit"), "profile: weight_unit must be one of kg, lb."),
                (put("", "profile", "name"), "profile: name must be text"),
                (drop("profile"), "the file: profile is missing."), (put({}, "preferences"), "the file: preferences is not a field it can have."),
                (put([], "profile", "targets"), "targets must be an object."),
                (put(0, "profile", "targets", "fat_g", 0, "value"), "fat_g target of 2026-03-01: value must be a number from 0.1"),
                (put([], "profile", "targets", "kcal"), "targets: kcal is not a field it can have."),
                (put(-400.5, "profile", "targets", "net_kcal", 0, "value"), "net target of 2026-03-01: value must be a whole number from -100000 to "
                                                                            "100000 or null."),
                (lambda d: d["profile"]["targets"]["fat_g"].reverse(), "fat_g target of 2026-03-01: entries must stand in order"),
                (drop("profile", "targets", "fat_g", 0, "rule"), "fat_g target of 2026-03-01: rule is missing."),
                (put("<", "profile", "targets", "fat_g", 0, "rule"), "fat_g target of 2026-03-01: rule must be one of le, ge, eq or null."),
                (put(None, "profile", "targets", "fat_g", 0, "rule"), "fat_g target of 2026-03-01: rule must be one of le, ge, eq with a value."),
                (put("le", "profile", "targets", "fat_g", 1, "rule"), "fat_g target of 2026-03-10: rule must be null without a value."),
                (put("eq", "profile", "targets", "net_kcal", 1, "rule"), "net target of 2026-03-05: A net target of exactly 0 has no percent."),
                (put("1700", "profile", "resting", 0, "kcal"), "base burn of 2026-03-10: kcal must be a whole number from 1"),
                (put({}, "nothing_eaten"), "nothing_eaten must be a list."), (drop("nothing_eaten"), "the file: nothing_eaten is missing."),
                (put(["2026-02-30"], "nothing_eaten"), "nothing_eaten of 2026-02-30: date must be a calendar date"),
                (put(["2026-03-09", "2026-03-01"], "nothing_eaten"), "nothing_eaten of 2026-03-01: entries must stand in order"),
                (put(["2026-03-09"] * 2, "nothing_eaten"), "nothing_eaten of 2026-03-09: entries must stand in order"),
                (put([DAY], "nothing_eaten"), "nothing_eaten of 2026-03-10: the day has a food entry."),
                (put("", "day_summary", 0, "text"), "day summary of 2026-03-10: text must be text"),
                (drop("day_summary", 0, "totals", "fat_g"), "day summary of 2026-03-10: totals: fat_g is missing."),
                (lambda d: d["day_summary"].append(d["day_summary"][0]), "day summary of 2026-03-10: there is another one."),
                (drop("closes", DAY, "turn"), "open recap of 2026-03-10: turn is missing."),
                (put(5.0, "version"), "version must be 5."), (put("soon", "closes", DAY), f"open recap of {DAY} must be an object."),
                (put({"turn": "chat:1", "digest": "0f", "date": DAY}, "closes", "someday"),
                 "open recap of someday: its date must be a calendar date"),
                (put(DAY, "closes", DAY, "date"), f"open recap of {DAY}: date is not a field it can have."),
                (put(0, "next", "scan"), "next: scan must be a whole number from 1"),
                (put(3.0, "next", "food"), "next: food must be a whole number from 1")):
            with self.subTest(expected=expected):
                document = copy.deepcopy(valid())
                change(document)
                self.assertTrue((schema.fault(document) or "").startswith(expected), schema.fault(document))


class Given(unittest.TestCase):
    def test_what_is_missing_is_null_and_what_is_unknown_is_refused(self):
        weight = {"date": DAY, "kg": 82.4051}
        self.assertEqual(schema.given("weight", weight), {"date": DAY, "time": None, "kg": 82.405})
        with self.assertRaises(schema.Invalid) as raised:
            schema.given("weight", {**weight, "days_ago": 1})
        self.assertEqual(raised.exception.parameter, "days_ago")

    def test_a_value_below_its_range_is_not_rounded_into_it(self):
        food, exercise = schema.RECORDS["food"], schema.RECORDS["exercise"]
        for field, value in ((food["kcal"], -0.1), (food["fat_g"], -0.04), (exercise["minutes"], 0.9), (exercise["distance_km"], 0.0009),
                             (exercise["avg_heart_rate"], 29.9), (food["kcal"], 100000.1), (food["kcal"], float("nan")),
                             (food["kcal"], float("inf")), (food["kcal"], 10**400)):
            with self.subTest(value=str(value)[:10]), self.assertRaises(schema.Invalid):
                field.given("x", value)
        for field, value, saved in ((food["kcal"], 0, 0), (food["kcal"], 155.4, 155), (exercise["distance_km"], 0.001, 0.001),
                                    (exercise["pack_weight_kg"], Decimal("0.1"), 0.1)):
            self.assertEqual(field.given("x", value), saved)


if __name__ == "__main__":
    unittest.main()
