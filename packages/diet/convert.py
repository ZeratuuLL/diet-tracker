"""``bin/diet convert``: bring an older records file to this version, all of it or nothing.

This is the only code that knows versions 1 and 2. Version 1 goes through version 2 in memory. What
version 1 does not say, the type of a food and of some exercises, comes from a file that the person
fills in: ``--list`` prints it with every ``type`` empty. Version 2 has weights and a scan's masses as
entered, in kg or lb; version 3 has them in kilograms, and one unit to show them in. Each refusal comes
before anything is written and names what is wrong.
"""
import argparse
import copy
import json
import sys
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from filelock import FileLock, Timeout

from . import calc, schema, views
from ..paths import home, write_private
from .schema import KINDS, TARGETS
from .store import Records, Unusable, checked, read_bytes, replace

_EXERCISE_TYPES = {**{same: same for same in ("walking", "running", "cycling", "swimming", "strength", "other")},
                   "hiking": "walking", "cardio": "other", "yoga": "other", "sports": "other"}
_LATER = ("type", "minutes", "distance", "distance_unit")   # an exercise from before them has none of them
_PARTS = tuple(part for part in schema.empty() if part != "preferences")   # of a file of version 1 or 2
_UNIT, _MASS = schema.Choice(("kg", "lb")), schema.Amount(calc.HUNDREDTH, null=True)
# Per kind, the fields of a version 2 record: those of now, but for a weight's and a scan's masses.
_V2 = {**schema.RECORDS,
       "weight": {"date": schema.Date(), "time": schema.Time(null=True), "value": schema.Amount(calc.HUNDREDTH, 0.01), "unit": _UNIT},
       "scan": {"date": schema.Date(), "method": schema.Text(null=True), "unit": schema.Choice(("kg", "lb"), null=True),
                **dict.fromkeys(schema.MEASURES, _MASS), "body_fat_pct": schema.Amount(calc.HUNDREDTH, 0, 100, null=True),
                "note": schema.Text(null=True)}}
# And of a version 1 record: those of version 2, but for the types and an exercise's words and length.
_V1 = {**_V2, "food": {name: field for name, field in schema.RECORDS["food"].items() if name != "type"},
        "exercise": {**{name: schema.RECORDS["exercise"][name] for name in ("date", "time", "minutes", "kcal", "estimated")},
                     "name": schema.Text(), "type": schema.Choice(tuple(_EXERCISE_TYPES), null=True),
                     "distance": schema.Amount(calc.HUNDREDTH, 0.01, null=True),
                     "distance_unit": schema.Choice(("km", "mi"), null=True)}}
_ASKED = ("kind", "date", "time", "name", "kcal")   # what the list shows of a record


class Refused(Exception):
    """Why nothing was converted."""


def _across_2(kind: str, record: dict) -> schema.Invalid | None:
    """``schema.across`` for version 2."""
    if kind != "scan":
        return schema.across(kind, record)
    if all(record[field] is None for field in schema.MEASURES):
        return schema.Invalid("total_mass", f"A scan needs at least one of {', '.join(schema.MEASURES)}.")
    if (record["unit"] is None) == any(record[field] is not None for field in schema.MASSES):
        return schema.Invalid("unit", "unit must be kg or lb with a mass, and null without one.")
    return None


def _fault_2(document: dict) -> str | None:
    return schema.fault(document, 2, _V2, _across_2, _PARTS)


def _faults_1(old: dict) -> Iterator[str]:
    """What is not as version 1 saved it. It is checked before anything is changed, so that nothing
    is lost, repaired or read as something else."""
    yield from schema.object_faults("the file", dict.fromkeys(_PARTS), {"targets": [], "resting": [], **old})
    for kind in KINDS:
        if not isinstance(old[kind], list):
            yield f"{kind} must be a list."
        for place, record in enumerate(old[kind], 1):
            if kind == "exercise" and isinstance(record, dict):
                record = {**dict.fromkeys(_LATER), **record}
            yield from schema.record_faults(kind, place, _V1[kind], record)
            if kind == "exercise" and (record["distance"] is None) != (record["distance_unit"] is None):
                yield f"{schema.named(kind, place, record)}: distance and distance_unit must go together."
    if not isinstance(old.get("targets"), dict) and "targets" in old:
        yield from schema.series_faults("targets entry", schema.TARGET, old["targets"])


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


def typed(old: dict, types: dict[str, str]) -> dict:
    """The version 2 document of a version 1 one; ``types`` is from ``chosen``."""
    return {"version": 2, **{part: old.get(part, []) for part in _PARTS[1:]},
            "food": [_food(record, types[record["id"]]) for record in old["food"]],
            "exercise": [_exercise(record, types.get(record["id"])) for record in old["exercise"]],
            "targets": _series(old.get("targets", []))}


def _shown_unit(old: dict) -> str:
    """The unit in which version 2 shows weights, so that the screens stay as they are; without one, that of its scans."""
    weight = views.latest(old["weight"])
    scan = max((scan for scan in reversed(old["scan"]) if scan["unit"]), key=lambda scan: scan["date"], default=None)
    return (weight or scan or {"unit": "kg"})["unit"]


def _in_kilograms(record: dict) -> dict:
    fields = schema.BODY_MASSES[record["kind"]]
    return {fields.get(name, name): calc.kilograms(value, record["unit"]) if name in fields and value is not None else value
            for name, value in record.items() if name != "unit"}


def in_kilograms(old: dict) -> dict:
    """The version 3 document of a version 2 one."""
    return {**old, "version": 3, "preferences": {"weight_unit": _shown_unit(old)},
            **{kind: [_in_kilograms(record) for record in old[kind]] for kind in schema.BODY_MASSES}}


def _compare_masses(old: dict, new: dict) -> None:
    """Every mass gives the figure it had, in the unit it had, and nothing else differs."""
    for kind, fields in schema.BODY_MASSES.items():
        if len(old[kind]) != len(new[kind]):
            raise Refused(f"The number of {kind} records would change.")
        for before, after in zip(old[kind], new[kind]):
            for name in set(before) - {"unit"}:
                value = after[fields.get(name, name)]
                if name in fields and value is not None:
                    value = calc.rounded(calc.converted(value, "kg", before["unit"]), calc.HUNDREDTH)
                if value != before[name]:
                    raise Refused(f"{kind} {before['id']}: {name} would change.")
    for part in set(old) - {"version", *schema.BODY_MASSES}:
        if old[part] != new[part]:
            raise Refused(f"{part} would change.")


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
    """The older document in the file, valid in its version, or None when it is a valid file of this version."""
    try:
        document = json.loads(raw)
    except ValueError as error:
        raise Refused(f"The records file is not JSON ({error}).") from None
    version = document.get("version") if isinstance(document, dict) else None
    if type(version) is not int or version not in (1, 2):
        checked(raw)
        return None
    wrong = next(_faults_1(document), None) if version == 1 else _fault_2(document)
    if wrong:
        raise Refused(f"The version {version} records are not valid: {wrong}")
    return document


def _result(raw: bytes, answers) -> tuple[int, dict] | None:
    """The version of the file and its checked document in this one, or None when it is in this one already."""
    old = _old(raw)
    if old is None:
        return None
    needed = untyped(old)
    if needed and answers is None:
        counts = [f"{count} {kind}" for kind in ("food", "exercise")
                  if (count := sum(entry["kind"] == kind for entry in needed.values()))]
        raise Refused(f"These records need a type from you: {', '.join(counts)}. `bin/diet convert --list` prints them. Save that "
                      "list beside the records, fill in every type, and run `bin/diet convert --types FILE`.")
    types, second = chosen(old, answers) if answers is not None else {}, old
    if old["version"] == 1:
        before, second = copy.deepcopy(old), typed(old, types)   # the result shares lists with what it is made from
        _compare(before, second)
    wrong = _fault_2(second)
    if not wrong:
        before, new = copy.deepcopy(second), in_kilograms(second)
        _compare_masses(before, new)
        wrong = schema.fault(new)
    if wrong:
        raise Refused(f"The result would not be valid: {wrong}")
    return old["version"], new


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
            result = _result(raw, answers)
            if result is None:
                return done
            version, new = result
            backup = records.path.with_name(f"records.v{version}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json")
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
            old = None if raw is None else _old(raw)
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
