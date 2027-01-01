"""The dashboard's requests, answered from the saved records.

- ``GET /v1/dashboard/day/{YYYY-MM-DD}`` -> ``views.day`` with ``views.flow``,
  ``views.weight_change`` and ``views.weight_trend``
- ``GET /v1/dashboard/period/{end YYYY-MM-DD}/{days}`` -> ``views.period``
- ``GET /v1/dashboard/scans`` -> ``views.scans``
"""
from pathlib import Path

from . import views
from .store import Invalid, Records


def handle(parts: list[str], home: Path) -> tuple[int, dict]:
    """The status and JSON body for the path parts after ``/v1/dashboard``."""
    records = Records(home)
    try:
        match parts:
            case ["day", day]:
                document = records.read()
                shown = views.day(document, day)
                return 200, {**shown, "flow": views.flow(shown), "weight_change": views.weight_change(document, day),
                             "weight_trend": views.weight_trend(document, day)}
            case ["period", end, days]:
                return 200, views.period(records.read(), end, int(days) if days.isdecimal() and len(days) < 3 else None)
            case ["scans"]:
                return 200, views.scans(records.read())
    except Invalid as error:
        return 400, {"error": {"code": "invalid_request", "message": error.message}}
    return 404, {"error": {"code": "not_found", "message": "No such route."}}
