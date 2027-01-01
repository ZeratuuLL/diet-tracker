"""Version 1 records become version 2, whole, or the file stays as it is."""
import contextlib
import io
import json
import os
import shutil
import unittest
from unittest import mock

from filelock import FileLock

from packages.diet import convert, schema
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


def old():
    """One exercise of each old type, one without a type and two from before there were types."""
    types = ("walking", "running", "cycling", "swimming", "strength", "other", "hiking", "cardio", "yoga", "sports")
    return {"version": 1, "next": {"food": 4, "exercise": 14, "weight": 2, "scan": 2},
            "food": [food(1, "yogurt"), food(3, "奶茶", None)],
            "exercise": [*(exercise(n, f"some {type_}", type_, 30, None, None) for n, type_ in enumerate(types, 1)),
                         exercise(11, "3 mile run", "running", None, 3.1, "mi"), exercise(12, "a class"),
                         exercise(13, "stairs", None, 12, None, None)],
            "weight": [{"id": "w1", "kind": "weight", "date": DAY, "time": "07:30", "value": 82.41, "unit": "kg", **STAMPS}],
            "scan": [{"id": "s1", "kind": "scan", "date": DAY, "method": "DEXA", "unit": "lb", **dict.fromkeys(schema.MEASURES),
                      "total_mass": 185.2, "note": None, **STAMPS}],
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
        for key in ("next", "weight", "scan", "day_summary", "closes"):
            self.assertEqual(new[key], document[key])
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
        self.assertEqual((status, text), (0, "These records are version 2 already and valid.\n"))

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
                (record("food", meal="lunch"), "food f1: meal is not known"), (record("exercise", note="x"), "exercise e1: note is not known"),
                (record("exercise", type="chess"), "exercise e1: type chess is not known"),
                (record("exercise", distance=5), "exercise e1: its distance"), (lambda d: d["food"][0].pop("kcal"), "food f1: kcal is missing"),
                (lambda d: d.update(goals=[]), "The file: goals is not known"), (lambda d: d["targets"][0].update(sugar_g=1), "sugar_g"),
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

    def test_other_files(self):
        self.write({**schema.empty(), "food": [{}]})
        self.refused("food number 1 in the list: id is missing")
        self.write({"version": 3})
        self.refused("version 3", "Update the app")
        self.records.path.write_text("{")
        self.refused("not JSON")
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
