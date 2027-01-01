"""What the assistant can do with the records: the only registry of tools.

``call`` checks the arguments against the tool's own schema and always answers
``{"status": "ok", "data"}``, ``{"status": "rejected", "error": "invalid_parameter",
"parameter", "message"}`` or ``{"status": "error", "error", "message"}``. The chat
service counts only these as a tool's own answer.
"""
from pathlib import Path

from . import dates, views
from .store import EXERCISE_TYPES, KINDS, MASSES, TARGETS, CloseRefused, Invalid, NotFound, Records

_DAY = {
    "date": {"type": "string", "description": "Calendar date, YYYY-MM-DD, when the person named one. Not together with days_ago."},
    "days_ago": {"type": "integer", "minimum": 0,
                 "description": "Days before today: 1 is yesterday. With neither date nor days_ago the day is today."},
}
_TIME = {"type": "string", "description": "24-hour clock time, HH:MM, only when the person stated one."}
_UNIT = {"type": "string", "enum": ["kg", "lb"], "description": "The unit the person used."}


def _object(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def _grams(what: str) -> dict:
    return {"type": "number", "minimum": 0, "description": f"{what} in grams, for the whole quantity eaten."}


_FOOD = {
    "name": {"type": "string", "description": "The food in the person's own words and language, with its quantity."},
    "kcal": {"type": "number", "minimum": 0, "description": "Calories (kcal) for the whole quantity eaten."},
    "protein_g": _grams("Protein"), "fat_g": _grams("Fat"), "carbs_g": _grams("Carbohydrates"),
    "fiber_g": _grams("Fiber"),
    "estimated": {"type": "boolean", "description": "False only when every number came from the person, else true."},
}
_LENGTH = {   # of an exercise
    "minutes": {"type": "number", "description": "How long it took, in minutes, only when the person said so. "
                                                 "It is saved as a whole number."},
    "distance": {"type": "number", "description": "How far, as stated and only when stated in km or miles. It is "
                                                  "saved with up to two decimals. Together with distance_unit."},
    "distance_unit": {"type": "string", "enum": ["km", "mi"], "description": "The unit the person used for distance."},
}
_EXERCISE = {
    "name": {"type": "string", "description": "The exercise in the person's own words and language, with the "
                                              "distance and duration they gave."},
    "kcal": {"type": "number", "minimum": 0, "description": "Calories (kcal) burned by the whole exercise."},
    "estimated": {"type": "boolean", "description": "False only when the person stated the calories, else true."},
    "type": {"type": "string", "enum": list(EXERCISE_TYPES),
             "description": "What kind of exercise it is. " + "; ".join(
                 f"{name}: {what}" for name, what in EXERCISE_TYPES.items() if what) + "."},
}
_WEIGHT = {"value": {"type": "number", "description": "The body weight, exactly as stated."}, "unit": _UNIT}
_SCAN = {
    "method": {"type": "string", "description": "The kind of scan as the person named it, such as DEXA."},
    "unit": {**_UNIT, "description": "The unit of every mass of this scan. Required with a mass."},
    "body_fat_pct": {"type": "number", "description": "Body fat in percent."},
    **{field: {"type": "number", "description": f"{field.replace('_', ' ').capitalize()}, in unit."} for field in MASSES},
    "note": {"type": "string", "description": "Other figures of the scan that have no field here."},
}


def _nullable(schema: dict) -> dict:
    options = {"enum": [*schema["enum"], None]} if "enum" in schema else {}
    return {**schema, **options, "type": [schema["type"], "null"]}


# Any field of any kind; the store refuses one that the record's kind does not have.
_CHANGES = _object({
    **_DAY, "time": _nullable(_TIME),
    "name": {"type": "string", "description": "Food or exercise: the corrected name, with its quantity."},
    "kcal": {"type": "number", "minimum": 0, "description": "Food or exercise: calories eaten or burned."},
    **{field: _FOOD[field] for field in ("protein_g", "fat_g", "carbs_g", "fiber_g", "estimated")},
    "type": _EXERCISE["type"], **{field: _nullable(schema) for field, schema in _LENGTH.items()},
    **_WEIGHT, **{field: _nullable(schema) for field, schema in _SCAN.items() if field != "unit"},
}, [])
_CHANGES["description"] = ("Only the fields to change, with their new values. When the quantity changes, give the new "
                           "name and every number that follows from it. Null clears an exercise's minutes or its "
                           "distance with the unit, and a scan's measure, method or note.")

_TARGET_NAMES = {"kcal": "calories (kcal)", "protein_g": "protein in grams", "fat_g": "fat in grams",
                 "carbs_g": "carbohydrates in grams", "fiber_g": "fiber in grams"}
_TARGETS = {name: {"type": ["number", "null"],
                   "description": f"Daily {'budget' if name == 'kcal' else 'target'} for {_TARGET_NAMES[name]}, as the "
                                  "person stated it. Null when they want none from the start day on; leave it out "
                                  "to keep it as it is."}
            for name in TARGETS}

_START_DAY = {name: {**schema, "description": f"The entry's start day. {schema['description']}"}
              for name, schema in _DAY.items()}

_CLOSE_OPEN = "If the result has close_open, a recap shown for that day is out of date."


def _tool(name: str, label: str, description: str, properties: dict, required: tuple = (), read_only: bool = False) -> dict:
    return {"name": name, "label": label, "read_only": read_only, "description": description,
            "input_schema": _object(properties, list(required))}


DEFINITIONS: list[dict] = [
    _tool("log_food", "Log food",
          f"Save what the person ate or drank on one day, one item per food. Returns the saved records. {_CLOSE_OPEN}",
          {"items": {"type": "array", "minItems": 1, "maxItems": 20, "items": _object(_FOOD, list(_FOOD))},
           **_DAY, "time": _TIME}, ("items",)),
    _tool("log_exercise", "Log exercise",
          "Save one exercise with the calories it burned. An estimate that depends on body weight uses "
          "get_latest_weight; when that has none, ask the person for their weight before calling this. "
          f"Returns the saved record. {_CLOSE_OPEN}",
          {**_EXERCISE, **_LENGTH, **_DAY, "time": _TIME}, tuple(_EXERCISE)),
    _tool("log_weight", "Log weight",
          f"Save one weigh-in, as stated. Returns the saved record. {_CLOSE_OPEN}",
          {**_WEIGHT, **_DAY, "time": _TIME}, tuple(_WEIGHT)),
    _tool("log_scan", "Log scan",
          "Save one body-composition scan with the measures the person gave, as stated; leave the others out. "
          "Returns the saved record.",
          {**_DAY, **_SCAN}),
    _tool("update_record", "Change record",
          "Correct a saved record of any kind instead of saving another one. Its id comes from a reading tool. "
          f"Returns the record as it is now. {_CLOSE_OPEN}",
          {"id": {"type": "string", "description": "The record's id, such as f12."}, "changes": _CHANGES},
          ("id", "changes")),
    _tool("delete_record", "Delete record",
          f"Delete a saved record of any kind. Its id comes from a reading tool. Returns what was deleted. {_CLOSE_OPEN}",
          {"id": {"type": "string", "description": "The record's id, such as f12."}}, ("id",)),
    _tool("get_day", "Day records",
          "One day's food, exercise and weight records with their ids, the day's totals (kcal_burned is exercise "
          "alone), energy: the base burn in force and since when, exercise, burned (the total of both) and net "
          "(calories eaten minus that total), calories: what the calorie budget, or without one or past it the "
          "calories eaten, is made up of (other is what the grams of protein, fat and carbs do not explain, left is unused), the saved day summary "
          "if there is one and, in targets, what was eaten of that day's calorie budget, which exercise adds to, "
          "and of each target, with the percentage and what is left or over. target_starts gives the start day of the "
          "entry in force for each of the five, also when it says none, and null where there is no entry.",
          _DAY, read_only=True),
    _tool("get_period", "Period totals",
          f"Totals and energy, as in get_day, for each of the last 1 to {views.MOST_DAYS} days up to a last day, the "
          "sums, the averages per day that has a food or exercise record (kcal_burned is exercise alone), the average "
          "net over the days that have one, and the weight on each day with its change from the first to the last.",
          {"days": {"type": "integer", "minimum": 1, "maximum": views.MOST_DAYS,
                    "description": "How many days, counting the last one: 7 for the last week."},
           "end_date": {"type": "string", "description": "The last day as a calendar date, YYYY-MM-DD. Not together "
                                                         "with end_days_ago."},
           "end_days_ago": {"type": "integer", "minimum": 0,
                            "description": "The last day as days before today. With neither, the last day is today."}},
          ("days",), read_only=True),
    _tool("get_scans", "Scans",
          "The body-composition scans, oldest first, with their ids and the change from the first to the last returned.",
          {"from_date": {"type": "string", "description": "Leave out scans before this date, YYYY-MM-DD."},
           "to_date": {"type": "string", "description": "Leave out scans after this date, YYYY-MM-DD."}}, read_only=True),
    _tool("get_latest_weight", "Latest weight",
          "The most recent body-weight record of any day, or null when none was ever saved.", {}, read_only=True),
    _tool("set_targets", "Set budget and targets",
          "Set, change or end the person's own daily calorie budget and daily targets for protein, fat, carbs and "
          "fiber from a start day on, only as they asked. The day can be in the past: each holds until its own next "
          "later entry, and its entry of the same day is replaced. One call has one start day. Returns every entry "
          "of each of the five, by date.", {**_TARGETS, **_START_DAY}),
    _tool("delete_targets", "Delete budget or target entry",
          "Delete entries of the calorie budget or of targets that were a mistake, by the day they start; the entry "
          "before each then holds for its days too. Returns the entries left of each of the five, by date.",
          {"names": {"type": "array", "minItems": 1, "maxItems": len(TARGETS),
                     "items": {"type": "string", "enum": list(TARGETS)},
                     "description": "Whose entry to delete; all of them start on the same day."},
           **_START_DAY}, ("names",)),
    _tool("set_resting_burn", "Set base burn",
          "Set the person's base burn, the calories their body burns per day without exercise, from a start day on, only "
          "as they stated it, also as resting or basal metabolic rate, RMR or BMR. The day can be in the past: it "
          "holds until the next later entry, and an entry of the same day is replaced. Returns every entry, by date.",
          {"kcal": {"type": ["number", "null"], "description": "Calories (kcal) per day, exactly as stated. Null when "
                                                               "the person wants none from that day on."},
           **_START_DAY}, ("kcal",)),
    _tool("delete_resting_burn", "Delete base burn",
          "Delete a base burn entry that was a mistake, by the day it starts; the entry before it then holds for "
          "its days too. Returns the entries left, by date.", _START_DAY),
    _tool("recap_day", "Day recap",
          "Start closing a day after the person has said they are finished with it. Returns the day's records and "
          "totals, to show the person for checking. Call it again after any correction.", _DAY),
    _tool("save_day_summary", "Save day summary",
          "Close a day once the person, in a message after the recap, has confirmed that it is right. "
          "The day's totals are saved with the text.",
          {"text": {"type": "string",
                    "description": "The foods and exercise as recorded, in one to three factual sentences in the "
                                   "person's language, without calorie or nutrient figures."},
           **_DAY}, ("text",)),
]

_REFUSED = {
    "no_recap": "No recap of this day is open. Call recap_day, show it, and save after the person confirms it.",
    "same_turn": "The person has not answered the recap yet. Ask them to confirm it, and save after their next message.",
    "other_chat": "The recap was shown in another chat. Call recap_day here, show it, and save after the person confirms it.",
    "records_changed": "The day's records, budget, targets or base burn changed after the recap. Call recap_day "
                       "again, show it, and save after the person confirms it.",
}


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


def _day(arguments: dict, zone: str | None) -> str:
    return dates.resolve(arguments.get("date"), arguments.get("days_ago"), zone)


def _when(arguments: dict, zone: str | None) -> dict:
    """The ``date`` and ``time`` a record gets. Today is the date in ``zone``, else in this desktop's zone."""
    now = dates.now(zone)
    day = _day(arguments, zone)
    time = arguments.get("time")
    if time is None and day == now.date().isoformat():
        time = now.strftime("%H:%M")
    return {"date": day, "time": time}


def _written(records: Records, data: dict, *days: str) -> dict:
    """The answer of a write that changed what a recap of ``days`` shows; it says when one is open."""
    return {**data, "close_open": True} if any(records.close_open(day) for day in days) else data


def _log_food(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    when = _when(arguments, zone)
    try:
        saved = records.add_many("food", [{**item, **when} for item in arguments["items"]])
    except Invalid as error:
        if error.parameter not in when:
            error.parameter = f"items[{error.index}].{error.parameter}"
        raise
    return _written(records, {"saved": saved}, when["date"])


def _log_one(kind: str):
    def run(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
        when = _when(arguments, zone)
        return _written(records, {"saved": records.add_many(kind, [{**arguments, **when}])}, when["date"])
    return run


def _log_scan(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return {"saved": records.add_many("scan", [{**arguments, "date": _day(arguments, zone)}])}


def _update_record(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    changes = dict(arguments["changes"])
    document = records.read()
    before = [r["date"] for kind in KINDS for r in document[kind] if r["id"] == arguments["id"]]
    try:
        if "days_ago" in changes:
            changes["date"] = _day(changes, zone)
            del changes["days_ago"]
        updated = records.change(arguments["id"], changes)
    except Invalid as error:
        if error.parameter != "changes":
            error.parameter = f"changes.{error.parameter}"
        raise
    days = [] if updated["kind"] == "scan" else [*before, updated["date"]]
    return _written(records, {"updated": updated}, *days)


def _delete_record(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    deleted = records.delete(arguments["id"])
    return _written(records, {"deleted": deleted}, *([] if deleted["kind"] == "scan" else [deleted["date"]]))


def _day_view(records: Records, day: str) -> dict:
    """The dashboard's day without what only older apps read, and since when its budget and targets hold.
    ``calories`` says what ``split`` does."""
    document = records.read()
    shown = {key: value for key, value in views.day(document, day).items() if key != "split"}
    return {**views.without_old_net(shown), "target_starts": views.target_starts(document, day)}


def _get_day(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return _day_view(records, _day(arguments, zone))


def _get_period(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    try:
        end = dates.resolve(arguments.get("end_date"), arguments.get("end_days_ago"), zone)
    except Invalid as error:
        raise Invalid(f"end_{error.parameter}", f"end_{error.parameter} is not usable: {error.message}") from None
    return views.without_old_net(views.period(records.read(), end, arguments["days"]))


def _get_scans(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return views.scans(records.read(), arguments.get("from_date"), arguments.get("to_date"))


def _get_latest_weight(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return {"weight": views.latest_weight(records.read())}


def _set_targets(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return {"targets": records.set_targets(_day(arguments, zone), arguments)}


def _delete_targets(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return {"targets": records.delete_targets(_day(arguments, zone), arguments["names"])}


def _set_resting_burn(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return {"resting": records.set_resting(_day(arguments, zone), arguments["kcal"])}


def _delete_resting_burn(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return {"resting": records.delete_resting(_day(arguments, zone))}


def _recap_day(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    day = _day(arguments, zone)
    records.open_close(day, turn)
    return {**_day_view(records, day), "close": "open"}


def _save_day_summary(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return views.without_old_net({"summary": records.save_summary(_day(arguments, zone), arguments["text"], turn)})


_RUN = {"log_food": _log_food, "log_exercise": _log_one("exercise"), "log_weight": _log_one("weight"),
        "log_scan": _log_scan, "update_record": _update_record, "delete_record": _delete_record, "get_day": _get_day,
        "get_period": _get_period, "get_scans": _get_scans, "get_latest_weight": _get_latest_weight,
        "set_targets": _set_targets, "delete_targets": _delete_targets, "set_resting_burn": _set_resting_burn,
        "delete_resting_burn": _delete_resting_burn, "recap_day": _recap_day, "save_day_summary": _save_day_summary}


def call(name: str, arguments: dict, *, home: Path, zone: str | None, turn: str) -> dict:
    """Run one tool. ``turn`` identifies the chat turn that made the call."""
    definition = next((d for d in DEFINITIONS if d["name"] == name), None)
    if definition is None:
        return {"status": "error", "error": "unknown_tool", "message": f"There is no tool named {name}."}
    try:
        _check(definition["input_schema"], arguments)
        return {"status": "ok", "data": _RUN[name](arguments, Records(home), zone, turn)}
    except Invalid as error:
        return {"status": "rejected", "error": "invalid_parameter",
                "parameter": error.parameter, "message": error.message}
    except NotFound:
        return {"status": "error", "error": "not_found",
                "message": f"No record has the id {arguments['id']}. Find it with get_day or get_scans."}
    except CloseRefused as error:
        return {"status": "error", "error": "close_refused", "reason": error.reason, "message": _REFUSED[error.reason]}
