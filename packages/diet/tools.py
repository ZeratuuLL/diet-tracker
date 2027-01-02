"""What the assistant can do with the records: the only registry of tools.

``call`` checks the arguments against the tool's own schema and always answers
``{"status": "ok", "data"}``, ``{"status": "rejected", "error": "invalid_parameter",
"parameter", "message"}`` or ``{"status": "error", "error", "message"}``. The chat
service counts only these as a tool's own answer.
"""
import math
from datetime import date
from pathlib import Path

from . import calc, dates, schema, views
from .schema import KINDS, MASSES, TARGETS, Invalid
from .store import CloseRefused, NotFound, Records, Unusable

_DAY = {
    "date": {"type": "string", "description": "Calendar date, YYYY-MM-DD, when the person named one. Not together with days_ago."},
    "days_ago": {"type": "integer", "minimum": 0,
                 "description": "Days before today: 1 is yesterday. With neither date nor days_ago the day is today."},
}
_TIME = {"type": "string", "description": "24-hour clock time, HH:MM, only when the person stated one."}


def _object(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def _types(kind: str) -> str:
    return "\n".join(f"- {entry['id']} (written {entry['name']}): {entry['covers']}" for entry in schema.TYPES[kind])


def _input(kind: str, descriptions: dict[str, str]) -> dict:
    """The saved fields of a kind as a tool takes them, in the order of ``descriptions``. An amount that
    is taken in several units has its unit beside it and no range."""
    taken = {name: (field, units) for field, (name, units) in schema.TAKEN.items()} if kind == "exercise" else {}
    properties = {}
    for name, description in descriptions.items():
        field, units = taken.get(name, (name, ()))
        form = {"type": "number"} if units else schema.RECORDS[kind][field].json()
        properties[name] = {**form, "description": description}
        if units:
            properties[f"{name}_unit"] = {"type": "string", "enum": list(units),
                                          "description": f"The unit the person used. Only together with {name}."}
    return properties


_STATED = "only when the person stated it"
_FOOD = _input("food", {
    "name": "What was eaten or drunk, in the person's own words and language, with the quantities they gave.",
    "type": "Which of these it is; always choose one, from the words and the time, without asking:\n" + _types("food"),
    "kcal": "Calories (kcal) for the whole quantity eaten.",
    **{field: f"{what} in grams, for the whole quantity eaten." for field, what in (
        ("protein_g", "Protein"), ("fat_g", "Fat"), ("carbs_g", "Carbohydrates"), ("fiber_g", "Fiber"))},
    "estimated": "False only when every number came from the person, else true."})
_EXERCISE = _input("exercise", {
    "type": "Which of these it is; always choose one, without asking:\n" + _types("exercise"),
    "kcal": "Calories (kcal) burned by the whole exercise.",
    "estimated": "False only when the person stated the calories, else true.",
    "note": "The person's own words that no other field holds, such as treadmill. Required when type is other: what it was.",
    "minutes": f"How long it took, in minutes, {_STATED}. It is saved as a whole number.",
    "distance": f"How far, as stated and {_STATED}. It is saved in kilometres.",
    "steps": f"Number of steps, {_STATED}.",
    "incline": f"Incline in percent, {_STATED}.",
    "elevation_gain": f"Metres or feet climbed, {_STATED}. It is saved in metres.",
    "pack_weight": f"Weight of the pack carried, {_STATED}. It is saved in kilograms.",
    "intensity": f"How hard it was, {_STATED}.",
    "avg_heart_rate": f"Average heart rate in beats per minute, {_STATED}."})
_EXERCISE_REQUIRED = ("type", "kcal", "estimated")
_UNIT = {"type": "string", "enum": [*schema.WEIGHT_UNIT.values, schema.NOT_STATED],
         "description": f"The unit the person used. {schema.NOT_STATED} when they gave none: the app's unit is then used. "
                        "Never guess one."}
_WEIGHT = {"value": {"type": "number", "description": "The body weight, exactly as stated."}, "unit": _UNIT}
_SCAN = {
    **_input("scan", {"method": "The kind of scan as the person named it, such as DEXA.", "body_fat_pct": "Body fat in percent."}),
    "unit": {**_UNIT, "description": f"{_UNIT['description']} Required with a mass, and the same for every mass in this call."},
    **{field: {"type": "number", "description": f"{field.replace('_', ' ').capitalize()}, as stated, in unit."} for field in MASSES},
    **_input("scan", {"note": "Other figures of the scan that have no field here."})}


def _nullable(form: dict) -> dict:
    options = {"enum": [*form["enum"], None]} if "enum" in form else {}
    return {**form, **options, "type": [form["type"], "null"]}


# Any field of any kind; the store refuses one that the record's kind does not have.
_CHANGES = _object({
    **_DAY, "time": _nullable(_TIME),
    "name": {"type": "string", "description": "Food: the corrected name, with its quantities."},
    "type": {"type": "string", "enum": list(dict.fromkeys(entry["id"] for kind in ("food", "exercise") for entry in schema.TYPES[kind])),
             "description": f"Food is one of:\n{_types('food')}\nExercise is one of:\n{_types('exercise')}"},
    "kcal": {**_FOOD["kcal"], "description": "Food or exercise: calories eaten or burned."},
    **{field: _FOOD[field] for field in (*calc.NUTRIENTS, "estimated")},
    **{field: _nullable(form) for field, form in _EXERCISE.items() if field not in _EXERCISE_REQUIRED},
    **_WEIGHT, "unit": {**_UNIT, "description": f"{_UNIT['description']} Required with value or a mass, and only with them."},
    **{field: _nullable(form) for field, form in _SCAN.items() if field != "unit"},
    "note": {"type": ["string", "null"], "description": "Exercise: the person's own words. Scan: other figures of it."},
}, [])
_CHANGES["description"] = ("Only the fields to change, with their new values; type alone moves an entry to another type and "
                           "keeps everything else. When the quantity changes, give every number that follows from it. Null "
                           "clears what may be empty: an exercise's amounts, intensity, heart rate and note, and a scan's "
                           "measure, method or note.")

_TARGET_NAMES = {"net_kcal": "the net in kcal, which is calories eaten minus the base burn and exercise: -400 to burn 400 more "
                             "than is eaten, 300 to eat 300 more than is burned, 0 for neither",
                 "protein_g": "protein in grams", "fat_g": "fat in grams",
                 "carbs_g": "carbohydrates in grams", "fiber_g": "fiber in grams"}
_TARGETS = {name: {"type": ["number", "null"],
                   "description": f"Daily target for {_TARGET_NAMES[name]}, as the "
                                  "person stated it. Null when they want none from the start day on; leave it out "
                                  "to keep it as it is."}
            for name in TARGETS}
_RULES = {f"{name}_rule": {"type": "string", "enum": list(schema.RULE.values),
                           "description": f"Given with {name}{' or eat_kcal' if name == 'net_kcal' else ''} when the person said at "
                                          "most (le), at least (ge) or exactly (eq). Without it the usual one is saved: "
                                          f"{'at most for 0 and less, at least above 0' if name == 'net_kcal' else 'at least' if schema.usual_rule(name, 1) == 'ge' else 'at most'}."}
          for name in TARGETS}
_EAT = {"type": "number", "description": "Instead of net_kcal, when the person stated the calories to eat in a day: that number as "
                                         "stated. It is saved as the net target it is with the base burn of the start day. Never "
                                         "work out the net target yourself."}

_START_DAY = {name: {**schema, "description": f"The entry's start day. {schema['description']}"}
              for name, schema in _DAY.items()}

_CLOSE_OPEN = "If the result has close_open, a recap shown for that day is out of date."
_REMOVED = "If it has nothing_eaten_removed, say that text."


def _tool(name: str, label: str, description: str, properties: dict, required: tuple = (), read_only: bool = False) -> dict:
    return {"name": name, "label": label, "read_only": read_only, "description": description,
            "input_schema": _object(properties, list(required))}


DEFINITIONS: list[dict] = [
    _tool("log_food", "Log food",
          "Save what the person ate or drank on one day. What was eaten together as one meal or snack is one item; each "
          "sweet, each drink and each alcoholic drink is an item of its own, several of the same together. Returns the "
          f"saved records. {_CLOSE_OPEN} {_REMOVED}",
          {"items": {"type": "array", "minItems": 1, "maxItems": 20, "items": _object(_FOOD, list(_FOOD))},
           **_DAY, "time": _TIME}, ("items",)),
    _tool("log_exercise", "Log exercise",
          "Save one exercise with the calories it burned. An estimate that depends on body weight uses "
          "get_latest_weight; when that has none, ask the person for their weight before calling this. "
          f"Returns the saved record. {_CLOSE_OPEN}",
          {**_EXERCISE, **_DAY, "time": _TIME}, _EXERCISE_REQUIRED),
    _tool("log_weight", "Log weight",
          f"Save one weigh-in, as stated. Returns the saved record. {_CLOSE_OPEN}",
          {**_WEIGHT, **_DAY, "time": _TIME}, tuple(_WEIGHT)),
    _tool("log_scan", "Log scan",
          "Save one body-composition scan with the measures the person gave, as stated; leave the others out. "
          "Returns the saved record.",
          {**_DAY, **_SCAN}),
    _tool("update_record", "Change record",
          "Correct a saved record of any kind instead of saving another one. Its id comes from a reading tool. "
          f"Returns the record as it is now. {_CLOSE_OPEN} {_REMOVED}",
          {"id": {"type": "string", "description": "The record's id, such as f12."}, "changes": _CHANGES},
          ("id", "changes")),
    _tool("delete_record", "Delete record",
          f"Delete a saved record of any kind. Its id comes from a reading tool. Returns what was deleted. {_CLOSE_OPEN}",
          {"id": {"type": "string", "description": "The record's id, such as f12."}}, ("id",)),
    _tool("set_nothing_eaten", "Nothing eaten",
          "Mark a day as one on which the person ate nothing at all, or take that mark off. Only when the person says so of "
          "that day: never because it has no food record, for a skipped meal or because they are done for today. Water, plain "
          "tea or black coffee that they name with it do not count as eating and are not logged. A day with food entries cannot "
          f"be marked. Returns in text what to say. {_CLOSE_OPEN}",
          {"marked": {"type": "boolean", "description": "True to mark the day, false to take the mark off."}, **_DAY}, ("marked",)),
    _tool("get_day", "Day records",
          "One day's food, exercise and weight records with their ids, the day's totals (kcal_burned is exercise "
          "alone), nothing_eaten, whether the person said that they ate nothing that day, eaten_known, whether it has that mark or a "
          "food record, energy: the base burn in force and since when, exercise, burned (the total of both), net "
          "(calories eaten minus that total), the target for it with its rule, and net_met, whether the net keeps it, calories: "
          "what the calories of the kcal row, or without it or past it the calories eaten, are made up of (other is what the "
          "grams of protein, fat and carbs do not explain, such as alcohol, left is unused), the text of the saved day summary if there is "
          "one and, in targets, what was eaten of each nutrient's target and, as kcal, of the calories to eat that day: target "
          "is base burn plus net target, extra the exercise and budget both together. Each has the percentage, what is left "
          "or over, its rule (le at most, ge at least, eq exactly) and met, null when nothing could be compared; that of kcal is the net's. "
          "There is no kcal without a base burn or a net target, or when they leave nothing to eat. target_starts gives the "
          "start day of the entry in force for each of the five targets, also when it says none, and null where there is no entry. "
          "Without eaten_known every amount eaten is null: it is not known.",
          _DAY, read_only=True),
    _tool("get_range", "Range of days",
          "One range of days as the Week and Month views show it. kind week: a calendar week, Monday to Sunday. last7: the 7 "
          "days that end today, or an earlier block of 7 before them. month: a calendar month. past-month: the month that ends "
          "today, from the day after the same day number of the month before, or an earlier one. The answer has its start and end, the net summed over "
          "the finished days that have one, the weight and its change, the calories eaten, protein, fat, carbs and fiber, the "
          "calories of each type of food with its share, and each type of exercise with how many, its amounts and its "
          "calories. In calories and in each tracker, average is per counted day and days has each day's own figures with "
          "its words, in the order of the days of the answer. The days of a tracker and of net in calories also have that day's "
          "goal and rule (le at most, ge at least, eq exactly) and met, null for a day that is not compared; headline says how many met the net "
          "target. Today is not counted in a sum, an average or a headline; partial says which days are. In days, nothing_eaten is true "
          "for a day on which the person said they ate nothing: it counts, with 0.",
          {"kind": {"type": "string", "enum": list(dates.RANGES), "description": "Which kind of range."},
           "date": {"type": "string", "description": "Any day of the range, YYYY-MM-DD. Not together with ago."},
           "ago": {"type": "integer", "minimum": 0,
                   "description": "0 for the current range, 1 for the one before it: last week with week, last month with "
                                  "month. With neither, the current range."}}, ("kind",), read_only=True),
    _tool("get_period", "Period totals",
          f"Totals and energy, as in get_day, for each of the last 1 to {views.MOST_DAYS} days up to a last day, the "
          "sums, the averages per day that has a food or exercise record or nothing_eaten (kcal_burned is exercise alone), the average "
          "net over the days that have one, and the weight on each day with its change from the first to the last. "
          "What was eaten is null, not known, on a day without eaten_known. "
          "These are literally that many days up to a last day. A calendar week or month, the past 7 days, also called the last 7 days, and the past month "
          "are get_range, which also knows which days count.",
          {"days": {"type": "integer", "minimum": 1, "maximum": views.MOST_DAYS,
                    "description": "How many days, counting the last one: 30 for the last 30 days."},
           "end_date": {"type": "string", "description": "The last day as a calendar date, YYYY-MM-DD. Not together "
                                                         "with end_days_ago."},
           "end_days_ago": {"type": "integer", "minimum": 0,
                            "description": "The last day as days before today. With neither, the last day is today."}},
          ("days",), read_only=True),
    _tool("get_records", "Food and exercise records",
          f"The food or the exercise records of up to {views.MOST_RECORD_DAYS} days, of one type or of all: how many, their calories, "
          "the sums of a food's nutrients or of an exercise's minutes, distance_km, steps and elevation_gain_m, each with how "
          "many records state it, and the records with their ids, oldest first. Without a type it gives the same sums for "
          f"each type in by_type. records is null when there are more than {views.MOST_RECORDS}; the sums cover all of them. "
          "Without any such food its sums are null, or 0 when nothing was eaten on each of the days. "
          "With food, nothing_eaten has the days on which the person said they ate nothing.",
          {"kind": {"type": "string", "enum": ["food", "exercise"], "description": "Which records."},
           "type": {**_CHANGES["properties"]["type"], "description": "Only records of this type of that kind: a food's or an "
                                                                     "exercise's, as in log_food and log_exercise."},
           "from_date": {"type": "string", "description": "The first day, YYYY-MM-DD."},
           "to_date": {"type": "string", "description": "The last day, YYYY-MM-DD. Without it, today."}},
          ("kind", "from_date"), read_only=True),
    _tool("get_scans", "Scans",
          "The body-composition scans, oldest first, with their ids and the change from the first to the last returned.",
          {"from_date": {"type": "string", "description": "Leave out scans before this date, YYYY-MM-DD."},
           "to_date": {"type": "string", "description": "Leave out scans after this date, YYYY-MM-DD."}}, read_only=True),
    _tool("get_latest_weight", "Latest weight",
          "The most recent body-weight record of any day, or null when none was ever saved, and weight_unit, the unit "
          "set in the app.", {}, read_only=True),
    _tool("set_weight_unit", "Set weight unit",
          "Set the unit in which the app shows body weight and a scan's masses, and in which a weight without a unit is "
          "taken. Only when the person asks to change it. No record changes.",
          {"unit": {**schema.WEIGHT_UNIT.json(), "description": "The unit they asked for."}}, ("unit",)),
    _tool("set_targets", "Set targets",
          "Set, change or end the person's own daily targets for net calories, protein, fat, carbs and fiber from a start "
          "day on, only as they asked. The day can be in the past: each holds until its own next "
          "later entry, and its entry of the same day is replaced. One call has one start day. Returns in saved what holds "
          "from that day on, in the words to say, every entry of each of the five, by date, and with eat_kcal what it was "
          "converted to, with the text to say.",
          {"net_kcal": _TARGETS["net_kcal"], "eat_kcal": _EAT, **_TARGETS, **_RULES, **_START_DAY}),
    _tool("delete_targets", "Delete target entry",
          "Delete entries of targets that were a mistake, by the day they start; the entry "
          "before each then holds for its days too. Returns in deleted what was deleted just now, and the entries left of each of the five, by date.",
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
          "its days too. Returns in deleted the start day of what was deleted just now, and the entries "
          "left, by date.", _START_DAY),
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
    "records_changed": "The day's records, targets or base burn changed after the recap. Call recap_day "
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


def _saved(records: Records, saved: list[dict]) -> list[dict]:
    """What was written, in the unit set in the same document."""
    return [views.in_shown_unit(records.written, record) for record in saved]


def _written(records: Records, data: dict, *days: str) -> dict:
    """The answer of a write that changed what a recap of ``days`` shows; it says when one is open."""
    return {**data, "close_open": True} if any(day in records.written["closes"] for day in days) else data


def _fed(records: Records, data: dict, zone: str | None) -> dict:
    """The answer of a write of food; it says when that took the mark off a day on which nothing was eaten."""
    if records.unmarked is None:
        return data
    day = dates.short(records.unmarked, dates.today(zone).isoformat())
    return {**data, "nothing_eaten_removed": f"{day} was marked as nothing eaten. The mark is removed, because food is logged for it now."}


def _fields(arguments: dict) -> dict:
    """What a tool was given for one record, without the request's ``days_ago``, which ``_when`` and ``_day`` read."""
    return {name: value for name, value in arguments.items() if name != "days_ago"}


def _metric(arguments: dict) -> dict:
    """The arguments with each amount of ``schema.TAKEN`` under its saved name and in its saved unit."""
    saved = dict(arguments)
    for field, (name, units) in schema.TAKEN.items():
        given, value, unit = name in saved, saved.pop(name, None), saved.pop(f"{name}_unit", None)
        if units and (unit not in units if value is not None else unit is not None):
            raise Invalid(f"{name}_unit", f"{name}_unit must be {', '.join(units[:-1])} or {units[-1]}, and goes with {name}.")
        if given:
            definition = schema.RECORDS["exercise"][field]
            if units and type(value) in (int, float) and abs(value) < math.inf:
                value = calc.converted(value, unit, definition.unit)
            saved[field] = definition.given(name, value)
    return saved


def _log_food(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    when = _when(arguments, zone)
    try:
        saved = records.add_many("food", [{**item, **when} for item in arguments["items"]])
    except Invalid as error:
        if error.parameter not in when:
            error.parameter = f"items[{error.index}].{error.parameter}"
        raise
    return _written(records, _fed(records, {"saved": saved}, zone), when["date"])


def _log_one(kind: str):
    def run(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
        when = _when(arguments, zone)
        saved = records.add_many(kind, [{**_metric(_fields(arguments)), **when}])
        return _written(records, {"saved": _saved(records, saved)}, when["date"])
    return run


def _log_scan(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return {"saved": _saved(records, records.add_many("scan", [{**_fields(arguments), "date": _day(arguments, zone)}]))}


def _update_record(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    changes = arguments["changes"]
    document = records.read()
    before = [r["date"] for kind in KINDS for r in document[kind] if r["id"] == arguments["id"]]
    try:
        if "type" in changes and changes["type"] is None:
            raise Invalid("type", "A record's type cannot be removed; give another one.")
        if "days_ago" in changes:
            changes = {**_fields(changes), "date": _day(changes, zone)}
        updated = records.change(arguments["id"], _metric(changes))
    except Invalid as error:
        if error.parameter != "changes":
            error.parameter = f"changes.{error.parameter}"
        raise
    days = [] if updated["kind"] == "scan" else [*before, updated["date"]]
    return _written(records, _fed(records, {"updated": views.in_shown_unit(records.written, updated)}, zone), *days)


def _set_nothing_eaten(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    day, today, marked = _day(arguments, zone), dates.today(zone).isoformat(), arguments["marked"]
    changed, said = records.set_nothing_eaten(day, today, marked), dates.short(day, today)
    text = (f"{said} is saved as a day on which nothing was eaten." if marked else
            f"{said} was not marked as nothing eaten." if not changed else
            f"{said} is no longer marked as nothing eaten. It has no food record now.")
    return _written(records, {"date": day, "nothing_eaten": marked, "changed": changed, "text": text}, *([day] if changed else []))


def _delete_record(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    deleted = records.delete(arguments["id"])
    return _written(records, {"deleted": views.in_shown_unit(records.written, deleted)},
                    *([] if deleted["kind"] == "scan" else [deleted["date"]]))


def _not_known(amounts: dict) -> dict:
    """``amounts`` of days without ``eaten_known``: what was eaten is not 0 but None."""
    return {key: None if key in ("kcal", "kcal_eaten", *calc.NUTRIENTS) else value for key, value in amounts.items()}


def _summary(saved: dict) -> dict:
    """A day summary without its totals. The day's own are the ones to read: those have 0 also when it was not known at closing."""
    return {key: value for key, value in saved.items() if key != "totals"}


def _day_view(document: dict, day: str) -> dict:
    """The dashboard's day without what only older apps read, and since when its targets hold.
    ``calories`` says what ``split`` does. Without ``eaten_known`` the amounts eaten are not 0 but None."""
    shown = {key: value for key, value in views.day(document, day).items() if key != "split"}
    shown["summary"] = shown["summary"] and _summary(shown["summary"])
    if not shown["eaten_known"]:
        shown["calories"] = None
        shown["totals"] = _not_known(shown["totals"])
        shown["targets"] = [{**row, "eaten": None, "pct": None} for row in shown["targets"]]
    return {**views.without_app_fields(shown), "target_starts": views.target_starts(document, day)}


def _get_day(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return _day_view(records.read(), _day(arguments, zone))


def _get_range(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    kind, day, today = arguments["kind"], arguments.get("date"), dates.today(zone).isoformat()
    if day is None:
        day = dates.ranges_ago(kind, arguments.get("ago", 0), today)
    elif "ago" in arguments:
        raise Invalid("ago", "Give date or ago, not both.")
    try:
        shown = views.without_app_fields(views.date_range(records.read(), kind, day, today))
        return shown if shown["counted"] else {**shown, "food_types": _not_known(shown["food_types"])}
    except Invalid as error:
        raise Invalid("date" if error.parameter == "day" else error.parameter, error.message.replace("day must", "date must")) from None


def _get_period(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    try:
        end = dates.resolve(arguments.get("end_date"), arguments.get("end_days_ago"), zone)
    except Invalid as error:
        raise Invalid(f"end_{error.parameter}", f"end_{error.parameter} is not usable: {error.message}") from None
    shown = views.without_app_fields(views.period(records.read(), end, arguments["days"]))
    shown["per_day"] = [one if one["eaten_known"] else _not_known(one) for one in shown["per_day"]]
    if not any(one["eaten_known"] for one in shown["per_day"]):
        shown.update({key: shown[key] and _not_known(shown[key]) for key in ("sums", "averages")})
    return shown


def _get_records(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    kind = schema.Choice(("food", "exercise")).given("kind", arguments["kind"])
    to_date = arguments["to_date"] if "to_date" in arguments else _day({}, zone)
    found = views.records(records.read(), kind, arguments["from_date"], to_date, arguments.get("type"))
    days = (date.fromisoformat(found["to_date"]) - date.fromisoformat(found["from_date"])).days + 1
    unknown = kind == "food" and not found["count"] and len(found["nothing_eaten"]) < days
    return _not_known(found) if unknown else found


def _get_scans(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return views.without_app_fields(views.scans(records.read(), arguments.get("from_date"), arguments.get("to_date")))


def _get_latest_weight(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return views.latest_weight(records.read())


def _set_weight_unit(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return {"weight_unit": records.set_weight_unit(arguments["unit"])}


def _set_targets(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    day = _day(arguments, zone)
    entries = records.set_targets(day, arguments)
    names_ = [name for name in TARGETS if name in arguments or name == "net_kcal" and "eat_kcal" in arguments]
    answer = {"saved": {"date": day, "text": views.targets_in_words(records.written, names_, day)}, "targets": entries}
    return {**answer, "converted": views.eaten_as_net(records.written, day)} if "eat_kcal" in arguments else answer


def _delete_targets(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    day, names_ = _day(arguments, zone), arguments["names"]
    left = records.delete_targets(day, names_)
    return {"deleted": {"date": day, "names": names_}, "targets": left}


def _set_resting_burn(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return {"resting": records.set_resting(_day(arguments, zone), arguments["kcal"])}


def _delete_resting_burn(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    day = _day(arguments, zone)
    left = records.delete_resting(day)
    return {"deleted": {"date": day}, "resting": left}


def _recap_day(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    day = _day(arguments, zone)
    records.open_close(day, turn)
    return {**_day_view(records.written, day), "close": "open"}


def _save_day_summary(arguments: dict, records: Records, zone: str | None, turn: str) -> dict:
    return {"summary": _summary(records.save_summary(_day(arguments, zone), arguments["text"], turn))}


_RUN = {"log_food": _log_food, "log_exercise": _log_one("exercise"), "log_weight": _log_one("weight"),
        "log_scan": _log_scan, "update_record": _update_record, "delete_record": _delete_record,
        "set_nothing_eaten": _set_nothing_eaten, "get_day": _get_day,
        "get_range": _get_range, "get_period": _get_period, "get_records": _get_records, "get_scans": _get_scans, "get_latest_weight": _get_latest_weight,
        "set_weight_unit": _set_weight_unit, "set_targets": _set_targets, "delete_targets": _delete_targets, "set_resting_burn": _set_resting_burn,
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
    except Unusable as error:
        return {"status": "error", "error": error.code, "message": error.message}
    except NotFound:
        return {"status": "error", "error": "not_found",
                "message": f"No record has the id {arguments['id']}. Find it with get_day, get_records or get_scans."}
    except CloseRefused as error:
        return {"status": "error", "error": "close_refused", "reason": error.reason, "message": _REFUSED[error.reason]}
