"""The records file: what is saved, changed, deleted and refused."""
import json
import shutil
import unittest

from packages.diet import store
from packages.diet.schema import TARGETS, Invalid
from packages.diet.store import CloseRefused, NotFound, Records, Unusable, in_force
from packages.testing import scratch

DAY = "2026-03-10"
FOOD = {"date": DAY, "time": "08:10", "name": "two boiled eggs", "type": "breakfast", "kcal": 155, "protein_g": 12.6, "fat_g": 10.6,
        "carbs_g": 1.1, "fiber_g": 0, "estimated": True}
RUN = {"date": DAY, "time": None, "kcal": 409.5, "estimated": True, "type": "running"}
WEIGHT = {"date": DAY, "time": "07:30", "value": 182.3, "unit": "lb"}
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
                 ("weight", WEIGHT, {"value": 82.1, "unit": "kg", "date": "2026-03-09"}, {"kg": 82.1, "date": "2026-03-09"}),
                 ("scan", SCAN, {"visceral_fat": None, "fat_mass": 18.2, "unit": "kg", "note": "fasted"},
                  {"visceral_fat_kg": None, "fat_mass_kg": 18.2, "note": "fasted"})]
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
        self.assertEqual(self.add("weight", WEIGHT)["kg"], 82.69)
        scan = self.add("scan", SCAN)
        self.assertEqual({key: scan[key] for key in ("total_mass_kg", "visceral_fat_kg", "fat_mass_kg", "note")},
                         {"total_mass_kg": 84.005, "visceral_fat_kg": 0.494, "fat_mass_kg": None, "note": None})
        self.assertEqual(self.add("scan", {"date": DAY, "body_fat_pct": 20, "unit": "kg"})["body_fat_pct"], 20)

    def test_a_number_without_a_unit_is_in_the_unit_set_at_the_write(self):
        weight, scan = {**WEIGHT, "unit": "not_stated"}, {**SCAN, "unit": "not_stated"}
        other = Records(self.home)
        for unit, kg, total in (("kg", 182.3, 185.2), ("lb", 82.69, 84.005)):
            with self.subTest(unit=unit):
                self.records.read()
                other.set_weight_unit(unit)   # after the read and before the write
                self.assertEqual(self.add("weight", weight)["kg"], kg)
                saved = self.add("scan", scan)
                self.assertEqual(saved["total_mass_kg"], total)
                other.set_weight_unit("kg")
                self.records.read()
                other.set_weight_unit(unit)
                self.assertEqual(self.records.change("w1", {"value": 182.3, "unit": "not_stated"})["kg"], kg)
                self.assertEqual(self.records.change(saved["id"], {"fat_mass": 185.2, "unit": "not_stated"}),
                                 {**saved, "fat_mass_kg": total})

    def test_weight_unit(self):
        self.add("weight", WEIGHT)
        before = self.records.read()
        self.assertEqual(before["preferences"], {"weight_unit": "kg"})
        self.assertEqual(self.records.set_weight_unit("lb"), "lb")
        self.assertEqual(self.records.read(), {**before, "preferences": {"weight_unit": "lb"}})
        for unit in ("stone", "not_stated", None, 1):
            self.refused("unit", self.records.set_weight_unit, unit)

    def test_refused_values(self):
        cases = [("weight", {**WEIGHT, "unit": "stone"}, "unit"), ("weight", {**WEIGHT, "value": 0}, "value"),
                 ("weight", {**WEIGHT, "value": 1e300}, "value"), ("exercise", {**RUN, "estimated": None}, "estimated"),
                 ("scan", {"date": DAY, "method": "DEXA", "unit": "kg"}, "total_mass"),
                 ("weight", {"date": DAY, "value": 82}, "unit"), ("weight", {**WEIGHT, "value": "82"}, "value"),
                 ("scan", {**SCAN, "unit": None}, "unit"), ("scan", {**SCAN, "body_fat_pct": 101}, "body_fat_pct")]
        for kind, item, parameter in cases:
            with self.subTest(kind=kind, parameter=parameter):
                self.refused(parameter, self.add, kind, item)

    def test_refused_changes(self):
        self.add("food", FOOD)
        self.add("weight", WEIGHT)
        self.add("scan", SCAN)
        for record_id, changes, parameter in (("w1", {"value": 82}, "unit"), ("w1", {"unit": "kg"}, "unit"), ("s1", {"unit": "kg"}, "unit"),
                                              ("s1", {"fat_mass": 18}, "unit"), ("s1", {"kg": 18}, "kg"),
                                              ("s1", {"total_mass": None, "body_fat_pct": None, "visceral_fat": None}, "total_mass")):
            with self.subTest(changes=changes):
                self.refused(parameter, self.records.change, record_id, changes)
        for changes, parameter in (({"kcal": -1}, "kcal"), ({"value": 80}, "value"), ({"id": "f9"}, "id"),
                                   ({"name": None}, "name"), ({}, "changes")):
            with self.subTest(changes=changes):
                self.refused(parameter, self.records.change, "f1", changes)
        for act in (lambda: self.records.change("f2", {"kcal": 1}), lambda: self.records.delete("w2")):
            with self.assertRaises(NotFound):
                act()


class Exercise(Base):
    def test_other_keeps_its_words(self):
        self.refused("note", self.add, "exercise", {**RUN, "type": "other"})
        self.add("exercise", {**RUN, "type": "other", "note": " badminton ", "minutes": 60})
        moved = self.records.change("e1", {"type": "strength"})
        self.assertEqual((moved["type"], moved["note"], moved["minutes"], moved["kcal"]), ("strength", "badminton", 60, 410))
        self.records.change("e1", {"note": None})
        self.refused("note", self.records.change, "e1", {"type": "other"})
        self.assertEqual(self.records.change("e1", {"type": "other", "note": "squash"})["note"], "squash")


def entries(**series):
    """Five series, from (day of March, value) pairs of those that have any."""
    return {name: [{"date": f"2026-03-{day}", "value": value} for day, value in series.get(name, [])] for name in TARGETS}


class Targets(Base):
    def holds(self, name, day):
        return (in_force(self.records.read()["targets"][name], f"2026-03-{day}") or {"value": "no entry"})["value"]

    def test_each_has_its_own_entries(self):
        set_, delete = self.records.set_targets, self.records.delete_targets
        kept = {"protein_g": [("10", 120.3)], "fiber_g": [("10", 30)]}
        for name, act, expected, holds in (
                ("one", lambda: set_("2026-03-05", {"kcal": 1799.5}), {"kcal": [("05", 1800)]},
                 {("kcal", "04"): "no entry", ("kcal", "05"): 1800, ("kcal", "31"): 1800, ("fat_g", "31"): "no entry"}),
                ("two others", lambda: set_("2026-03-10", {"protein_g": 120.25, "fiber_g": 30}),
                 {"kcal": [("05", 1800)], **kept}, {("kcal", "10"): 1800, ("protein_g", "09"): "no entry"}),
                ("the same value, as stated", lambda: set_("2026-03-20", {"kcal": 1800}),
                 {"kcal": [("05", 1800), ("20", 1800)], **kept}, {}),
                ("between two", lambda: set_("2026-03-08", {"kcal": 1700}),
                 {"kcal": [("05", 1800), ("08", 1700), ("20", 1800)], **kept},
                 {("kcal", "07"): 1800, ("kcal", "08"): 1700, ("kcal", "19"): 1700, ("kcal", "20"): 1800,
                  ("protein_g", "31"): 120.3}),
                ("the same day again", lambda: set_("2026-03-08", {"kcal": 1750}),
                 {"kcal": [("05", 1800), ("08", 1750), ("20", 1800)], **kept}, {("kcal", "19"): 1750}),
                ("none since a day, also of one never set", lambda: set_("2026-03-25", {"kcal": None, "fat_g": None}),
                 {"kcal": [("05", 1800), ("08", 1750), ("20", 1800), ("25", None)], "fat_g": [("25", None)], **kept},
                 {("kcal", "24"): 1800, ("kcal", "25"): None, ("fat_g", "24"): "no entry", ("fat_g", "25"): None}),
                ("one deleted", lambda: delete("2026-03-08", ["kcal"]),
                 {"kcal": [("05", 1800), ("20", 1800), ("25", None)], "fat_g": [("25", None)], **kept}, {("kcal", "19"): 1800}),
                ("two deleted", lambda: delete("2026-03-25", ["fat_g", "kcal"]),
                 {"kcal": [("05", 1800), ("20", 1800)], **kept}, {("kcal", "31"): 1800, ("fat_g", "31"): "no entry"})):
            with self.subTest(name):
                answer = act()
                self.assertEqual(answer, entries(**expected))
                self.assertEqual(list(answer), list(TARGETS))
                self.assertEqual(self.records.read()["targets"], answer)
                self.assertEqual({key: self.holds(*key) for key in holds}, holds)

    def test_a_refused_deletion_deletes_nothing(self):
        self.records.set_targets("2026-03-05", {"kcal": 1800, "fat_g": 60})
        self.records.set_targets(DAY, {"kcal": 1700})
        self.refused("date", self.records.delete_targets, DAY, ["kcal", "fat_g"])
        self.refused("date", self.records.delete_targets, DAY, ["fiber_g"])
        self.refused("names", self.records.delete_targets, DAY, [])
        self.refused("names", self.records.delete_targets, DAY, ["kcal", "weight"])
        with self.assertRaisesRegex(Invalid, "No fat_g entry starts on 2026-03-10. Start dates: 2026-03-05."):
            self.records.delete_targets(DAY, ["kcal", "fat_g"])

    def test_refused_values(self):
        self.records.set_targets(DAY, {"kcal": 2000})
        for changes, parameter in (({}, "targets"), ({"weight": 80}, "targets"), ({"kcal": 0}, "kcal"),
                                   ({"kcal": 0.4}, "kcal"), ({"fat_g": 0.04}, "fat_g"), ({"protein_g": -1}, "protein_g"),
                                   ({"fiber_g": "30"}, "fiber_g"), ({"carbs_g": True}, "carbs_g"),
                                   ({"kcal": 100_001}, "kcal"), ({"kcal": 1800, "carbs_g": 0}, "carbs_g")):
            with self.subTest(changes=changes):
                self.refused(parameter, self.records.set_targets, DAY, changes)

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
                self.assertEqual({day: (in_force(document["resting"], f"2026-03-{day}") or {}).get("kcal")
                                  for day in expected}, expected)

    def test_refused(self):
        self.records.set_resting(DAY, 1700)
        for kcal in (0, 0.4, -1, "1700", True, 100_001):
            with self.subTest(kcal=kcal):
                self.refused("kcal", self.records.set_resting, DAY, kcal)
        self.refused("date", self.records.set_resting, "2026-02-30", 1700)
        self.refused("date", self.records.delete_resting, "2026-03-11")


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
        self.assertTrue(DAY in self.records.read()["closes"])
        self.assertFalse("2026-03-09" in self.records.read()["closes"])
        self.save("chat:1", "same_turn")
        self.save("other:2", "other_chat")
        self.refused("text", self.records.save_summary, DAY, " ", "chat:2")
        summary = self.save("chat:2")
        self.assertEqual(summary, {"date": DAY, "text": "Eggs and a run.", "confirmed_at": summary["confirmed_at"],
                                   "totals": {"kcal_eaten": 155, "kcal_burned": 410, "kcal_net": -255,
                                              "protein_g": 12.6, "fat_g": 10.6, "carbs_g": 1.1, "fiber_g": 0,
                                              "estimated": {"eaten": True, "burned": True, "net": True}}})
        self.assertEqual(self.records.read()["day_summary"], [summary])
        self.assertFalse(DAY in self.records.read()["closes"])

    def test_any_change_of_the_day_needs_a_new_recap(self):
        changes = [lambda: self.add("weight", WEIGHT), lambda: self.records.change("w1", {"value": 82.1, "unit": "kg"}),
                   lambda: self.records.change("e1", {"date": "2026-03-09"}), lambda: self.records.delete("f1"),
                   lambda: self.records.set_resting("2026-03-01", 1700), lambda: self.records.set_resting(DAY, 1730),
                   lambda: self.records.delete_resting(DAY), lambda: self.records.set_resting(DAY, None),
                   lambda: self.records.set_targets("2026-03-02", {"fat_g": 60}),
                   lambda: self.records.set_targets(DAY, {"kcal": 2000}), lambda: self.records.set_targets(DAY, {"kcal": None}),
                   lambda: self.records.set_targets(DAY, {"kcal": 1900}), lambda: self.records.delete_targets(DAY, ["kcal"])]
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
        self.records.set_weight_unit("lb")
        self.records.set_targets("2026-03-11", {"kcal": 2000})
        self.records.set_targets(DAY, {"fat_g": 60, "fiber_g": None})   # what holds already
        self.records.delete_targets("2026-03-02", ["fat_g"])
        self.save("chat:5")

    def test_a_new_summary_replaces_the_days_earlier_one(self):
        for turn, text in ((1, "Eggs."), (3, "Eggs and a run.")):
            self.records.open_close(DAY, f"chat:{turn}")
            self.save(f"chat:{turn + 1}", text=text)
        self.assertEqual([s["text"] for s in self.records.read()["day_summary"]], ["Eggs and a run."])

    def test_a_recap_from_another_version_is_out_of_date(self):
        document = self.records.read()
        self.assertNotEqual(store._digest(document, DAY), store._digest({**document, "version": 1}, DAY))


class TheFile(Base):
    def unusable(self, code, act):
        before = self.records.path.read_bytes()
        with self.assertRaises(Unusable) as raised:
            act()
        self.assertEqual(raised.exception.code, code)
        self.assertEqual(self.records.path.read_bytes(), before)
        self.assertEqual(sorted(path.name for path in self.records.folder.iterdir()), ["records.json", "records.lock"])
        return raised.exception.message

    def test_a_file_that_does_not_fit_is_neither_read_nor_written(self):
        document = self.add("food", FOOD) and self.records.read()
        document["food"][0]["type"] = "brunch"
        for text, code, words in (
                (json.dumps(document), "records_invalid",
                 "The records file is not valid and was left as it is: food f1: type must be one of breakfast, lunch, dinner, "
                 "snack, sweets, drink, alcohol. Correct that entry or put back a backup."),
                ("{", "records_invalid", "it is not JSON"), ("[]", "records_invalid", "the file must be an object."),
                ('{"version": 2}', "records_unconverted", "These records are version 2; this app reads version 3. Run `bin/diet convert`"),
                ('{"version": 4}', "records_unconverted", "These records are version 4; this app reads version 3. Update the app.")):
            with self.subTest(text=text[:20]):
                self.records.path.write_text(text)
                for act in (self.records.read, lambda: self.add("food", FOOD), lambda: self.records.delete("f1")):
                    self.assertIn(words, self.unusable(code, act))

    def test_a_change_that_would_break_the_schema_is_not_written(self):
        self.add("food", FOOD)
        def act():
            with self.records._writing() as document:
                document["food"][0]["kcal"] = -5
        self.assertIn("food f1: kcal must be a whole number from 0 to 100000.", self.unusable("records_invalid", act))
        self.assertIsNone(Records(self.home).written)

    def test_a_file_changed_during_a_write_is_not_overwritten(self):
        self.add("food", FOOD)
        other = json.dumps({**self.records.read(), "resting": [{"date": DAY, "kcal": 1700}]})
        with self.assertRaises(Unusable) as raised, self.records._writing() as document:
            document["food"].clear()
            self.records.path.write_text(other)
        self.assertEqual((raised.exception.code, self.records.path.read_text()), ("records_replaced", other))


if __name__ == "__main__":
    unittest.main()
