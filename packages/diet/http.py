"""The dashboard's requests, answered from the saved records.

- ``GET /v1/dashboard/day/{YYYY-MM-DD}`` -> ``views.on_screen`` of ``views.day``, with
  ``views.weight_change`` and ``views.weight_trend``
- ``GET /v1/dashboard/period/{end YYYY-MM-DD}/{days}`` -> ``views.period``
- ``GET /v1/dashboard/week/{YYYY-MM-DD}/{today YYYY-MM-DD}`` -> ``views.week``
- ``GET /v1/dashboard/scans`` -> ``views.scans``

A records file that is of another version or not valid is 503 with the code and message of ``Unusable``.
"""
from pathlib import Path

from . import views
from .schema import Invalid
from .store import Records, Unusable


def handle(parts: list[str], home: Path) -> tuple[int, dict]:
    """The status and JSON body for the path parts after ``/v1/dashboard``."""
    records = Records(home)
    try:
        match parts:
            case ["day", day]:
                document = records.read()
                return 200, {**views.on_screen(views.day(document, day)), "weight_change": views.weight_change(document, day),
                             "weight_trend": views.weight_trend(document, day)}
            case ["period", end, days]:
                return 200, views.period(records.read(), end, int(days) if days.isdecimal() and len(days) < 3 else None)
            case ["week", day, today]:
                return 200, views.week(records.read(), day, today)
            case ["scans"]:
                return 200, views.scans(records.read())
    except Invalid as error:
        return 400, {"error": {"code": "invalid_request", "message": error.message}}
    except Unusable as error:
        return 503, {"error": {"code": error.code, "message": error.message}}
    return 404, {"error": {"code": "not_found", "message": "No such route."}}
