"""The records file: what is saved, changed, deleted and refused."""
import json
import shutil
import unittest

from packages.diet.store import CloseRefused, Invalid, NotFound, Records, in_force
from packages.testing import scratch

DAY = "2026-03-10"
FOOD = {"date": DAY, "time": "08:10", "name": "two boiled eggs", "kcal": 155, "protein_g": 12.6, "fat_g": 10.6,
        "carbs_g": 1.1, "fiber_g": 0, "estimated": True}
RUN = {"date": DAY, "time": None, "name": "5 km run", "kcal": 409.5, "estimated": True, "type": "running"}
WEIGHT = {"date": DAY, "time": "07:30", "value": 82.405, "unit": "kg"}
SCAN = {"date": DAY, "method": "DEXA", "unit": "lb", "total_mass": 185.2, "body_fat_pct": 24.8, "visceral_fat": 1.09}


class Base(unittest.TestCase):
    def setUp(self):
        self.home = scratch()
        self.addCleanup(shutil.rmtree, self.home)
        self.records = Records(self.home)

    def add(self, kind, item):
        return self.records.add_many(kind, [item])[0]

    def refused(self, parameter, act, *arguments):
        before = self.records.read()
        with self.assertRaises(Invalid) as raised:
            act(*arguments)
        self.assertEqual(raised.exception.parameter, parameter)
        self.assertEqual(self.records.read(), before)


class EveryKind(Base):
    def test_add_change_delete(self):
        cases = [("food", FOOD, {"name": "three boiled eggs", "kcal": 232.5}, {"name": "three boiled eggs", "kcal": 233}),
                 ("exercise", RUN, {"kcal": 480, "time": "18:00"}, {"kcal": 480, "time": "18:00"}),
                 ("weight", WEIGHT, {"value": 82.1, "date": "2026-03-09"}, {"value": 82.1, "date": "2026-03-09"}),
                 ("scan", SCAN, {"visceral_fat": None, "note": "fasted"}, {"visceral_fat": None, "note": "fasted"})]
        for kind, item, changes, expected in cases:
            with self.subTest(kind=kind):
                first, other = self.add(kind, item), self.add(kind, item)
                self.assertEqual((first["id"], other["id"]), (f"{kind[0]}1", f"{kind[0]}2"))
                changed = self.records.change(first["id"], changes)
                self.assertEqual(changed, {**first, **expected, "updated_at": changed["updated_at"]})
                self.assertEqual(self.records.read()[kind], [changed, other])
                self.assertEqual(self.records.delete(first["id"]), changed)
                self.assertEqual(self.records.read()[kind], [other])
                self.assertEqual(self.records.delete(other["id"]), other)
                self.assertEqual(self.add(kind, item)["id"], f"{kind[0]}3")

    def test_saved_values(self):
        self.assertEqual(self.add("exercise", RUN)["kcal"], 410)
        self.assertEqual(self.add("weight", WEIGHT)["value"], 82.41)
        scan = self.add("scan", SCAN)
        self.assertEqual({key: scan[key] for key in ("unit", "visceral_fat", "fat_mass", "note")},
                         {"unit": "lb", "visceral_fat": 1.09, "fat_mass": None, "note": None})
        self.assertIsNone(self.add("scan", {"date": DAY, "body_fat_pct": 20, "unit": "kg"})["unit"])

    def test_refused_values(self):
        cases = [("weight", {**WEIGHT, "unit": "stone"}, "unit"), ("weight", {**WEIGHT, "value": 0}, "value"),
                 ("weight", {**WEIGHT, "value": 1e300}, "value"), ("exercise", {**RUN, "estimated": None}, "estimated"),
                 ("scan", {"date": DAY, "method": "DEXA", "unit": "kg"}, "total_mass"),
                 ("scan", {**SCAN, "unit": None}, "unit"), ("scan", {**SCAN, "body_fat_pct": 101}, "body_fat_pct")]
        for kind, item, parameter in cases:
            with self.subTest(kind=kind, parameter=parameter):
                self.refused(parameter, self.add, kind, item)

    def test_refused_changes(self):
        self.add("food", FOOD)
        for changes, parameter in (({"kcal": -1}, "kcal"), ({"value": 80}, "value"), ({"id": "f9"}, "id"),
                                   ({"name": None}, "name"), ({}, "changes")):
            with self.subTest(changes=changes):
                self.refused(parameter, self.records.change, "f1", changes)
        for act in (lambda: self.records.change("f2", {"kcal": 1}), lambda: self.records.delete("w1")):
            with self.assertRaises(NotFound):
                act()


class Exercise(Base):
    LENGTH = ("type", "minutes", "distance", "distance_unit")

    def of(self, record):
        return tuple(record[field] for field in self.LENGTH)

    def test_type_and_length_as_stated(self):
        for given, saved in (
                ({}, ("running", None, None, None)),
                ({"type": "swimming"}, ("swimming", None, None, None)),
                ({"type": "yoga", "minutes": 40.0}, ("yoga", 40, None, None)),
                ({"type": "hiking", "minutes": 95, "distance": 3.1, "distance_unit": "mi"}, ("hiking", 95, 3.1, "mi")),
                ({"minutes": 28.5, "distance": 5.23, "distance_unit": "km"}, ("running", 29, 5.23, "km")),
                ({"minutes": 28.4, "distance": 42.195, "distance_unit": "km"}, ("running", 28, 42.2, "km")),
                ({"distance": 5.0, "distance_unit": "km"}, ("running", None, 5, "km"))):
            with self.subTest(given=given):
                self.assertEqual(self.of(self.add("exercise", {**RUN, **given})), saved)
        for given, parameter in (
                ({"type": "chess"}, "type"), ({"type": None}, "type"), ({"minutes": 0}, "minutes"), ({"minutes": 0.4}, "minutes"),
                ({"minutes": "40"}, "minutes"), ({"distance": 0, "distance_unit": "km"}, "distance"),
                ({"distance": 0.004, "distance_unit": "km"}, "distance"), ({"distance": 5}, "distance_unit"),
                ({"distance": 400, "distance_unit": "m"}, "distance_unit"), ({"distance_unit": "km"}, "distance")):
            with self.subTest(given=given):
                self.refused(parameter, self.add, "exercise", {**RUN, **given})

    def test_changes(self):
        self.add("exercise", {**RUN, "type": "running", "minutes": 28, "distance": 5, "distance_unit": "km"})
        for changes, saved in (
                ({"type": "cycling", "name": "5 km ride", "kcal": 150}, ("cycling", 28, 5, "km")),
                ({"distance": 3, "distance_unit": "mi"}, ("cycling", 28, 3, "mi")),
                ({"minutes": None}, ("cycling", None, 3, "mi")), ({"distance": None}, ("cycling", None, None, None))):
            with self.subTest(changes=changes):
                self.assertEqual(self.of(self.records.change("e1", changes)), saved)
        for changes, parameter in (({"distance": 5}, "distance_unit"), ({"distance_unit": "km"}, "distance"),
                                   ({"type": "chess"}, "type"), ({"type": None}, "type"), ({"minutes": -1}, "minutes")):
            with self.subTest(changes=changes):
                self.refused(parameter, self.records.change, "e1", changes)

    def test_a_record_from_before_these_fields(self):
        for item in (RUN, {**RUN, "name": "an hour of walking"}):
            self.add("exercise", item)
        document = self.records.read()
        for record in document["exercise"]:
            for field in self.LENGTH:
                del record[field]
        self.records.path.write_text(json.dumps(document))
        changed = self.records.change("e1", {"type": "running", "minutes": 30, "distance": 5, "distance_unit": "km"})
        self.assertEqual(self.of(changed), ("running", 30, 5, "km"))
        self.assertEqual(self.records.read()["exercise"], [changed, document["exercise"][1]])
        self.assertEqual(self.of(self.records.change("e2", {"kcal": 200})), (None,) * 4)


class Targets(Base):
    def entry(self, date, *values):
        return {"date": date, **dict(zip(("kcal", "protein_g", "fat_g", "carbs_g", "fiber_g"), values))}

    def test_an_entry_carries_on_what_was_not_changed(self):
        first = self.records.set_targets("2026-03-01", {"kcal": 2000, "fiber_g": 30})
        self.assertEqual(first, self.entry("2026-03-01", 2000, None, None, None, 30))
        second = self.records.set_targets(DAY, {"kcal": 1799.5, "protein_g": 120.25, "fiber_g": None})
        self.assertEqual(second, self.entry(DAY, 1800, 120.3, None, None, None))
        self.assertEqual(self.records.read()["targets"], [first, second])
        again = self.records.set_targets(DAY, {"kcal": 1700, "fat_g": 60})
        self.assertEqual(again, self.entry(DAY, 1700, 120.3, 60, None, None))
        between = self.records.set_targets("2026-03-05", {"carbs_g": 200})
        self.assertEqual(between, self.entry("2026-03-05", 2000, None, None, 200, 30))
        document = self.records.read()
        self.assertEqual(document["targets"], [first, between, again])
        for day, expected in (("2026-02-28", None), ("2026-03-01", first), ("2026-03-04", first),
                              ("2026-03-09", between), (DAY, again), ("2027-01-01", again)):
            self.assertEqual(in_force(document, "targets", day), expected, day)

    def test_refused_values(self):
        self.records.set_targets(DAY, {"kcal": 2000})
        for changes, parameter in (({}, "targets"), ({"weight": 80}, "targets"), ({"kcal": 0}, "kcal"),
                                   ({"kcal": 0.4}, "kcal"), ({"fat_g": 0.04}, "fat_g"), ({"protein_g": -1}, "protein_g"),
                                   ({"fiber_g": "30"}, "fiber_g"), ({"carbs_g": True}, "carbs_g"),
                                   ({"kcal": 100_001}, "kcal"), ({"kcal": 1800, "carbs_g": 0}, "carbs_g")):
            with self.subTest(changes=changes):
                self.refused(parameter, self.records.set_targets, DAY, changes)

    def test_a_file_from_before_targets(self):
        self.add("food", FOOD)
        document = self.records.read()
        del document["targets"]
        self.records.path.write_text(json.dumps(document))
        self.assertIsNone(in_force(self.records.read(), "targets", DAY))
        self.add("weight", WEIGHT)
        self.assertNotIn("targets", self.records.read())
        entry = self.records.set_targets(DAY, {"kcal": 2000})
        self.assertEqual((self.records.read()["targets"], self.records.read()["food"]), ([entry], document["food"]))


class Resting(Base):
    def test_each_day_has_the_last_entry_up_to_it(self):
        set_, delete = self.records.set_resting, self.records.delete_resting
        for name, act, series, expected in (
                ("first", lambda: set_("2026-03-05", 1700.5), [("05", 1701)], {"04": None, "05": 1701, "31": 1701}),
                ("the next day", lambda: set_("2026-03-06", 1720), [("05", 1701), ("06", 1720)], {"05": 1701, "06": 1720}),
                ("same day again", lambda: set_("2026-03-06", 1730), [("05", 1701), ("06", 1730)], {"05": 1701, "06": 1730}),
                ("none since a day", lambda: set_("2026-03-20", None), [("05", 1701), ("06", 1730), ("20", None)],
                 {"19": 1730, "20": None, "31": None}),
                ("between two others", lambda: set_("2026-03-10", 1690),
                 [("05", 1701), ("06", 1730), ("10", 1690), ("20", None)], {"09": 1730, "10": 1690, "19": 1690, "20": None}),
                ("before all", lambda: set_("2026-03-01", 1800),
                 [("01", 1800), ("05", 1701), ("06", 1730), ("10", 1690), ("20", None)], {"04": 1800, "05": 1701}),
                ("deleted", lambda: delete("2026-03-10"),
                 [("01", 1800), ("05", 1701), ("06", 1730), ("20", None)], {"10": 1730, "19": 1730, "20": None}),
                ("none deleted", lambda: delete("2026-03-20"),
                 [("01", 1800), ("05", 1701), ("06", 1730)], {"20": 1730, "31": 1730})):
            with self.subTest(name):
                answer = act()
                self.assertEqual(answer, [{"date": f"2026-03-{day}", "kcal": kcal} for day, kcal in series])
                document = self.records.read()
                self.assertEqual(document["resting"], answer)
                self.assertEqual({day: (in_force(document, "resting", f"2026-03-{day}") or {}).get("kcal")
                                  for day in expected}, expected)

    def test_refused(self):
        self.records.set_resting(DAY, 1700)
        for kcal in (0, 0.4, -1, "1700", True, 100_001):
            with self.subTest(kcal=kcal):
                self.refused("kcal", self.records.set_resting, DAY, kcal)
        self.refused("date", self.records.set_resting, "2026-02-30", 1700)
        self.refused("date", self.records.delete_resting, "2026-03-11")

    def test_a_file_from_before_it(self):
        self.add("food", FOOD)
        document = self.records.read()
        del document["resting"]
        self.records.path.write_text(json.dumps(document))
        self.refused("date", self.records.delete_resting, DAY)
        self.assertEqual(self.records.read(), document)
        self.assertEqual(self.records.set_resting(DAY, 1700), [{"date": DAY, "kcal": 1700}])
        self.assertEqual(self.records.read()["food"], document["food"])


class DayClose(Base):
    def setUp(self):
        super().setUp()
        self.add("food", FOOD)
        self.add("exercise", RUN)

    def save(self, turn, reason=None, text="Eggs and a run."):
        if reason is None:
            return self.records.save_summary(DAY, text, turn)
        with self.assertRaises(CloseRefused) as raised:
            self.records.save_summary(DAY, text, turn)
        self.assertEqual(raised.exception.reason, reason)
        self.assertEqual(self.records.read()["day_summary"], [])

    def test_saved_in_a_later_turn_of_the_chat_that_showed_the_recap(self):
        self.save("chat:1", "no_recap")
        self.records.open_close(DAY, "chat:1")
        self.assertTrue(self.records.close_open(DAY))
        self.assertFalse(self.records.close_open("2026-03-09"))
        self.save("chat:1", "same_turn")
        self.save("other:2", "other_chat")
        self.refused("text", self.records.save_summary, DAY, " ", "chat:2")
        summary = self.save("chat:2")
        self.assertEqual(summary, {"date": DAY, "text": "Eggs and a run.", "confirmed_at": summary["confirmed_at"],
                                   "totals": {"kcal_eaten": 155, "kcal_burned": 410, "kcal_net": -255,
                                              "protein_g": 12.6, "fat_g": 10.6, "carbs_g": 1.1, "fiber_g": 0,
                                              "estimated": {"eaten": True, "burned": True, "net": True}}})
        self.assertEqual(self.records.read()["day_summary"], [summary])
        self.assertFalse(self.records.close_open(DAY))

    def test_any_change_of_the_day_needs_a_new_recap(self):
        changes = [lambda: self.add("weight", WEIGHT), lambda: self.records.change("w1", {"value": 82.1}),
                   lambda: self.records.change("e1", {"date": "2026-03-09"}), lambda: self.records.delete("f1"),
                   lambda: self.records.set_resting("2026-03-01", 1700), lambda: self.records.set_resting(DAY, 1730),
                   lambda: self.records.delete_resting(DAY), lambda: self.records.set_resting(DAY, None)]
        for turn, change in enumerate(changes):
            with self.subTest(turn=turn):
                self.records.open_close(DAY, f"chat:{turn}")
                change()
                self.save("chat:99", "records_changed")
        self.records.open_close(DAY, "chat:4")
        self.records.set_resting("2026-03-05", 1690)   # not in force on the day
        self.records.set_resting("2026-03-11", 1750)
        self.add("food", {**FOOD, "date": "2026-03-09"})
        self.add("scan", SCAN)
        self.records.set_targets(DAY, {"kcal": 2000})
        self.save("chat:5")

    def test_a_new_summary_replaces_the_days_earlier_one(self):
        for turn, text in ((1, "Eggs."), (3, "Eggs and a run.")):
            self.records.open_close(DAY, f"chat:{turn}")
            self.save(f"chat:{turn + 1}", text=text)
        self.assertEqual([s["text"] for s in self.records.read()["day_summary"]], ["Eggs and a run."])


if __name__ == "__main__":
    unittest.main()
