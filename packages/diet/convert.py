"""``bin/diet convert``: bring a version 1 records file to version 2, all of it or nothing.

This is the only code that knows version 1. What version 1 does not say, the type of a food and of
some exercises, comes from a file that the person fills in: ``--list`` prints it with every ``type``
empty. Each refusal comes before anything is written and names what is wrong.
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from filelock import FileLock, Timeout

from . import calc, schema
from ..paths import home, write_private
from .schema import KINDS, TARGETS
from .store import Records, Unusable, checked, read_bytes, replace

_STAMPED = ("id", "kind", "date", "created_at", "updated_at")
# Per kind, the fields a version 1 record must have, and those an exercise may not have yet.
_FIELDS = {
    "food": {*_STAMPED, "time", "name", "kcal", *calc.NUTRIENTS, "estimated"},
    "exercise": {*_STAMPED, "time", "name", "kcal", "estimated"},
    "weight": {*_STAMPED, "time", "value", "unit"},
    "scan": {*_STAMPED, "method", "unit", *schema.MEASURES, "note"}}
_LATER_FIELDS = {"exercise": {"type", "minutes", "distance", "distance_unit"}}
_LATER_KEYS = {"targets", "resting"}
_EXERCISE_TYPES = {**{same: same for same in ("walking", "running", "cycling", "swimming", "strength", "other")},
                   "hiking": "walking", "cardio": "other", "yoga": "other", "sports": "other"}
_ASKED = ("kind", "date", "time", "name", "kcal")   # what the list shows of a record


class Refused(Exception):
    """Why nothing was converted."""


def _known(what: str, value, must: set, may: set = frozenset()) -> None:
    if not isinstance(value, dict):
        raise Refused(f"{what} is not an object.")
    for names, wrong in ((must - set(value), "is missing"), (set(value) - must - may, "is not known to version 1")):
        if names:
            raise Refused(f"{what}: {', '.join(sorted(names))} {wrong}.")


def _check_old(old: dict) -> None:
    """Every field of version 1 must be one this module knows, so that none is lost unseen."""
    _known("The file", old, set(schema.empty()) - _LATER_KEYS, _LATER_KEYS)
    for kind in KINDS:
        for record in old[kind]:
            what = f"{kind} {record.get('id') if isinstance(record, dict) else record}"
            _known(what, record, _FIELDS[kind], _LATER_FIELDS.get(kind, set()))
            if kind == "exercise":
                if record.get("type") is not None and record["type"] not in _EXERCISE_TYPES:
                    raise Refused(f"{what}: type {record['type']} is not known to version 1.")
                if (record.get("distance") is None) != (record.get("distance_unit") is None) or record.get("distance_unit") not in (
                        None, "km", "mi"):
                    raise Refused(f"{what}: its distance needs a number and the unit km or mi.")
    if isinstance(old.get("targets"), list):
        for entry in old["targets"]:
            _known("An entry of targets", entry, {"date", *TARGETS})


def untyped(old: dict) -> dict[str, dict]:
    """What needs a type from the person, as the file to fill in."""
    return {record["id"]: {**{field: record[field] for field in _ASKED}, "type": None}
            for kind in ("food", "exercise") for record in old[kind] if record.get("type") is None}


def chosen(old: dict, answers) -> dict[str, str]:
    """The type of each record that needs one, from the filled-in file, which must fit these records exactly."""
    asked = untyped(old)
    if not isinstance(answers, dict):
        raise Refused("The types file must be the list of `bin/diet convert --list` with every type filled in.")
    answers = {record_id: entry if isinstance(entry, dict) else {} for record_id, entry in answers.items()}
    both = [record_id for record_id in asked if record_id in answers]
    typed = [record_id for record_id in both if answers[record_id].get("type") is not None]
    for wrong, ids in (
            ("not in the types file, but without a type", [i for i in asked if i not in answers]),
            ("in the types file, but no record that needs a type", [i for i in answers if i not in asked]),
            ("not the record the types file was made for; list them again",
             [i for i in both if any(field not in answers[i] or answers[i][field] != asked[i][field] for field in _ASKED)]),
            ("without a type in the types file", [i for i in both if i not in typed]),
            *((f"a type that is none of {', '.join(schema.RECORDS[kind]['type'].values)}",
               [i for i in typed if asked[i]["kind"] == kind and schema.RECORDS[kind]["type"].fault("type", answers[i]["type"])])
              for kind in ("food", "exercise"))):
        if ids:
            raise Refused(f"{', '.join(ids)}: {wrong}.")
    return {record_id: answers[record_id]["type"] for record_id in asked}


def _series(saved: dict | list) -> dict:
    """The older list has entries that state all five, with those not changed on that day copied. So a
    value like the one before it, or a null before any, is treated as copied."""
    if isinstance(saved, dict):
        return saved
    series = {name: [] for name in TARGETS}
    for entry in saved:
        for name, entries in series.items():
            if entry[name] != (entries[-1]["value"] if entries else None):
                entries.append({"date": entry["date"], "value": entry[name]})
    return series


def _exercise(record: dict, type_: str | None) -> dict:
    distance = record.get("distance")
    known = {**record, "type": type_ or _EXERCISE_TYPES[record["type"]], "note": record["name"],
             "distance_km": None if distance is None else
             calc.rounded(calc.converted(distance, record["distance_unit"], "km"), calc.THOUSANDTH)}
    return {"id": record["id"], "kind": record["kind"], **{field: known.get(field) for field in schema.RECORDS["exercise"]},
            "created_at": record["created_at"], "updated_at": record["updated_at"]}


def _food(record: dict, type_: str) -> dict:
    return {field: type_ if field == "type" else record[field]
            for field in ("id", "kind", *schema.RECORDS["food"], "created_at", "updated_at")}


def converted(old: dict, types: dict[str, str]) -> dict:
    """The version 2 document; ``types`` is from ``chosen``."""
    return {**schema.empty(), **old, "version": schema.VERSION,
            "food": [_food(record, types[record["id"]]) for record in old["food"]],
            "exercise": [_exercise(record, types.get(record["id"])) for record in old["exercise"]],
            "targets": _series(old.get("targets", []))}


def _compare(old: dict, new: dict) -> None:
    """Every record is in its place with what it had; only its type, and an exercise's words and length, moved."""
    for kind in KINDS:
        if len(old[kind]) != len(new[kind]):
            raise Refused(f"The number of {kind} records would change.")
        for before, after in zip(old[kind], new[kind]):
            moved = {"name": "note"} if kind == "exercise" else {}
            for field in set(before) - ({"type", "distance", "distance_unit"} if kind == "exercise" else set()):
                if before[field] != after[moved.get(field, field)]:
                    raise Refused(f"{kind} {before['id']}: {field} would change.")
    for key in set(old) - {"version", "targets", *KINDS}:
        if old[key] != new[key]:
            raise Refused(f"{key} would change.")


def _old(raw: bytes) -> dict | None:
    """The version 1 document in the file, or None when it is a valid file of this version."""
    try:
        document = json.loads(raw)
    except ValueError as error:
        raise Refused(f"The records file is not JSON ({error}).") from None
    if not isinstance(document, dict) or type(document.get("version")) is not int or document["version"] != 1:
        checked(raw)
        return None
    _check_old(document)
    return document


def _result(raw: bytes, answers) -> dict | None:
    """The checked version 2 document, or None when the file is one already."""
    old = _old(raw)
    if old is None:
        return None
    needed = untyped(old)
    if needed and answers is None:
        counts = [f"{count} {kind}" for kind in ("food", "exercise")
                  if (count := sum(entry["kind"] == kind for entry in needed.values()))]
        raise Refused(f"These records need a type from you: {', '.join(counts)}. `bin/diet convert --list` prints them. Save that "
                      "list beside the records, fill in every type, and run `bin/diet convert --types FILE`.")
    new = converted(old, chosen(old, answers) if answers is not None else {})
    _compare(old, new)
    wrong = schema.fault(new)
    if wrong:
        raise Refused(f"The result would not be valid: {wrong}")
    return new


def convert(folder: Path, answers) -> str:
    """Convert the records under ``folder``; returns what to tell the person."""
    records, done = Records(folder), f"These records are version {schema.VERSION} already and valid."
    raw = read_bytes(records.path)
    if raw is None:
        return "There are no records to convert."
    if _result(raw, answers) is None:   # every refusal comes here, before even a lock file is made
        return done
    try:
        with FileLock(folder / "server.lock", mode=0o600, timeout=0), FileLock(records.folder / "records.lock", mode=0o600):
            raw = read_bytes(records.path)
            new = _result(raw, answers)
            if new is None:
                return done
            backup = records.path.with_name(f"records.v1-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json")
            try:
                write_private(backup, raw)
            except OSError as error:
                backup.with_name(f"{backup.name}.tmp").unlink(missing_ok=True)
                raise Refused(f"The backup could not be written: {error}") from None
            try:
                replace(records.path, raw, new)
            except (OSError, Unusable) as error:
                raise Refused(f"The records file was not replaced: {error} The backup {backup.name} stays.") from None
    except Timeout:
        raise Refused("The server is running on these records. Stop it and run this again.") from None
    return f"Converted {', '.join(f'{len(new[kind])} {kind}' for kind in KINDS)}. The old file is {backup.name}, beside the new one."


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="bin/diet convert", description="Convert older saved records to this version. Stop "
                                     "the server first. It keeps a backup and changes nothing unless it can convert everything.")
    way = parser.add_mutually_exclusive_group()
    way.add_argument("--list", action="store_true", help="only print the records that need a type from you, as JSON")
    way.add_argument("--types", metavar="FILE", type=Path, help="that list with every type filled in")
    args = parser.parse_args(argv)
    try:
        if args.list:
            raw = read_bytes(Records(home()).path)
            old = raw and _old(raw)
            print(json.dumps(untyped(old) if old else {}, ensure_ascii=False, indent=1))
            return 0
        try:
            answers = None if args.types is None else json.loads(args.types.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise Refused(f"The types file cannot be read: {error}") from None
        print(convert(home(), answers))
        return 0
    except (Refused, Unusable) as error:
        print(f"{error}\nNothing was changed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
