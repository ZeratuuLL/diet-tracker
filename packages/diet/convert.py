"""``bin/diet convert``: bring an older records file to this version, all of it or nothing.

This is the only code that knows versions 1 to 4, and each goes through the next one in memory. What
version 1 does not say, the type of a food and of some exercises, comes from a file that the person
fills in: ``--list`` prints it with every ``type`` empty. Version 2 has weights and a scan's masses as
entered, in kg or lb; version 3 has them in kilograms, and one unit to show them in. Version 3 has a target for the
calories to eat before exercise; version 4 has the net target, which is that minus the base burn, a rule with every
target, and the unit, the base burn and the targets in a profile; version 5 has the days on which nothing was eaten, none at
first. Each refusal comes before anything is written and
names what is wrong.
"""
import argparse
import copy
import json
import sys
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from filelock import FileLock, Timeout

from . import calc, schema, views
from ..paths import home, write_private
from .schema import KINDS, OLD_TARGET
from .store import Records, Unusable, checked, in_force, read_bytes, replace

_EXERCISE_TYPES = {**{same: same for same in ("walking", "running", "cycling", "swimming", "strength", "other")},
                   "hiking": "walking", "cardio": "other", "yoga": "other", "sports": "other"}
_LATER = ("type", "minutes", "distance", "distance_unit")   # an exercise from before them has none of them
_PARTS = ("version", "next", *KINDS, "day_summary", "targets", "resting", "closes")   # of a file of version 1 or 2
_PARTS_3 = (*_PARTS, "preferences")
_PARTS_4 = ("version", "profile", "next", *KINDS, "day_summary", "closes")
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
    return schema.fault(document, 2, _V2, _across_2, _PARTS, OLD_TARGET)


def _fault_3(document: dict) -> str | None:
    return schema.fault(document, 3, parts=_PARTS_3, targets=OLD_TARGET)


def _fault_4(document: dict) -> str | None:
    return schema.fault(document, 4, parts=_PARTS_4)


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
        yield from schema.series_faults("targets entry", OLD_TARGET, old["targets"])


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
    series = {name: [] for name in OLD_TARGET}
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


def _net(old: dict, day: str) -> int | None:
    """The net target that the calories to eat before exercise of version 3 are on ``day``; None without a base burn."""
    eat, resting = (in_force(old["targets"]["kcal"], day) or {}).get("value"), (in_force(old["resting"], day) or {}).get("kcal")
    return None if eat is None or resting is None else eat - resting


def _starts(entries: list[dict]) -> set[str]:
    return {entry["date"] for entry in entries}


def with_profile(old: dict) -> dict:
    """The version 4 document of a version 3 one. Every day keeps the calories it had to eat: each day on which
    they were set stays an entry, and a change of the base burn adds one when it changes the net. Every target gets
    its usual rule."""
    set_on, entries, before = _starts(old["targets"]["kcal"]), [], None
    for day in sorted(set_on | _starts(old["resting"])):
        net = _net(old, day)
        if day in set_on or net != before:
            entries.append({"date": day, "value": net})
        before = net
    series = {"net_kcal": entries, **{name: old["targets"][name] for name in calc.NUTRIENTS}}
    targets = {name: [{**entry, "rule": schema.usual_rule(name, entry["value"])} for entry in entries] for name, entries in series.items()}
    return {"version": 4, "profile": {"name": None, "weight_unit": old["preferences"]["weight_unit"], "resting": old["resting"], "targets": targets},
            **{part: old[part] for part in ("next", *KINDS, "day_summary", "closes")}}


def _as_version_3(new: dict) -> dict:
    """A version 4 document with its profile back in the parts of version 3, and without the rules."""
    profile = new["profile"]
    targets = {name: [{field: value for field, value in entry.items() if field != "rule"} for entry in entries]
               for name, entries in profile["targets"].items()}
    return {**{part: value for part, value in new.items() if part != "profile"}, "preferences": {"weight_unit": profile["weight_unit"]},
            "resting": profile["resting"], "targets": targets}


def _compare_profile(old: dict, new: dict) -> None:
    """The profile has what version 3 had, no name, and with each target its usual rule."""
    _compare_targets(old, _as_version_3(new))
    if set(new["profile"]) != {"name", "weight_unit", "resting", "targets"} or new["profile"]["name"] is not None:
        raise Refused("The profile would have something that was not in the file.")
    for name, entries in new["profile"]["targets"].items():
        for entry in entries:
            if entry["rule"] != schema.usual_rule(name, entry["value"]):
                raise Refused(f"The {name} target of {entry['date']} would not have its usual rule.")


def _compare_targets(old: dict, new: dict) -> None:
    """The net target follows from what version 3 had on every day on which something starts, it starts on the
    days it must and no other, and nothing else differs. ``new`` is in the form of version 3."""
    entries, set_on, burn_on = new["targets"]["net_kcal"], _starts(old["targets"]["kcal"]), _starts(old["resting"])
    for day in sorted(set_on | burn_on | _starts(entries)):
        if (in_force(entries, day) or {}).get("value") != _net(old, day):
            raise Refused(f"The net target of {day} would not be the calories to eat minus the base burn.")
    changed = {day for day in burn_on - set_on if _net(old, day) != _net(old, (date.fromisoformat(day) - timedelta(days=1)).isoformat())}
    if wrong := _starts(entries) ^ (set_on | changed):
        raise Refused(f"The net target would have an entry too many or too few on {min(wrong)}.")

    def rest(document: dict, name: str) -> dict:
        targets = {other: entries for other, entries in document["targets"].items() if other != name}
        return {**document, "version": None, "targets": targets}
    before, after = rest(old, "kcal"), rest(new, "net_kcal")
    for part in before.keys() | after.keys():
        if part not in before or part not in after or before[part] != after[part]:
            raise Refused(f"{part} would change.")


def with_marks(old: dict) -> dict:
    """The version 5 document of a version 4 one."""
    return {**old, "version": 5, "nothing_eaten": []}


def _compare_marks(old: dict, new: dict) -> None:
    """Nothing is added but the empty list of days, so that no day becomes one on which nothing was eaten."""
    if new != {**old, "version": 5, "nothing_eaten": []}:
        raise Refused("Something else than the empty list of days on which nothing was eaten would change.")


def _told(old: dict, new: dict) -> str:
    """What became of the calories to eat, without a value."""
    set_on, lost, without = _starts(old["targets"]["kcal"]), 0, False
    for day in sorted(set_on | _starts(old["resting"])):
        had = (in_force(old["targets"]["kcal"], day) or {}).get("value") is not None
        lost += (now := had and _net(old, day) is None) and not without
        without = now
    told = (f"Net target entries: {len(set_on)} from calorie target entries, {len(new['profile']['targets']['net_kcal']) - len(set_on)} "
            "added where the base burn changed.")
    if lost:
        told += f" Stretches in which a calorie target had no base burn, which now have no target for calories: {lost}."
        told += " The last one has no end." if without else ""
    return told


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
    if type(version) is not int or version not in (1, 2, 3, 4):
        checked(raw)
        return None
    wrong = next(_faults_1(document), None) if version == 1 else {2: _fault_2, 3: _fault_3, 4: _fault_4}[version](document)
    if wrong:
        raise Refused(f"The version {version} records are not valid: {wrong}")
    return document


def _result(raw: bytes, answers) -> tuple[int, dict, str] | None:
    """The version of the file, its checked document in this one and what to tell of its targets, or None when it is in
    this one already."""
    old = _old(raw)
    if old is None:
        return None
    needed = untyped(old)
    if needed and answers is None:
        counts = [f"{count} {kind}" for kind in ("food", "exercise")
                  if (count := sum(entry["kind"] == kind for entry in needed.values()))]
        raise Refused(f"These records need a type from you: {', '.join(counts)}. `bin/diet convert --list` prints them. Save that "
                      "list beside the records, fill in every type, and run `bin/diet convert --types FILE`.")
    types = chosen(old, answers) if answers is not None else {}
    steps = [(lambda document: typed(document, types), _compare, _fault_2), (in_kilograms, _compare_masses, _fault_3),
             (with_profile, _compare_profile, _fault_4), (with_marks, _compare_marks, schema.fault)]   # from version 1 to 4 to the next
    new, told = old, ""
    for step, compare, fault in steps[old["version"] - 1:]:
        before, new = copy.deepcopy(new), step(new)   # the result shares lists with what the step was given
        compare(before, new)
        if wrong := fault(new):
            raise Refused(f"The result would not be valid: {wrong}")
        if step is with_profile:
            told = f" {_told(before, new)}"
    return old["version"], new, told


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
            version, new, told = result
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
    return f"Converted {', '.join(f'{len(new[kind])} {kind}' for kind in KINDS)}.{told} The old file is {backup.name}, beside the new one."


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
