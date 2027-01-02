"""What the records file may hold, version 4: the one definition of every saved field.

``RECORDS`` and the fields below it state each field once: its form, step, range, allowed values
and whether it may be null. The tools build their inputs from them, the store checks with them and
the conversion validates with them. The types of food and exercise come from ``types.json``.

``given`` turns values from a tool into what is saved, or raises ``Invalid``. ``fault`` says what
is wrong with a whole document, which must stand exactly as it is saved.
"""
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from . import calc

VERSION = 5
TYPES = json.loads(Path(__file__).with_name("types.json").read_text(encoding="utf-8"))
STAMP = "%Y-%m-%dT%H:%M:%SZ"   # UTC
_DECIMALS = {calc.WHOLE: "", calc.TENTH: " with at most one decimal", calc.HUNDREDTH: " with at most two decimals",
             calc.THOUSANDTH: " with at most three decimals"}
_BAD = object()


class Invalid(Exception):
    """A value that cannot be saved: which one, and what it must be.

    ``index`` is its place in the list given to ``Records.add_many``.
    """

    def __init__(self, parameter: str, message: str):
        super().__init__(message)
        self.parameter, self.message, self.index = parameter, message, None


@dataclass(frozen=True, kw_only=True)
class Field:
    null: bool = False
    hint: str = ""   # told to a tool after what the value must be

    def given(self, name: str, value):
        """``value`` as it is saved, rounded or trimmed."""
        saved = self._saved_or_null(value)
        if saved is _BAD:
            raise Invalid(name, f"{self._must(name)}{self.hint and ' ' + self.hint}")
        return saved

    def fault(self, name: str, value) -> str | None:
        saved = self._saved_or_null(value)
        return self._must(name) if saved is _BAD or saved != value else None

    def _saved_or_null(self, value):
        if value is None:
            return None if self.null else _BAD
        return self._saved(value)

    def _must(self, name: str) -> str:
        return f"{name} must be {self.words}{' or null' if self.null else ''}."


@dataclass(frozen=True)
class Amount(Field):
    step: Decimal
    least: int | float = 0
    most: int = 100_000   # no single amount comes near it; more is a slip
    unit: str = ""

    def _saved(self, value):
        # The value itself must be in range, not only what it rounds to. As text, so that 0.1 is exactly 0.1.
        if type(value) in (int, float, Decimal) and abs(value) <= self.most and Decimal(str(value)) >= Decimal(str(self.least)):
            return calc.rounded(value, self.step)
        return _BAD

    def fault(self, name: str, value) -> str | None:
        if self.step == calc.WHOLE and type(value) is float:   # 3.0 is 3 but is not written like it
            return self._must(name)
        return super().fault(name, value)

    @property
    def words(self) -> str:
        return (f"a {'whole ' if self.step == calc.WHOLE else ''}number from {self.least} to {self.most}"
                f"{self.unit and ' ' + self.unit}{_DECIMALS[self.step]}")

    def json(self) -> dict:
        return {"type": "number", "minimum": self.least, "maximum": self.most}


@dataclass(frozen=True)
class Choice(Field):
    values: tuple[str, ...]

    def _saved(self, value):
        return value if value in self.values else _BAD

    @property
    def words(self) -> str:
        return f"one of {', '.join(self.values)}"

    def json(self) -> dict:
        return {"type": "string", "enum": list(self.values)}


class Text(Field):
    words = "text that is not empty"

    def _saved(self, value):
        return value.strip() if isinstance(value, str) and value.strip() else _BAD

    def json(self) -> dict:
        return {"type": "string"}


class Flag(Field):
    words = "true or false"

    def _saved(self, value):
        return value if type(value) is bool else _BAD

    def json(self) -> dict:
        return {"type": "boolean"}


class _Written(Field):
    """A text in one ``form`` that ``read`` can read."""

    def _saved(self, value):
        try:
            return value if isinstance(value, str) and self.form.fullmatch(value) and self.read(value) else _BAD
        except ValueError:
            return _BAD

    def json(self) -> dict:
        return {"type": "string"}


class Date(_Written):
    words, form, read = "a calendar date written YYYY-MM-DD", re.compile(r"\d{4}-\d{2}-\d{2}"), date.fromisoformat


class Time(_Written):
    words, form, read = "a 24-hour clock time written HH:MM", re.compile(r"([01]\d|2[0-3]):[0-5]\d"), str


class Stamp(_Written):
    words, form = "a UTC time written YYYY-MM-DDTHH:MM:SSZ", re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")

    def read(self, value: str) -> datetime:
        return datetime.strptime(value, STAMP)


def _one_of(kind: str, hint: str) -> Choice:
    return Choice(tuple(entry["id"] for entry in TYPES[kind]), hint=hint)


MASSES = ("total_mass", "fat_mass", "lean_mass", "bone_mineral_content", "visceral_fat")
MEASURES = ("total_mass", "body_fat_pct", *MASSES[1:])   # of a scan
TARGETS = ("net_kcal", *calc.NUTRIENTS)
WEIGHT_UNIT, NOT_STATED = Choice(("kg", "lb")), "not_stated"   # the second is given for a number without a unit
# A weight's and a scan's amounts as they are given and shown, in a unit beside them, and the fields that hold them.
BODY_MASSES = {"weight": {"value": "kg"}, "scan": {name: f"{name}_kg" for name in MASSES}}
_KCAL, _GRAMS, _MASS = Amount(calc.WHOLE), Amount(calc.TENTH), Amount(calc.THOUSANDTH, unit="kg", null=True)

# Per kind, a record's own fields in the order they are saved.
RECORDS: dict[str, dict[str, Field]] = {
    "food": {
        "date": Date(), "time": Time(null=True), "name": Text(),
        "type": _one_of("food", "Choose by what it was and when it was eaten; food between meals is snack."),
        "kcal": _KCAL, **dict.fromkeys(calc.NUTRIENTS, _GRAMS), "estimated": Flag()},
    "exercise": {
        "date": Date(), "time": Time(null=True),
        "type": _one_of("exercise", "Use other, with the person's words in note, for anything else."),
        "minutes": Amount(calc.WHOLE, 1, null=True),
        "distance_km": Amount(calc.THOUSANDTH, 0.001, unit="km", null=True),
        "steps": Amount(calc.WHOLE, 1, null=True),
        "incline_pct": Amount(calc.TENTH, 0.1, 100, null=True),
        "elevation_gain_m": Amount(calc.WHOLE, 1, unit="m", null=True),
        "pack_weight_kg": Amount(calc.TENTH, 0.1, unit="kg", null=True),
        "intensity": Choice(("easy", "moderate", "hard"), null=True),
        "avg_heart_rate": Amount(calc.WHOLE, 30, 250, null=True),
        "note": Text(null=True), "kcal": _KCAL, "estimated": Flag()},
    "weight": {"date": Date(), "time": Time(null=True), "kg": Amount(calc.THOUSANDTH, 0.001, unit="kg")},
    "scan": {"date": Date(), "method": Text(null=True), "total_mass_kg": _MASS,
             "body_fat_pct": Amount(calc.HUNDREDTH, 0, 100, null=True),
             **{f"{name}_kg": _MASS for name in MASSES[1:]}, "note": Text(null=True)},
}
KINDS = tuple(RECORDS)
# The fields of an exercise that a tool takes under another name, and the units it takes them in.
TAKEN = {"distance_km": ("distance", ("km", "mi", "m", "yd")), "incline_pct": ("incline", ()),
         "elevation_gain_m": ("elevation_gain", ("m", "ft")), "pack_weight_kg": ("pack_weight", ("kg", "lb"))}
TARGET = {"net_kcal": Amount(calc.WHOLE, -100_000, null=True), **dict.fromkeys(calc.NUTRIENTS, Amount(calc.TENTH, 0.1, null=True))}
# Of versions 1 to 3, which had the calories to eat before exercise instead of the net.
OLD_TARGET = {"kcal": Amount(calc.WHOLE, 1, null=True), **{name: TARGET[name] for name in calc.NUTRIENTS}}
EAT_KCAL = Amount(calc.WHOLE, 1)   # calories to eat that are given for a net target; never saved
RULE = Choice(("le", "ge", "eq"), null=True)   # at most, at least or exactly the value of a target, null without one
RESTING = Amount(calc.WHOLE, 1, null=True)
NAME = Text(null=True)

_STAMPS = {"created_at": Stamp(), "updated_at": Stamp()}
_COUNTER = Amount(calc.WHOLE, 1, 10**9)
_TOTALS = {**dict.fromkeys(("kcal_eaten", "kcal_burned", "kcal_net"), Amount(calc.WHOLE, -10**9, 10**9)),
           **dict.fromkeys(calc.NUTRIENTS, Amount(calc.TENTH, 0, 10**9)), "estimated": None}


def empty() -> dict:
    return {"version": VERSION,
            "profile": {"name": None, "weight_unit": "kg", "resting": [], "targets": {name: [] for name in TARGETS}},
            "next": dict.fromkeys(KINDS, 1), **{kind: [] for kind in KINDS}, "nothing_eaten": [], "day_summary": [], "closes": {}}


def usual_rule(name: str, value: int | float | None) -> str | None:
    """The rule of a target for which the person named none."""
    if value is None:
        return None
    return "ge" if name in ("protein_g", "fiber_g") or name == "net_kcal" and value > 0 else "le"


def rule_fault(value: int | float | None, rule: str | None) -> str | None:
    """What is wrong between a target and its rule when each of them is right."""
    if (value is None) != (rule is None):
        return f"rule must be {'null without a value' if value is None else 'one of le, ge, eq with a value'}."
    return "A net target of exactly 0 has no percent. Say at most 0 or at least 0." if value == 0 and rule == "eq" else None


def type_of(kind: str, type_id: str) -> dict:
    """The entry of ``types.json``; ``kind`` is food, exercise or steps."""
    return next(entry for entry in TYPES[kind] if entry["id"] == type_id)


def valid_date(value, parameter: str = "date") -> str:
    return Date().given(parameter, value)


def across(kind: str, record: dict) -> Invalid | None:
    """What is wrong between the fields of a record when each of them is right."""
    if kind == "exercise" and record["type"] == "other" and record["note"] is None:
        return Invalid("note", "other needs note: what it was, in the person's own words.")
    if kind == "scan" and all(record[BODY_MASSES["scan"].get(field, field)] is None for field in MEASURES):
        return Invalid("total_mass", f"A scan needs at least one of {', '.join(MEASURES)}.")
    return None


def in_kilograms(kind: str, item: dict, set_unit: str) -> dict:
    """``item`` with the amounts of ``BODY_MASSES`` in it under their saved names, in kilograms. They come in its
    ``unit``, which is ``set_unit`` when it was not stated."""
    if kind not in BODY_MASSES:
        return item
    saved = dict(item)
    unit = saved.pop("unit", None)
    for name, field in BODY_MASSES[kind].items():
        if name not in saved:
            continue
        value, definition = saved.pop(name), RECORDS[kind][field]
        if value is not None and unit not in (*WEIGHT_UNIT.values, NOT_STATED):
            raise Invalid("unit", f"unit must be {', '.join(WEIGHT_UNIT.values)} or {NOT_STATED}, and goes with {name}.")
        if type(value) in (int, float) and abs(value) <= definition.most:
            value = calc.kilograms(value, set_unit if unit == NOT_STATED else unit)
        saved[field] = definition.given(name, value)
    return saved


def given(kind: str, item: dict) -> dict:
    """A record's own fields as they are saved, from ``item``; what it does not have is null."""
    for name in item:
        if name not in RECORDS[kind]:
            raise Invalid(name, f"A record of {kind} has no {name}.")
    record = {name: field.given(name, item.get(name)) for name, field in RECORDS[kind].items()}
    wrong = across(kind, record)
    if wrong:
        raise wrong
    return record


def fault(document, version: int = VERSION, records: dict = RECORDS, between=across, parts=tuple(empty()),
          targets: dict = TARGET) -> str | None:
    """The first thing in ``document`` that is not as defined here, and where; None when all is. The
    conversion gives what was different in an older ``version``."""
    return next(_faults(document, version, records, between, parts, targets), None)


# Only the first fault is taken from these generators, so what follows a check can rely on it.

def object_faults(what: str, fields: dict[str, Field | None], value) -> Iterator[str]:
    """It must have exactly ``fields``. One that is None here is checked by the caller."""
    if not isinstance(value, dict):
        yield f"{what} must be an object."
    for name in value:
        if name not in fields:
            yield f"{what}: {name} is not a field it can have."
    for name, field in fields.items():
        if name not in value:
            yield f"{what}: {name} is missing."
        if field and (wrong := field.fault(name, value[name])):
            yield f"{what}: {wrong}"


def series_faults(what: str, fields: dict[str, Field], entries) -> Iterator[str]:
    """It must be a list of entries with a date and ``fields``, in order of their dates, one for each date."""
    if not isinstance(entries, list):
        yield f"{what} must be a list."
    before = ""
    for entry in entries:
        which = f"{what} of {entry.get('date') if isinstance(entry, dict) else None}"
        yield from object_faults(which, {"date": Date(), **fields}, entry)
        if entry["date"] <= before:
            yield f"{which}: entries must stand in order of their dates, one for each date."
        before = entry["date"]


def record_faults(kind: str, place: int, fields: dict[str, Field], record) -> Iterator[str]:
    """It must have its ``fields``, an id, its kind and its stamps. ``place`` names one without a usable id."""
    yield from object_faults(named(kind, place, record), {"id": Text(), "kind": Choice((kind,)), **fields, **_STAMPS}, record)


def named(kind: str, place: int, record) -> str:
    usable = isinstance(record, dict) and isinstance(record.get("id"), str)
    return f"{kind} {record['id']}" if usable else f"{kind} number {place} in the list"


def _faults(document, version: int, records: dict, between, parts: tuple[str, ...], targets: dict) -> Iterator[str]:
    yield from object_faults("the file", dict.fromkeys(parts), document)
    if type(document["version"]) is not int or document["version"] != version:
        yield f"version must be {version}."
    # Versions 1 to 3 have what the profile holds beside the records, and no rules.
    profile, ruled = document, "profile" in parts
    if ruled:
        profile = document["profile"]
        yield from object_faults("profile", {"name": NAME, "weight_unit": WEIGHT_UNIT, "resting": None, "targets": None}, profile)
    if "preferences" in parts:
        yield from object_faults("preferences", {"weight_unit": WEIGHT_UNIT}, document["preferences"])
    yield from object_faults("next", dict.fromkeys(KINDS, _COUNTER), document["next"])
    for name in (*KINDS, "day_summary"):
        if not isinstance(document[name], list):
            yield f"{name} must be a list."
    for kind in KINDS:
        ids, below = set(), document["next"][kind]
        for place, record in enumerate(document[kind], 1):
            what = named(kind, place, record)
            yield from record_faults(kind, place, records[kind], record)
            number = re.fullmatch(rf"{kind[0]}([1-9][0-9]*)", record["id"])
            if not number or int(number[1]) >= below:
                yield f"{what}: id must be {kind[0]} and a number below {below}."
            if record["id"] in ids:
                yield f"{what}: id is used twice."
            ids.add(record["id"])
            if wrong := between(kind, record):
                yield f"{what}: {wrong.message}"
    if "nothing_eaten" in parts:
        marked, fed = document["nothing_eaten"], {food["date"] for food in document["food"]}
        yield from series_faults("nothing_eaten", {}, [{"date": day} for day in marked] if isinstance(marked, list) else marked)
        for day in marked:
            if day in fed:
                yield f"nothing_eaten of {day}: the day has a food entry."
    yield from object_faults("targets", dict.fromkeys(targets), profile["targets"])
    for name, value in targets.items():
        what, entries = "net target" if name == "net_kcal" else f"{name} target", profile["targets"][name]
        yield from series_faults(what, {"value": value, **({"rule": RULE} if ruled else {})}, entries)
        for entry in entries if ruled else ():
            if wrong := rule_fault(entry["value"], entry["rule"]):
                yield f"{what} of {entry['date']}: {wrong}"
    yield from series_faults("base burn", {"kcal": RESTING}, profile["resting"])
    days = set()
    for summary in document["day_summary"]:
        what = f"day summary of {summary.get('date') if isinstance(summary, dict) else None}"
        yield from object_faults(what, {"date": Date(), "text": Text(), "totals": None, "confirmed_at": Stamp()}, summary)
        yield from object_faults(f"{what}: totals", _TOTALS, summary["totals"])
        yield from object_faults(f"{what}: estimated", dict.fromkeys(("eaten", "burned", "net"), Flag()), summary["totals"]["estimated"])
        if summary["date"] in days:
            yield f"{what}: there is another one."
        days.add(summary["date"])
    if not isinstance(document["closes"], dict):
        yield "closes must be an object."
    for day, close in document["closes"].items():
        if wrong := Date().fault("its date", day):
            yield f"open recap of {day}: {wrong}"
        yield from object_faults(f"open recap of {day}", {"turn": Text(), "digest": Text()}, close)
