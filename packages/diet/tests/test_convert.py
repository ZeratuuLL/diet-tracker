"""Older records become version 3, whole, or the file stays as it is."""
import contextlib
import io
import json
import os
import shutil
import unittest
from unittest import mock

from filelock import FileLock

from packages.diet import calc, convert, schema
from packages.diet.store import CloseRefused, Records
from packages.paths import HOME_SETTING
from packages.testing import scratch

STAMPS = {"created_at": "2026-03-10T08:10:00Z", "updated_at": "2026-03-10T09:10:00Z"}
DAY = "2026-03-10"
LATER = ("type", "minutes", "distance", "distance_unit")


def food(number, name, time="08:40"):
    return {"id": f"f{number}", "kind": "food", "date": DAY, "time": time, "name": name, "kcal": 155, "protein_g": 12.6,
            "fat_g": 10.6, "carbs_g": 1.1, "fiber_g": 0, "estimated": True, **STAMPS}


def exercise(number, name, *later):
    return {"id": f"e{number}", "kind": "exercise", "date": DAY, "time": None, "name": name, "kcal": 400, "estimated": False,
            **STAMPS, **dict(zip(LATER, later))}


def weight(number, value, unit, date=DAY):
    return {"id": f"w{number}", "kind": "weight", "date": date, "time": "07:30", "value": value, "unit": unit, **STAMPS}


def scan(number, unit, date=DAY, **measures):
    return {"id": f"s{number}", "kind": "scan", "date": date, "method": "DEXA", "unit": unit, **dict.fromkeys(schema.MEASURES),
            **measures, "note": None, **STAMPS}


def second(**changes):
    """Version 2, with weights and scans in both units."""
    return {"version": 2, "next": {"food": 2, "exercise": 2, "weight": 9, "scan": 9},
            "food": [{**food(1, "yogurt"), "type": "breakfast"}],
            "exercise": [{"id": "e1", "kind": "exercise", **dict.fromkeys(schema.RECORDS["exercise"]), "date": DAY, "type": "walking",
                          "kcal": 400, "pack_weight_kg": 9.1, "estimated": False, **STAMPS}],
            "weight": [weight(1, 82.41, "kg"), weight(2, 180.2, "lb", "2026-03-11"), weight(3, 181.65, "lb", "2026-03-01")],
            "scan": [scan(1, "lb", total_mass=180.4, fat_mass=39.6, lean_mass=133.5, visceral_fat=1.09, body_fat_pct=22),
                     scan(2, "kg", "2026-03-20", total_mass=82.81), scan(3, None, body_fat_pct=21.55)],
            "day_summary": [], "targets": {**schema.empty()["targets"], "kcal": [{"date": DAY, "value": 1800}]},
            "resting": [{"date": DAY, "kcal": 1700}], "closes": {DAY: {"turn": "chat:1", "digest": "0f"}}, **changes}


def old():
    """Version 1: one exercise of each old type, one without a type and two from before there were types."""
    types = ("walking", "running", "cycling", "swimming", "strength", "other", "hiking", "cardio", "yoga", "sports")
    return {"version": 1, "next": {"food": 4, "exercise": 14, "weight": 2, "scan": 2},
            "food": [food(1, "yogurt"), food(3, "奶茶", None)],
            "exercise": [*(exercise(n, f"some {type_}", type_, 30, None, None) for n, type_ in enumerate(types, 1)),
                         exercise(11, "3 mile run", "running", None, 3.1, "mi"), exercise(12, "a class"),
                         exercise(13, "stairs", None, 12, None, None)],
            "weight": [weight(1, 82.41, "kg")],
            "scan": [scan(1, "lb", total_mass=185.2)],
            "day_summary": [], "closes": {DAY: {"turn": "chat:1", "digest": "0f"}},
            "targets": [{"date": "2026-03-01", "kcal": 1800, "protein_g": None, "fat_g": None, "carbs_g": None, "fiber_g": 30},
                        {"date": "2026-03-05", "kcal": 1800, "protein_g": None, "fat_g": 60, "carbs_g": None, "fiber_g": 30},
                        {"date": "2026-03-09", "kcal": 1700, "protein_g": None, "fat_g": None, "carbs_g": None, "fiber_g": 30}]}


TYPES = {"f1": "breakfast", "f3": "drink", "e12": "other", "e13": "strength"}


class Convert(unittest.TestCase):
    def setUp(self):
        self.maxDiff = None
        self.home = scratch()
        self.addCleanup(shutil.rmtree, self.home)
        self.records = Records(self.home)
        self.records.folder.mkdir()

    def write(self, document):
        self.records.path.write_text(json.dumps(document, ensure_ascii=False))

    def run_(self, *argv, answers=None):
        if answers is not None:
            path = self.home / "types.json"
            path.write_text(json.dumps(answers))
            argv = ("--types", str(path))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {HOME_SETTING: str(self.home)}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = convert.main(list(argv))
        return status, out.getvalue() + err.getvalue()

    def listed(self):
        return json.loads(self.run_("--list")[1])

    def answers(self):
        return {record_id: {**entry, "type": TYPES[record_id]} for record_id, entry in self.listed().items()}

    def refused(self, *words, answers=None, left=("records.json",)):
        before = self.records.path.read_bytes()
        status, text = self.run_(answers=answers)
        self.assertEqual(status, 1, text)
        for word in words:
            self.assertIn(word, text)
        self.assertEqual(self.records.path.read_bytes(), before)
        self.assertEqual(tuple(sorted(path.name for path in self.records.folder.iterdir())), left)
        self.assertEqual([path.name for path in self.home.iterdir() if path.name not in ("diet", "types.json")], [])

    def test_everything(self):
        document = old()
        self.write(document)
        raw = self.records.path.read_bytes()
        self.assertEqual(self.listed()["f3"], {"kind": "food", "date": DAY, "time": None, "name": "奶茶", "kcal": 155, "type": None})
        self.assertEqual(list(self.listed()), list(TYPES))
        status, text = self.run_(answers=self.answers())
        self.assertEqual(status, 0, text)
        self.assertIn("Converted 2 food, 13 exercise, 1 weight, 1 scan.", text)
        backup, = self.records.folder.glob("records.v1-*.json")
        self.assertIn(backup.name, text)
        self.assertEqual((backup.read_bytes(), backup.stat().st_mode & 0o777), (raw, 0o600))
        new = self.records.read()
        self.assertEqual(new["food"], [{**record, "type": TYPES[record["id"]]} for record in document["food"]])
        for key in ("next", "day_summary", "closes"):
            self.assertEqual(new[key], document[key])
        self.assertEqual((new["version"], new["preferences"], new["weight"][0]["kg"], new["scan"][0]["total_mass_kg"]),
                         (3, {"weight_unit": "kg"}, 82.41, 84.005))
        self.assertEqual([record["type"] for record in new["exercise"]],
                         ["walking", "running", "cycling", "swimming", "strength", "other", "walking", "other", "other", "other",
                          "running", "other", "strength"])
        for before, after in zip(document["exercise"], new["exercise"]):
            self.assertEqual(after, {
                **dict.fromkeys(schema.RECORDS["exercise"]), **{key: before[key] for key in before if key not in ("name", *LATER)},
                "type": after["type"], "minutes": before.get("minutes"), "note": before["name"],
                "distance_km": 4.989 if before["id"] == "e11" else None})
        self.assertEqual(new["resting"], [])
        self.assertEqual({name: [(entry["date"][-2:], entry["value"]) for entry in entries] for name, entries in new["targets"].items()},
                         {"kcal": [("01", 1800), ("09", 1700)], "protein_g": [], "fat_g": [("05", 60), ("09", None)], "carbs_g": [],
                          "fiber_g": [("01", 30)]})
        with self.assertRaises(CloseRefused) as raised:   # a recap from before is asked for again
            self.records.save_summary(DAY, "Yogurt.", "chat:2")
        self.assertEqual(raised.exception.reason, "records_changed")
        status, text = self.run_()
        self.assertEqual((status, text), (0, "These records are version 3 already and valid.\n"))

    def test_version_2(self):
        document = second()
        self.write(document)
        raw, replaced, replace = self.records.path.read_bytes(), [], os.replace
        with mock.patch("os.replace", lambda source, target: (replaced.append(target.name), replace(source, target))):
            status, text = self.run_()
        self.assertEqual(status, 0, text)
        backup, = self.records.folder.glob("records.v2-*.json")
        self.assertIn("Converted 1 food, 1 exercise, 3 weight, 3 scan.", text)
        self.assertIn(backup.name, text)
        self.assertEqual((backup.read_bytes(), replaced[0], replaced.count("records.json")), (raw, backup.name, 1))
        new = self.records.read()
        for part in ("next", "food", "exercise", "day_summary", "targets", "resting", "closes"):
            self.assertEqual(new[part], document[part])
        self.assertEqual(new["preferences"], {"weight_unit": "lb"})
        self.assertEqual([record["kg"] for record in new["weight"]], [82.41, 81.737, 82.395])
        self.assertEqual({**new["weight"][1], "value": 180.2, "unit": "lb"}, {**document["weight"][1], "kg": 81.737})
        self.assertEqual([[record[field] for field in ("total_mass_kg", "fat_mass_kg", "lean_mass_kg", "visceral_fat_kg", "body_fat_pct")]
                          for record in new["scan"]],
                         [[81.828, 17.962, 60.555, 0.494, 22], [82.81, None, None, None, None], [None, None, None, None, 21.55]])
        self.assertEqual(self.run_(), (0, "These records are version 3 already and valid.\n"))
        self.assertEqual(len(list(self.records.folder.glob("records.v*"))), 1)

    def test_the_unit_shown_after_it(self):
        pct = scan(3, None, "2026-03-25", body_fat_pct=21)
        for weights, scans, unit in (
                ([weight(1, 180, "lb"), weight(2, 82, "kg", "2026-03-11")], [scan(1, "lb", "2026-03-20", total_mass=180)], "kg"),
                ([weight(1, 180, "lb")], [scan(1, "kg", "2026-03-20", total_mass=82)], "lb"),
                ([], [scan(1, "kg", total_mass=82), scan(2, "lb", "2026-03-20", fat_mass=40), pct], "lb"),
                ([], [pct], "kg"), ([], [], "kg")):
            with self.subTest(unit=unit, weights=len(weights), scans=len(scans)):
                self.write(second(weight=weights, scan=scans))
                self.assertEqual(self.run_()[0], 0)
                self.assertEqual(self.records.read()["preferences"], {"weight_unit": unit})

        self.write({**old(), "next": dict.fromkeys(schema.KINDS, 3), "food": [], "exercise": [],
                    "weight": [weight(1, 82, "kg"), weight(2, 180.2, "lb", "2026-03-11")]})
        self.assertEqual(self.run_()[0], 0)   # both steps at once, for a version 1 file in which nothing needs a type
        new = self.records.read()
        self.assertEqual((new["preferences"], [record["kg"] for record in new["weight"]]), ({"weight_unit": "lb"}, [82, 81.737]))

    def test_every_figure_of_version_2_comes_back(self):
        for hundredths in range(1, 70000, 7):
            kg = calc.kilograms(hundredths / 100, "lb")
            self.assertEqual(calc.rounded(calc.converted(kg, "kg", "lb"), calc.HUNDREDTH), hundredths / 100)

    def test_what_version_2_does_not_know_is_refused(self):
        for changes, words in (({"weight": [{**weight(1, 82, "kg"), "kg": 82}]}, "weight w1: kg is not a field"),
                               ({"weight": [weight(1, 82.123, "kg")]}, "weight w1: value must be"),
                               ({"weight": [weight(1, 82, "stone")]}, "weight w1: unit must be one of kg, lb"),
                               ({"scan": [scan(1, None, total_mass=82)]}, "scan s1: unit must be kg or lb with a mass"),
                               ({"scan": [scan(1, "kg")]}, "scan s1: A scan needs at least one"),
                               ({"preferences": {"weight_unit": "kg"}}, "the file: preferences is not a field"),
                               ({"targets": []}, "targets must be an object"), ({"resting": None}, "base burn must be a list")):
            with self.subTest(words=words):
                self.write(second(**changes))
                self.refused("The version 2 records are not valid: " + words)

    def test_a_record_lost_in_any_step_is_refused(self):
        """Also one taken out of a list that the step's result shares with what it was given."""
        for document, answers, step, part in ((old(), True, "typed", "closes"), (second(), None, "in_kilograms", "food")):
            self.write(document)
            given, convert_ = self.answers() if answers else None, getattr(convert, step)

            def losing(*arguments):
                new = convert_(*arguments)
                new[part].clear()
                return new
            with self.subTest(step), mock.patch.object(convert, step, losing):
                self.refused(f"{part} would change", "Nothing was changed.", answers=given)

    def test_other_old_shapes(self):
        series = {**schema.empty()["targets"], "kcal": [{"date": DAY, "value": 1800}]}
        for changes, targets, resting in (
                ({"targets": None}, schema.empty()["targets"], []),
                ({"targets": series, "resting": [{"date": DAY, "kcal": 1700}]}, series, [{"date": DAY, "kcal": 1700}])):
            with self.subTest(changes=changes):
                document = {**old(), "food": [], "exercise": [], **changes}
                if changes["targets"] is None:
                    del document["targets"]
                self.write(document)
                self.assertEqual(self.run_()[0], 0)
                self.assertEqual((self.records.read()["targets"], self.records.read()["resting"]), (targets, resting))

    def test_a_types_file_must_be_the_answer_to_this_list(self):
        self.write(old())
        good = self.answers()
        self.refused("2 food, 2 exercise", "--list")
        for change, *words in (
                (lambda a: a.pop("f3"), "f3: not in the types file"), (lambda a: a["f3"].update(type=None), "f3: without a type"),
                (lambda a: a["f3"].pop("type"), "f3: without a type"),
                (lambda a: (a["f1"].update(type="other"), a["f3"].update(type="running")), "f1, f3: a type that is none of breakfast"),
                (lambda a: a["e12"].update(type="yoga"), "e12: a type that is none of walking"),
                (lambda a: a.update(f9=a["f1"]), "f9: in the types file, but no record"),
                (lambda a: a.update(e1=a["e12"]), "e1: in the types file, but no record"),
                (lambda a: a["f1"].update(name="toast"), "f1: not the record the types file was made for"),
                (lambda a: a["f1"].pop("time"), "f1: not the record the types file was made for"),
                (lambda a: a.update(f1="breakfast"), "f1: not the record the types file was made for")):
            with self.subTest(words=words):
                answers = json.loads(json.dumps(good))
                change(answers)
                self.refused(*words, answers=answers)
        self.refused("The types file must be", answers=[])

    def test_what_version_1_does_not_know_is_refused(self):
        def record(kind, **changes):
            return lambda d: d[kind][0].update(changes)
        for change, *words in (
                (record("food", meal="lunch"), "food f1: meal is not a field"), (record("exercise", note="x"), "exercise e1: note is not a field"),
                (record("exercise", type="chess"), "exercise e1: type must be one of"),
                (record("exercise", distance=5), "exercise e1: distance and distance_unit"), (lambda d: d["food"][0].pop("kcal"), "food f1: kcal is missing"),
                (lambda d: d.update(goals=[]), "the file: goals is not a field"), (lambda d: d["targets"][0].update(sugar_g=1), "sugar_g"),
                (record("food", kcal=-1), "food f1: kcal must be"), (record("food", id="f3"), "food f3: id is used twice"),
                (record("weight", value=0), "weight w1: value must be")):
            with self.subTest(words=words):
                document = old()
                change(document)
                self.write(document)
                self.refused(*words, answers={
                    record["id"]: {**{field: record.get(field) for field in ("kind", "date", "time", "name", "kcal")},
                                   "type": TYPES[record["id"]]}
                    for kind in ("food", "exercise") for record in document[kind] if record["id"] in TYPES})

    def test_a_bad_value_of_version_1_is_refused_and_not_repaired(self):
        def put(value, *path):
            def change(document):
                for key in path[:-1]:
                    document = document[key]
                document[path[-1]] = value
            return change
        run, targets = ("exercise", 10), old()["targets"]
        for change, *words in (
                (put([*targets, {**targets[-1], "date": "2026-13-40"}], "targets"), "targets entry of 2026-13-40: date must be"),
                (put([targets[1], targets[0]], "targets"), "targets entry of 2026-03-01: entries must stand in order"),
                (put([{**targets[0], "kcal": "1800"}], "targets"), "targets entry of 2026-03-01: kcal must be"),
                (put([7], "targets"), "targets entry of None must be an object"), (put(None, "targets"), "targets entry must be a list"),
                (put("3.1", *run, "distance"), "exercise e11: distance must be a number"),
                (put("far", *run, "distance"), "exercise e11: distance must be a number"),
                (put(True, *run, "distance"), "exercise e11: distance must be a number"),
                (put(0, *run, "distance"), "exercise e11: distance must be a number"),
                (put("m", *run, "distance_unit"), "exercise e11: distance_unit must be one of km, mi"),
                (put(7, *run, "name"), "exercise e11: name must be text"), (put("", *run, "name"), "exercise e11: name must be text"),
                (put(None, *run, "name"), "exercise e11: name must be text"), (put([], *run, "type"), "exercise e11: type must be"),
                (put("30", *run, "minutes"), "exercise e11: minutes must be"), (put(5.0, *run, "minutes"), "exercise e11: minutes must be"),
                (put({}, "food"), "food must be a list"), (put(None, "scan"), "scan must be a list"),
                (put("x", "food", 0), "food number 1 in the list must be an object"),
                (put(3.0, "next", "food"), "next: food must be a whole number"),
                (put({"turn": "chat:1", "digest": "0f", "date": DAY}, "closes", "someday"), "open recap of someday: its date")):
            with self.subTest(words=words):
                document = old()
                change(document)
                self.write(document)
                self.refused(*words, answers={
                    record["id"]: {**{field: record.get(field) for field in ("kind", "date", "time", "name", "kcal")},
                                   "type": TYPES[record["id"]]}
                    for record in (*old()["food"], *old()["exercise"]) if record["id"] in TYPES})

    def test_other_files(self):
        self.write({**schema.empty(), "food": [{}]})
        self.refused("food number 1 in the list: id is missing")
        self.write({"version": 4})
        self.refused("version 4", "Update the app")
        self.records.path.write_text("{")
        self.refused("not JSON")
        self.records.path.write_text("")
        self.refused("not JSON")
        self.assertEqual(self.run_("--list")[0], 1)
        self.records.path.unlink()
        self.assertEqual(self.run_(), (0, "There are no records to convert.\n"))
        self.assertEqual(list(self.records.folder.iterdir()), [])

    def test_the_server_must_be_stopped(self):
        self.write(old())
        answers = self.answers()
        with FileLock(self.home / "server.lock"):
            status, text = self.run_(answers=answers)
        self.assertEqual(status, 1)
        self.assertIn("The server is running", text)
        self.assertEqual([path.name for path in self.records.folder.iterdir()], ["records.json"])

    def test_a_failed_replacement_keeps_the_file_and_the_backup(self):
        self.write(old())
        answers, raw, replace = self.answers(), self.records.path.read_bytes(), os.replace
        for failing in ("records.v1-", "records.json"):
            def fail(source, target):
                if target.name.startswith(failing):
                    raise OSError("disk full")
                replace(source, target)
            with mock.patch("os.replace", fail):
                status, text = self.run_(answers=answers)
            self.assertEqual((status, self.records.path.read_bytes()), (1, raw))
            self.assertIn("disk full", text)
            if failing == "records.v1-":
                self.assertEqual(sorted(path.name for path in self.records.folder.iterdir()), ["records.json", "records.lock"])
        backup, = self.records.folder.glob("records.v1-*")
        self.assertIn(f"The backup {backup.name} stays.", text)
        self.assertEqual(backup.read_bytes(), raw)
        self.assertEqual(sorted(path.name for path in self.records.folder.iterdir()), ["records.json", "records.lock", backup.name])


if __name__ == "__main__":
    unittest.main()
