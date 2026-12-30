"""What the assistant can do with the records: the only registry of tools.

``call`` checks the arguments against the tool's own schema and always answers
``{"status": "ok", "data"}``, ``{"status": "rejected", "error": "invalid_parameter",
"parameter", "message"}`` or ``{"status": "error", "error", "message"}``. The chat
service counts only these as a tool's own answer.
"""
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .store import Invalid, Records, valid_date

_DAY = {
    "date": {"type": "string", "description": "Calendar date, YYYY-MM-DD, when the person named one. Not together with days_ago."},
    "days_ago": {"type": "integer", "minimum": 0,
                 "description": "Days before today: 1 is yesterday. With neither date nor days_ago the day is today."},
}
_TIME = {"type": "string", "description": "24-hour clock time, HH:MM, only when the person stated one."}


def _object(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def _grams(what: str) -> dict:
    return {"type": "number", "minimum": 0, "description": f"{what} in grams, for the whole quantity eaten."}


_FOOD = _object({
    "name": {"type": "string", "description": "The food in the person's own words and language, with its quantity."},
    "kcal": {"type": "number", "minimum": 0, "description": "Calories (kcal) for the whole quantity eaten."},
    "protein_g": _grams("Protein"), "fat_g": _grams("Fat"), "carbs_g": _grams("Carbohydrates"),
    "fiber_g": _grams("Fiber"),
    "estimated": {"type": "boolean", "description": "False only when every number came from the person, else true."},
}, ["name", "kcal", "protein_g", "fat_g", "carbs_g", "fiber_g", "estimated"])

DEFINITIONS: list[dict] = [
    {"name": "log_food", "label": "Log food", "read_only": False,
     "description": "Save what the person ate or drank on one day, one item per food. Returns the saved records.",
     "input_schema": _object({"items": {"type": "array", "minItems": 1, "maxItems": 20, "items": _FOOD},
                              **_DAY, "time": _TIME}, ["items"])},
]


def names() -> list[str]:
    return [definition["name"] for definition in DEFINITIONS]


def label(name: str) -> str:
    return next((d["label"] for d in DEFINITIONS if d["name"] == name), "Unknown tool")


def _check(schema: dict, value, path: str = "") -> None:
    """Names and shape only; the store checks each value it saves."""
    def at(name: str) -> str:
        return f"{path}.{name}" if path else name
    if schema["type"] == "object":
        if not isinstance(value, dict):
            raise Invalid(path, f"{path or 'the input'} must be an object.")
        for name in value:
            if name not in schema["properties"]:
                raise Invalid(at(name), f"{at(name)} is not a parameter of this tool.")
        for name in schema["required"]:
            if name not in value:
                raise Invalid(at(name), f"{at(name)} is required.")
        for name, inner in value.items():
            _check(schema["properties"][name], inner, at(name))
    elif schema["type"] == "array":
        if not isinstance(value, list) or not schema["minItems"] <= len(value) <= schema["maxItems"]:
            raise Invalid(path, f"{path} must be a list of {schema['minItems']} to {schema['maxItems']} entries.")
        for index, inner in enumerate(value):
            _check(schema["items"], inner, f"{path}[{index}]")


def _when(arguments: dict, zone: str | None) -> dict:
    """The ``date`` and ``time`` a record gets. Today is the date in ``zone``, else in this desktop's zone."""
    now = datetime.now(ZoneInfo(zone)) if zone else datetime.now()
    today = now.date()
    if "date" in arguments:
        if "days_ago" in arguments:
            raise Invalid("days_ago", "Give date or days_ago, not both.")
        day = valid_date(arguments["date"])
    else:
        days_ago = arguments.get("days_ago", 0)
        if type(days_ago) is not int or not 0 <= days_ago < today.toordinal():
            raise Invalid("days_ago", "days_ago must be a whole number that is 0 or more.")
        day = (today - timedelta(days=days_ago)).isoformat()
    time = arguments.get("time")
    if time is None and day == today.isoformat():
        time = now.strftime("%H:%M")
    return {"date": day, "time": time}


def _log_food(arguments: dict, records: Records, zone: str | None) -> dict:
    when = _when(arguments, zone)
    try:
        return {"saved": records.add_many("food", [{**item, **when} for item in arguments["items"]])}
    except Invalid as error:
        if error.parameter not in when:
            error.parameter = f"items[{error.index}].{error.parameter}"
        raise


_RUN = {"log_food": _log_food}


def call(name: str, arguments: dict, *, home: Path, zone: str | None, turn: str) -> dict:
    """Run one tool. ``turn`` identifies the chat turn that made the call."""
    definition = next((d for d in DEFINITIONS if d["name"] == name), None)
    if definition is None:
        return {"status": "error", "error": "unknown_tool", "message": f"There is no tool named {name}."}
    try:
        _check(definition["input_schema"], arguments)
        return {"status": "ok", "data": _RUN[name](arguments, Records(home), zone)}
    except Invalid as error:
        return {"status": "rejected", "error": "invalid_parameter",
                "parameter": error.parameter, "message": error.message}
