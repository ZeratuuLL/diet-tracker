"""The diet records: one JSON document, ``<home>/diet/records.json``.

A write takes ``records.lock``, reads the document, changes it and replaces the file
whole, so several tool servers can write and a reader, which takes no lock, always sees
a complete document. IDs are a kind letter and a counter and are never used twice.
"""
import json
import math
import re
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from filelock import FileLock

from ..paths import private_dir, write_private

KINDS = ("food", "exercise", "weight", "scan")
WHOLE, TENTH = Decimal("1"), Decimal("0.1")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


class Invalid(Exception):
    """A value that cannot be saved: which one, and what it must be.

    ``index`` is its place in the list given to ``add_many``.
    """

    def __init__(self, parameter: str, message: str):
        super().__init__(message)
        self.parameter, self.message, self.index = parameter, message, None


def empty() -> dict:
    return {"version": 1, "next": dict.fromkeys(KINDS, 1), **{kind: [] for kind in KINDS},
            "day_summary": [], "closes": {}}


def number(value: Decimal) -> int | float:
    """``value`` as it is written in JSON: a whole number without a decimal point."""
    return int(value) if value == value.to_integral_value() else float(value)


def _amount(item: dict, field: str, step: Decimal) -> int | float:
    value = item.get(field)
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise Invalid(field, f"{field} must be a number that is 0 or more.")
    return number(Decimal(str(value)).quantize(step, ROUND_HALF_UP))


def _name(item: dict) -> str:
    value = item.get("name")
    if not isinstance(value, str) or not value.strip():
        raise Invalid("name", "name must be text that is not empty.")
    return value.strip()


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
    return {"date": valid_date(item.get("date")), "time": _time(item), "name": _name(item),
            "kcal": _amount(item, "kcal", WHOLE),
            **{field: _amount(item, field, TENTH) for field in ("protein_g", "fat_g", "carbs_g", "fiber_g")},
            "estimated": _estimated(item)}


# Per kind, the function that checks a record's own fields and returns them as they are saved.
_CHECKED = {"food": _food}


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
                checked.append(_CHECKED[kind](item))
            except Invalid as error:
                error.index = index
                raise
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._writing() as document:
            saved = []
            for fields in checked:
                saved.append({"id": f"{kind[0]}{document['next'][kind]}", "kind": kind, **fields,
                              "created_at": now, "updated_at": now})
                document["next"][kind] += 1
            document[kind].extend(saved)
        return saved
