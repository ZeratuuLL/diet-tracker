"""The diet records: one JSON document, ``<home>/diet/records.json``.

A write takes ``records.lock``, reads the document, changes it and replaces the file
whole, so several tool servers can write and a reader, which takes no lock, always sees
a complete document. IDs are a kind letter and a counter and are never used twice.

A day summary needs two chat turns: ``open_close`` when a recap is shown, then
``save_summary`` in a later turn of the same chat, with the day's records unchanged.
The store cannot know whether the person confirmed; the assistant judges that.

The calorie budget and the daily targets are entries by date in ``targets``, the resting burn
is one in ``resting``. Each holds from its day until the next entry, so a change never alters
how an earlier day looks. Only a resting burn can also start on an earlier day.
"""
import hashlib
import json
import math
import re
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from filelock import FileLock

from . import calc
from ..paths import private_dir, write_private

KINDS = ("food", "exercise", "weight", "scan")
MASSES = ("total_mass", "fat_mass", "lean_mass", "bone_mineral_content", "visceral_fat")
MEASURES = ("total_mass", "body_fat_pct", *MASSES[1:])   # of a scan
TARGETS = ("kcal", *calc.NUTRIENTS)   # the calorie budget and the daily targets
# The types of an exercise, and what else than its name says belongs to one. The only list of them.
EXERCISE_TYPES = {
    "walking": "", "running": "", "hiking": "", "cycling": "", "swimming": "", "strength": "",
    "cardio": "HIIT, rowing machine, elliptical, stairs, dance class", "yoga": "also stretching and pilates",
    "sports": "ball games, racket sports, climbing, martial arts, skiing", "other": "anything else, or unclear"}
_DISTANCE = ("distance", "distance_unit")   # both or neither
# Fields that records saved before them do not have. They are read as null.
_LATER = {"exercise": ("type", "minutes", *_DISTANCE)}
_MOST = 100_000   # no single amount comes near it; more is a slip
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


class Invalid(Exception):
    """A value that cannot be saved: which one, and what it must be.

    ``index`` is its place in the list given to ``add_many``.
    """

    def __init__(self, parameter: str, message: str):
        super().__init__(message)
        self.parameter, self.message, self.index = parameter, message, None


class NotFound(Exception):
    """No record has this ID."""


class CloseRefused(Exception):
    """A day summary that may not be saved, and why.

    ``reason`` is ``no_recap`` (none was shown), ``same_turn`` (the person has not answered it),
    ``other_chat`` (it was shown in another chat) or ``records_changed`` (it is out of date).
    """

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def empty() -> dict:
    return {"version": 1, "next": dict.fromkeys(KINDS, 1), **{kind: [] for kind in KINDS},
            "day_summary": [], "targets": [], "resting": [], "closes": {}}


def _amount(item: dict, field: str, step: Decimal, most: int = _MOST) -> int | float:
    value = item.get(field)
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= most:
        raise Invalid(field, f"{field} must be a number from 0 to {most}.")
    return calc.rounded(value, step)


def _text(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise Invalid(field, f"{field} must be text that is not empty.")
    return value.strip()


def _unit(item: dict) -> str:
    if item.get("unit") not in ("kg", "lb"):
        raise Invalid("unit", "unit must be kg or lb.")
    return item["unit"]


def _estimated(item: dict) -> bool:
    if type(item.get("estimated")) is not bool:
        raise Invalid("estimated", "estimated must be true or false.")
    return item["estimated"]


def valid_date(value, parameter: str = "date") -> str:
    try:
        if isinstance(value, str) and _DATE.fullmatch(value):
            return date.fromisoformat(value).isoformat()
    except ValueError:
        pass
    raise Invalid(parameter, f"{parameter} must be a calendar date written YYYY-MM-DD.")


def _time(item: dict) -> str | None:
    value = item.get("time")
    if value is not None and not (isinstance(value, str) and _TIME.fullmatch(value)):
        raise Invalid("time", "time must be a 24-hour clock time written HH:MM.")
    return value


def _food(item: dict) -> dict:
    return {"date": valid_date(item.get("date")), "time": _time(item), "name": _text(item.get("name"), "name"),
            "kcal": _amount(item, "kcal", calc.WHOLE),
            **{field: _amount(item, field, calc.TENTH) for field in calc.NUTRIENTS},
            "estimated": _estimated(item)}


def _stated(item: dict, field: str, step: Decimal) -> int | float | None:
    """An amount kept only as stated: more than 0 and never rounded; None when not given."""
    if item.get(field) is None:
        return None
    value = _amount(item, field, step)
    if not value or value != item[field]:
        kind = "whole number" if step == calc.WHOLE else "number with at most one decimal"
        raise Invalid(field, f"{field} must be a {kind} more than 0. An amount stated otherwise stays in the name only.")
    return value


def _need_type(kind: str, given: dict) -> None:
    """Only an exercise saved before there were types has none."""
    if kind == "exercise" and given.get("type") not in EXERCISE_TYPES:
        raise Invalid("type", f"type must be one of {', '.join(EXERCISE_TYPES)}.")


def _exercise(item: dict) -> dict:
    distance, unit = _stated(item, "distance", calc.TENTH), item.get("distance_unit")
    if distance is None and unit is not None:
        raise Invalid("distance", "distance and distance_unit go together: give both or neither.")
    if distance is not None and unit not in ("km", "mi"):
        raise Invalid("distance_unit", "distance_unit must be km or mi, and goes with distance.")
    return {"date": valid_date(item.get("date")), "time": _time(item), "name": _text(item.get("name"), "name"),
            "type": item["type"], "minutes": _stated(item, "minutes", calc.WHOLE), "distance": distance,
            "distance_unit": unit, "kcal": _amount(item, "kcal", calc.WHOLE), "estimated": _estimated(item)}


def _weight(item: dict) -> dict:
    value = _amount(item, "value", calc.HUNDREDTH)
    if not value:
        raise Invalid("value", "value must be more than 0.")
    return {"date": valid_date(item.get("date")), "time": _time(item), "value": value, "unit": _unit(item)}


def _scan(item: dict) -> dict:
    """What was not given is null. Without a mass there is nothing in a unit, so the unit is null too."""
    measures = {field: None if item.get(field) is None else
                _amount(item, field, calc.HUNDREDTH, 100 if field == "body_fat_pct" else _MOST) for field in MEASURES}
    if all(value is None for value in measures.values()):
        raise Invalid("total_mass", f"A scan needs at least one of {', '.join(MEASURES)}.")
    texts = {field: None if item.get(field) is None else _text(item[field], field) for field in ("method", "note")}
    return {"date": valid_date(item.get("date")), "method": texts["method"],
            "unit": _unit(item) if any(measures[field] is not None for field in MASSES) else None,
            **measures, "note": texts["note"]}


# Per kind, the function that checks a record's own fields and returns them as they are saved.
_CHECKED = {"food": _food, "exercise": _exercise, "weight": _weight, "scan": _scan}
_FIXED = ("id", "kind", "created_at", "updated_at")   # not a record's own fields


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _find(document: dict, record_id: str) -> tuple[list[dict], int]:
    """The list that holds the record, and its place there."""
    for kind in KINDS:
        for index, record in enumerate(document[kind]):
            if record["id"] == record_id:
                return document[kind], index
    raise NotFound(record_id)


def completed(kind: str, record: dict) -> dict:
    """The record with null for each field that did not exist yet when it was saved."""
    return {**dict.fromkeys(_LATER.get(kind, ())), **record}


def on_day(document: dict, kind: str, day: str) -> list[dict]:
    return [record for record in document[kind] if record["date"] == day]


def in_force(document: dict, series: str, day: str) -> dict | None:
    """The entry of ``targets`` or ``resting`` that holds on ``day``: the last one dated on or before it."""
    entries = [entry for entry in document.get(series, []) if entry["date"] <= day]   # in date order
    return entries[-1] if entries else None


def _put(document: dict, series: str, entry: dict) -> None:
    """Save ``entry`` in its place by date, instead of one of the same date."""
    others = [other for other in document.get(series, []) if other["date"] != entry["date"]]
    document[series] = sorted([*others, entry], key=lambda other: other["date"])


def _set_or_removed(changes: dict, name: str) -> int | float | None:
    if changes[name] is None:
        return None
    value = _amount(changes, name, calc.WHOLE if name == "kcal" else calc.TENTH)
    if not value:
        raise Invalid(name, f"{name} must be more than 0; null removes it.")
    return value


def _digest(document: dict, day: str) -> str:
    """Changes whenever a record that the day's recap shows does, or the resting burn it counts."""
    recapped = [on_day(document, kind, day) for kind in ("food", "exercise", "weight")]
    recapped.append((in_force(document, "resting", day) or {}).get("kcal"))
    return hashlib.sha256(json.dumps(recapped, sort_keys=True).encode()).hexdigest()


class Records:
    def __init__(self, home: Path):
        self.folder = Path(home) / "diet"
        self.path = self.folder / "records.json"

    def read(self) -> dict:
        """The whole document; an empty one, with nothing created, when nothing was saved yet."""
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return empty()

    @contextmanager
    def _writing(self):
        """The document to change; it is saved when the block ends without an error."""
        private_dir(self.folder)
        with FileLock(self.folder / "records.lock", mode=0o600):
            document = self.read()
            yield document
            write_private(self.path, json.dumps(document, ensure_ascii=False, allow_nan=False))

    def add_many(self, kind: str, items: list[dict]) -> list[dict]:
        """Save every item, or none when one is ``Invalid``; returns the saved records."""
        checked = []
        for index, item in enumerate(items):
            try:
                _need_type(kind, item)
                checked.append(_CHECKED[kind](item))
            except Invalid as error:
                error.index = index
                raise
        now = _now()
        with self._writing() as document:
            saved = []
            for fields in checked:
                saved.append({"id": f"{kind[0]}{document['next'][kind]}", "kind": kind, **fields,
                              "created_at": now, "updated_at": now})
                document["next"][kind] += 1
            document[kind].extend(saved)
        return saved

    def change(self, record_id: str, changes: dict) -> dict:
        """Change some of a record's own fields; returns the record as it is now saved."""
        with self._writing() as document:
            records, index = _find(document, record_id)
            record = completed(records[index]["kind"], records[index])
            fields = [field for field in record if field not in _FIXED]
            if not changes:
                raise Invalid("changes", f"changes must name at least one of {', '.join(fields)}.")
            for field in changes:
                if field not in fields:
                    raise Invalid(field, f"A {record['kind']} record has no {field}; it has {', '.join(fields)}.")
            if "type" in changes:
                _need_type(record["kind"], changes)
            if any(field in changes for field in _DISTANCE):
                changes = {**dict.fromkeys(_DISTANCE), **changes}
            records[index] = {**record, **_CHECKED[record["kind"]]({**record, **changes}), "updated_at": _now()}
            return records[index]

    def delete(self, record_id: str) -> dict:
        """Remove a record; returns it as it was."""
        with self._writing() as document:
            records, index = _find(document, record_id)
            return records.pop(index)

    def open_close(self, date: str, turn: str) -> None:
        """Note that ``turn`` shows the recap of ``date`` as its records are now."""
        day = valid_date(date)
        with self._writing() as document:
            document["closes"][day] = {"turn": turn, "digest": _digest(document, day)}

    def close_open(self, date: str) -> bool:
        """Whether a recap of ``date`` was shown and no summary saved since."""
        return date in self.read()["closes"]

    def save_summary(self, date: str, text: str, turn: str) -> dict:
        """Save the day's summary with its totals, or raise ``CloseRefused``. It replaces an earlier one."""
        day, text = valid_date(date), _text(text, "text")
        with self._writing() as document:
            shown = document["closes"].get(day)
            if shown is None:
                raise CloseRefused("no_recap")
            if shown["turn"] == turn:
                raise CloseRefused("same_turn")
            if shown["turn"].rpartition(":")[0] != turn.rpartition(":")[0]:
                raise CloseRefused("other_chat")
            if shown["digest"] != _digest(document, day):
                raise CloseRefused("records_changed")
            summary = {"date": day, "text": text,
                       "totals": calc.totals(on_day(document, "food", day), on_day(document, "exercise", day)),
                       "confirmed_at": _now()}
            document["day_summary"] = [s for s in document["day_summary"] if s["date"] != day] + [summary]
            del document["closes"][day]
            return summary

    def set_targets(self, date: str, changes: dict) -> dict:
        """Set the calorie budget and targets from ``date`` on, null removing one; returns that day's entry.

        One not in ``changes`` keeps the value in force that day. The entry replaces one of the same date.
        """
        day = valid_date(date)
        checked = {name: _set_or_removed(changes, name) for name in TARGETS if name in changes}
        if not checked:
            raise Invalid("targets", f"Give at least one of {', '.join(TARGETS)}.")
        with self._writing() as document:
            before = in_force(document, "targets", day) or {}
            entry = {"date": day, **{name: checked[name] if name in checked else before.get(name) for name in TARGETS}}
            _put(document, "targets", entry)
            return entry

    def set_resting(self, date: str, kcal: int | float | None) -> list[dict]:
        """Set the calories burned at rest per day from ``date`` on, None for none; returns every entry.

        It holds until the next later entry and replaces one of the same date.
        """
        entry = {"date": valid_date(date), "kcal": _set_or_removed({"kcal": kcal}, "kcal")}
        with self._writing() as document:
            _put(document, "resting", entry)
            return document["resting"]

    def delete_resting(self, date: str) -> list[dict]:
        """Remove the entry of ``date``, so that the one before it holds on; returns the entries left."""
        day = valid_date(date)
        with self._writing() as document:
            entries = document.get("resting", [])
            left = [entry for entry in entries if entry["date"] != day]
            if len(left) == len(entries):
                starts = ", ".join(entry["date"] for entry in entries) or "none"
                raise Invalid("date", f"No resting burn entry starts on {day}. Start dates: {starts}.")
            document["resting"] = left
            return left
