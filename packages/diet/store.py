"""The diet records: one JSON document, ``<home>/diet/records.json``.

A write takes ``records.lock``, reads the document, changes it and replaces the file
whole, so several tool servers can write and a reader, which takes no lock, always sees
a complete document. IDs are a kind letter and a counter and are never used twice.

``schema`` says what the document may hold. Every read and every write checks all of it, and
a file that does not fit is left as it is: nothing here repairs, skips or overwrites.

A day summary needs two chat turns: ``open_close`` when a recap is shown, then
``save_summary`` in a later turn of the same chat, with the day's records unchanged.
The store cannot know whether the person confirmed; the assistant judges that.

The net target, each nutrient's target and the base burn are series of entries by date, in
the ``targets`` and ``resting`` of the ``profile``. An entry holds from its day until the next one of its series, so a
change alters no day before the one it starts on, which can be any day, also a past one.

``nothing_eaten`` is the days on which the person ate nothing, as they said. Such a day has no food record: saving one
for it takes the mark off in the same write.
"""
import hashlib
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from filelock import FileLock

from . import calc, dates, schema
from .schema import KINDS, TARGETS, VERSION, Invalid, valid_date
from ..paths import private_dir, write_private


class Unusable(Exception):
    """The records file cannot be read or written as it is. ``code`` is ``records_unconverted`` (another
    version), ``records_invalid`` (it does not fit the schema) or ``records_replaced`` (something else
    changed it during a write)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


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


_FIXED = ("id", "kind", "created_at", "updated_at")   # not a record's own fields


def read_bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def checked(raw: bytes) -> dict:
    """The document in the file's bytes, or ``Unusable``."""
    try:
        document = json.loads(raw)
    except ValueError as error:
        wrong = f"it is not JSON ({error})."
    else:
        version = document.get("version") if isinstance(document, dict) else None
        if type(version) is int and version != VERSION:
            raise Unusable("records_unconverted", f"These records are version {version}; this app reads version {VERSION}. " + (
                "Run `bin/diet convert` on the computer that holds them. It keeps a backup and changes nothing unless it "
                "can convert everything." if version < VERSION else "Update the app."))
        wrong = schema.fault(document)
    if wrong:
        raise Unusable("records_invalid", f"The records file is not valid and was left as it is: {wrong} Correct that entry "
                                          "or put back a backup.")
    return document


def replace(path: Path, before: bytes | None, document: dict) -> None:
    """Put ``document`` in the file when it is valid and the file still holds ``before``."""
    new, pending = json.dumps(document, ensure_ascii=False, allow_nan=False).encode(), path.with_name("records.json.new")
    checked(new)
    try:
        write_private(pending, new)
        if read_bytes(path) != before:
            raise Unusable("records_replaced", "The records file was changed by something else at the same moment, so "
                                               "nothing was saved.")
        os.replace(pending, path)
    finally:
        for left in (pending, pending.with_name(f"{pending.name}.tmp")):   # the second when writing failed
            left.unlink(missing_ok=True)


def _now() -> str:
    return datetime.now(timezone.utc).strftime(schema.STAMP)


def _find(document: dict, record_id: str) -> tuple[list[dict], int]:
    """The list that holds the record, and its place there."""
    for kind in KINDS:
        for index, record in enumerate(document[kind]):
            if record["id"] == record_id:
                return document[kind], index
    raise NotFound(record_id)


def on_day(document: dict, kind: str, day: str) -> list[dict]:
    return [record for record in document[kind] if record["date"] == day]


def eaten_known(document: dict, day: str) -> bool:
    """Whether the day has a food record or the mark that nothing was eaten."""
    return day in document["nothing_eaten"] or bool(on_day(document, "food", day))


def in_force(entries: list[dict], day: str) -> dict | None:
    """The entry of a series that holds on ``day``: the last one dated on or before it."""
    return next((entry for entry in reversed(entries) if entry["date"] <= day), None)


def _without(entries: list[dict], day: str) -> list[dict]:
    return [entry for entry in entries if entry["date"] != day]


def _with(entries: list[dict], entry: dict) -> list[dict]:
    """The series with ``entry`` in its place by date, instead of one of the same date."""
    return sorted([*_without(entries, entry["date"]), entry], key=lambda other: other["date"])


def _need_start(name: str, entries: list[dict], day: str) -> None:
    starts = [entry["date"] for entry in entries]
    if day not in starts:
        raise Invalid("date", f"No {name} entry starts on {day}. Start dates: {', '.join(starts) or 'none'}.")


def _digest(document: dict, day: str) -> str:
    """Changes whenever a record, the mark that nothing was eaten, a target, its rule or the base burn that the day's
    recap shows does, and with the version of the records."""
    recapped = [document["version"], *(on_day(document, kind, day) for kind in ("food", "exercise", "weight"))]
    recapped.append((in_force(document["profile"]["resting"], day) or {}).get("kcal"))
    held = [in_force(entries, day) or {} for entries in document["profile"]["targets"].values()]
    recapped += [(entry.get("value"), entry.get("rule")) for entry in held]
    recapped.append(day in document["nothing_eaten"])
    return hashlib.sha256(json.dumps(recapped, sort_keys=True).encode()).hexdigest()


class Records:
    """``written`` is the document as this object last saved it, None before, and ``unmarked`` the day whose mark that
    nothing was eaten that write took off for a food record, or None."""

    def __init__(self, home: Path):
        self.folder = Path(home) / "diet"
        self.path = self.folder / "records.json"
        self.written: dict | None = None
        self.unmarked: str | None = None

    def read(self) -> dict:
        """The whole document; an empty one, with nothing created, when nothing was saved yet."""
        raw = read_bytes(self.path)
        return schema.empty() if raw is None else checked(raw)

    @contextmanager
    def _writing(self):
        """The document to change; it is saved when the block ends without an error."""
        private_dir(self.folder)
        with FileLock(self.folder / "records.lock", mode=0o600):
            before = read_bytes(self.path)
            document, self.unmarked = schema.empty() if before is None else checked(before), None
            yield document
            replace(self.path, before, document)
            self.written = document

    def _fed(self, document: dict, record: dict) -> None:
        """A day with this record is none on which nothing was eaten."""
        if record["kind"] == "food" and record["date"] in document["nothing_eaten"]:
            document["nothing_eaten"].remove(record["date"])
            self.unmarked = record["date"]

    def set_nothing_eaten(self, date: str, today: str, marked: bool) -> bool:
        """Mark ``date`` as a day on which nothing was eaten, or take the mark off; returns whether that changed it. A day
        with food records, or after ``today``, cannot be marked."""
        day, now = valid_date(date), valid_date(today, "today")
        marked = schema.Flag().given("marked", marked)
        with self._writing() as document:
            days, entries = document["nothing_eaten"], len(on_day(document, "food", day))
            if marked and day > now:
                raise Invalid("date", f"{dates.short(day, now)} has not begun. A day can be marked from its own date on.")
            if marked and entries:
                raise Invalid("date", f"{dates.short(day, now)} has {'1 food entry' if entries == 1 else f'{entries} food entries'}, so it "
                                      f"already counts with what {'it says' if entries == 1 else 'they say'}. Only a day without food "
                                      "entries can be marked.")
            changed = marked != (day in days)
            document["nothing_eaten"] = sorted({*days, day} if marked else {*days} - {day})
            return changed

    def add_many(self, kind: str, items: list[dict]) -> list[dict]:
        """Save every item, or none when one is ``Invalid``; returns the saved records. A weight and a scan's
        masses come with their unit, as ``schema.in_kilograms`` takes them."""
        now = _now()
        with self._writing() as document:
            saved = []
            for index, item in enumerate(items):
                try:
                    fields = schema.given(kind, self._in_kilograms(document, kind, item))
                except Invalid as error:
                    error.index = index
                    raise
                saved.append({"id": f"{kind[0]}{document['next'][kind]}", "kind": kind, **fields,
                              "created_at": now, "updated_at": now})
                document["next"][kind] += 1
                self._fed(document, saved[-1])
            document[kind].extend(saved)
        return saved

    @staticmethod
    def _in_kilograms(document: dict, kind: str, item: dict) -> dict:
        """Settled with the setting in the document being written, so that no change of it comes in between."""
        return schema.in_kilograms(kind, item, document["profile"]["weight_unit"])

    def change(self, record_id: str, changes: dict) -> dict:
        """Change some of a record's own fields, given as in ``add_many``; returns the record as it is now saved."""
        with self._writing() as document:
            records, index = _find(document, record_id)
            record = records[index]
            if not changes:
                raise Invalid("changes", "changes must name at least one field.")
            masses = schema.BODY_MASSES.get(record["kind"], {})
            if masses and "unit" in changes and not masses.keys() & changes.keys():
                raise Invalid("unit", f"unit goes with the number it is for; give {' or '.join(masses)} too.")
            changes = self._in_kilograms(document, record["kind"], changes)
            own = {field: value for field, value in record.items() if field not in _FIXED}
            records[index] = {**record, **schema.given(record["kind"], {**own, **changes}), "updated_at": _now()}
            self._fed(document, records[index])
            return records[index]

    def delete(self, record_id: str) -> dict:
        """Remove a record; returns it as it was."""
        with self._writing() as document:
            records, index = _find(document, record_id)
            return records.pop(index)

    def set_weight_unit(self, unit: str) -> str:
        """Set the unit in which weights are shown, and taken when they come without one. No record changes."""
        unit = schema.WEIGHT_UNIT.given("unit", unit)
        with self._writing() as document:
            document["profile"]["weight_unit"] = unit
            return unit

    def set_name(self, name: str | None) -> str | None:
        """Set the name of the profile, None for none."""
        name = schema.NAME.given("name", name)
        with self._writing() as document:
            document["profile"]["name"] = name
            return name

    def open_close(self, date: str, turn: str) -> None:
        """Note that ``turn`` shows the recap of ``date`` as its records are now."""
        day = valid_date(date)
        with self._writing() as document:
            document["closes"][day] = {"turn": turn, "digest": _digest(document, day)}

    def save_summary(self, date: str, text: str, turn: str) -> dict:
        """Save the day's summary with its totals, or raise ``CloseRefused``. It replaces an earlier one."""
        day, text = valid_date(date), schema.Text().given("text", text)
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

    def set_targets(self, date: str, changes: dict) -> dict[str, list[dict]]:
        """Set the targets named in ``changes`` from ``date`` on, None for none; returns every entry.

        Each holds until its own next later entry and replaces one of the same date. Its rule is in ``changes`` with
        ``_rule`` after its name, and the usual one without. ``eat_kcal``, calories to eat before exercise, is saved as
        the net target that it is with the base burn in force on ``date``.
        """
        day = valid_date(date)
        given = {name: schema.TARGET[name].given(name, changes[name]) for name in TARGETS if name in changes}
        eat = schema.EAT_KCAL.given("eat_kcal", changes["eat_kcal"]) if "eat_kcal" in changes else None
        if eat is not None and "net_kcal" in given:
            raise Invalid("eat_kcal", "Give net_kcal or eat_kcal, not both.")
        rules = {name: schema.RULE.given(f"{name}_rule", changes.get(f"{name}_rule")) for name in TARGETS}
        for name, rule in rules.items():
            if rule is not None and given.get(name, eat if name == "net_kcal" else None) is None:
                raise Invalid(f"{name}_rule", f"Give {name}{' or eat_kcal' if name == 'net_kcal' else ''} with its rule.")
        if eat is None and not given:
            raise Invalid("targets", f"Give at least one of {', '.join(TARGETS)} or eat_kcal.")
        with self._writing() as document:
            if eat is not None:
                resting = (in_force(document["profile"]["resting"], day) or {}).get("kcal")
                if resting is None:
                    raise Invalid("eat_kcal", f"No base burn is set on {day}, so calories to eat cannot become a net target. "
                                              "Set the base burn first, or give the net target itself.")
                given["net_kcal"] = eat - resting
            series = document["profile"]["targets"]
            for name, value in given.items():
                rule = rules[name] or schema.usual_rule(name, value)
                if wrong := schema.rule_fault(value, rule):
                    raise Invalid(f"{name}_rule", wrong)
                series[name] = _with(series[name], {"date": day, "value": value, "rule": rule})
            return series

    def delete_targets(self, date: str, names: list[str]) -> dict[str, list[dict]]:
        """Remove the entry of ``date`` of each of ``names``, so that the one before it holds on, or none
        when one of them has no such entry; returns the entries left."""
        day = valid_date(date)
        if not names or any(name not in TARGETS for name in names):
            raise Invalid("names", f"names must be one or more of {', '.join(TARGETS)}.")
        with self._writing() as document:
            series = document["profile"]["targets"]
            for name in names:
                _need_start(name, series[name], day)
            series.update({name: _without(series[name], day) for name in names})
            return series

    def set_resting(self, date: str, kcal: int | float | None) -> list[dict]:
        """Set the calories burned per day without exercise from ``date`` on, None for none; returns every entry.

        It holds until the next later entry and replaces one of the same date.
        """
        entry = {"date": valid_date(date), "kcal": schema.RESTING.given("kcal", kcal)}
        with self._writing() as document:
            profile = document["profile"]
            profile["resting"] = _with(profile["resting"], entry)
            return profile["resting"]

    def delete_resting(self, date: str) -> list[dict]:
        """Remove the entry of ``date``, so that the one before it holds on; returns the entries left."""
        day = valid_date(date)
        with self._writing() as document:
            profile = document["profile"]
            _need_start("base burn", profile["resting"], day)
            profile["resting"] = _without(profile["resting"], day)
            return profile["resting"]
