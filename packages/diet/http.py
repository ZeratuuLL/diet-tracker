"""The dashboard's requests, answered from the saved records, the preferences kept with them, and the one
record the dashboard writes.

- ``GET /v1/dashboard/day/{YYYY-MM-DD}`` -> ``views.on_screen`` of ``views.day``, with
  ``views.weight_change``
- ``GET /v1/dashboard/period/{end YYYY-MM-DD}/{days}`` -> ``views.period``
- ``GET /v1/dashboard/range/{kind}/{YYYY-MM-DD}/{today YYYY-MM-DD}`` -> ``views.date_range``
- ``GET /v1/dashboard/scans`` -> ``views.scans``
- ``GET /v1/preferences`` -> ``{weight_unit, weight_units}``; ``POST`` ``{weight_unit}`` saves it -> the same
- ``POST /v1/nothing-eaten`` ``{date, today, marked}`` marks a day as one on which nothing was eaten, or takes the mark off
  -> ``{date, nothing_eaten}``

A records file that is of another version or not valid is 503 with the code and message of ``Unusable``.
"""
from pathlib import Path

from . import views
from .schema import WEIGHT_UNIT, Invalid
from .store import Records, Unusable


def handle(parts: list[str], home: Path) -> tuple[int, dict]:
    """The status and JSON body for the path parts after ``/v1/dashboard``."""
    def answer():
        records = Records(home)
        match parts:
            case ["day", day]:
                document = records.read()
                return 200, {**views.on_screen(views.day(document, day)), "weight_change": views.weight_change(document, day)}
            case ["period", end, days]:
                return 200, views.period(records.read(), end, int(days) if days.isdecimal() and len(days) < 3 else None)
            case ["range", kind, day, today]:
                return 200, views.date_range(records.read(), kind, day, today)
            case ["scans"]:
                return 200, views.scans(records.read())
        return 404, {"error": {"code": "not_found", "message": "No such route."}}
    return _or_error(answer)


def preferences(home: Path, body: dict | None = None) -> tuple[int, dict]:
    """The preferences, after saving those in ``body`` when there is one."""
    def answer():
        records = Records(home)
        unit = views.weight_unit(records.read()) if body is None else records.set_weight_unit(
            WEIGHT_UNIT.given("weight_unit", body.get("weight_unit")))
        return 200, {"weight_unit": unit, "weight_units": list(WEIGHT_UNIT.values)}
    return _or_error(answer)


def nothing_eaten(home: Path, body: dict) -> tuple[int, dict]:
    """``date`` after its mark was set or taken off; ``today`` is the day on the person's device."""
    def answer():
        records, date = Records(home), body.get("date")
        records.set_nothing_eaten(date, body.get("today"), body.get("marked"))
        return 200, {"date": date, "nothing_eaten": date in records.written["nothing_eaten"]}
    return _or_error(answer)


def _or_error(answer) -> tuple[int, dict]:
    try:
        return answer()
    except Invalid as error:
        return 400, {"error": {"code": "invalid_request", "message": error.message}}
    except Unusable as error:
        return 503, {"error": {"code": error.code, "message": error.message}}
