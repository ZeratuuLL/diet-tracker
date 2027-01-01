"""What the dashboards and the reading tools show, built from the records document.

``calc`` does the arithmetic. Every number here is final: nothing that receives a view
adds, rounds or converts. ``README.md`` describes the shapes.
"""
from datetime import date, timedelta

from . import calc, schema
from .schema import BODY_MASSES, MASSES, MEASURES, Invalid, valid_date
from .store import in_force, on_day

MOST_DAYS = 30
MOST_RECORD_DAYS, MOST_RECORDS = 366, 100   # of ``records``
TREND_DAYS = 14
_TRACKERS = {"protein_g": "Protein", "fat_g": "Fat", "carbs_g": "Carbs", "fiber_g": "Fiber"}
_TO_REACH = ("protein_g", "fiber_g")   # targets a day is meant to reach; the others are limits


def _clock(record: dict) -> tuple:
    """Order by day, then time with none last. Records are kept, and sorted, in the order they were created."""
    return record["date"], record["time"] is None, record["time"] or ""


def _on(document: dict, kind: str, day: str) -> list[dict]:
    return sorted(on_day(document, kind, day), key=_clock)


def _by_type(kind: str, records: list[dict]) -> dict[str, list[dict]]:
    """The records of each type that has any, in the order of the types."""
    return {name: some for name in schema.RECORDS[kind]["type"].values if (some := [r for r in records if r["type"] == name])}


def _weekday(day: date) -> str:
    return day.strftime("%A")


def weight_unit(document: dict) -> str:
    """The unit in which every body weight and mass is shown."""
    return document["preferences"]["weight_unit"]


def in_shown_unit(document: dict, record: dict) -> dict:
    """A record as an answer gives it: a weight or a scan has its amounts in the shown unit, with ``unit``."""
    given = {field: name for name, field in BODY_MASSES.get(record["kind"], {}).items()}
    if not given:
        return record
    unit = weight_unit(document)
    shown = {given.get(field, field): calc.mass(value, unit) if field in given and value is not None else value
             for field, value in record.items()}
    return {**shown, "unit": unit if any(shown[name] is not None for name in given.values()) else None}


def latest(weights: list[dict]) -> dict | None:
    """The most recent of these weight records."""
    return max(reversed(weights), key=_clock, default=None)


def latest_weight(document: dict) -> dict:
    """The most recent weight record, None without one, and the shown unit."""
    weight = latest(document["weight"])
    return {"weight": weight and in_shown_unit(document, weight), "weight_unit": weight_unit(document)}


def _shown_weight(document: dict, day: str) -> dict | None:
    """The day's latest weigh-in."""
    weights = _on(document, "weight", day)
    return {"value": calc.mass(weights[-1]["kg"], weight_unit(document)), "unit": weight_unit(document)} if weights else None


def weight_change(document: dict, day: str) -> dict | None:
    """From the shown weight of the last earlier day with one to that of ``day``; None without both."""
    shown, before = _shown_weight(document, day), _weight_before(document, day)
    if shown is None or before is None:
        return None
    return {"value": calc.change(before["value"], shown["value"]), "since": before["date"]}


def _weight_before(document: dict, day: str) -> dict | None:
    """The date and shown value of the last weigh-in before ``day``."""
    last = max((record["date"] for record in document["weight"] if record["date"] < day), default=None)
    return last and {"date": last, "value": _shown_weight(document, last)["value"]}


def weight_trend(document: dict, day: str) -> dict:
    """The shown weight of each day that has one, in the ``TREND_DAYS`` days up to and including ``day``."""
    start = date.fromisoformat(day) - timedelta(days=TREND_DAYS - 1)
    points, unit = [], None
    for after in range(TREND_DAYS):
        date_ = (start + timedelta(days=after)).isoformat()
        weight = _shown_weight(document, date_)
        if weight:
            unit = weight["unit"]
            points.append({"date": date_, "value": weight["value"]})
    return {"days": TREND_DAYS, "start": start.isoformat(), "end": day, "unit": unit, "points": points}


def _unit_and_kind(name: str) -> dict:
    return {"unit": "kcal" if name == "kcal" else "g", "kind": "reach" if name in _TO_REACH else "limit"}


def _targets(document: dict, day: str, totals: dict) -> list[dict]:
    """The day against its calorie budget and targets. Calories burned add to the budget only."""
    rows = []
    for name, entries in document["targets"].items():
        entry = in_force(entries, day)
        if entry is None or entry["value"] is None:
            continue
        kcal = name == "kcal"
        rows.append({"name": name, **_unit_and_kind(name),
                     **calc.against(entry["value"], totals["kcal_eaten" if kcal else name],
                                    totals["kcal_burned"] if kcal else 0),
                     "estimated": totals["estimated"]["net" if kcal else "eaten"]})
    return rows


def target_starts(document: dict, day: str) -> dict[str, str | None]:
    """Since when the budget and each target, or none, holds on ``day``; None where no entry does."""
    return {name: (in_force(entries, day) or {"date": None})["date"] for name, entries in document["targets"].items()}


def _energy(document: dict, day: str, food: list[dict], totals: dict) -> dict:
    """The day's base burn and since when it, or none, holds, exercise, both together, and net."""
    entry = in_force(document["resting"], day) or {"kcal": None, "date": None}
    return {"resting": entry["kcal"], "resting_since": entry["date"],
            **calc.energy(totals, entry["kcal"], bool(food))}


def day(document: dict, date_: str) -> dict:
    """The day's records and its figures."""
    shown = date.fromisoformat(valid_date(date_))
    food, exercise = _on(document, "food", date_), _on(document, "exercise", date_)
    totals = calc.totals(food, exercise)
    against = _targets(document, date_, totals)
    budget = next((row["budget"] for row in against if row["name"] == "kcal"), None)
    summary = next((s for s in document["day_summary"] if s["date"] == date_), None)
    return {"date": date_, "weekday": _weekday(shown), "has_records": bool(food or exercise),
            "totals": totals, "energy": _energy(document, date_, food, totals),
            "calories": calc.calories(totals, budget, [record for record in food if record["type"] == "alcohol"]), "split": calc.split(totals), "targets": against,
            "food": food, "exercise": exercise,
            "weight": _shown_weight(document, date_),
            "weights": [in_shown_unit(document, record) for record in _on(document, "weight", date_)],
            "summary": summary and {key: summary[key] for key in ("text", "totals", "confirmed_at")}}


def _length(km: int | float) -> str:
    return f"{calc.rounded(calc.converted(km, 'km', 'm'), calc.WHOLE)} m" if km < 1 else f"{calc.rounded(km, calc.HUNDREDTH)} km"


def _short(day: str, year_of: str) -> str:
    """"Dec 28", with the year when ``year_of`` is a date of another."""
    shown = date.fromisoformat(day)
    return f"{shown:%b} {shown.day}{'' if day[:4] == year_of[:4] else f', {shown.year}'}"


def _measured(record: dict) -> list[str]:
    """Everything an exercise states in numbers, and its intensity, in words."""
    km, words = record["distance_km"], []
    if km is not None:
        words.append(_length(km))
    return words + [f"{record[field]}{unit}" for field, unit in (
        ("minutes", " min"), ("steps", " steps"), ("incline_pct", "% incline"), ("elevation_gain_m", " m up"),
        ("pack_weight_kg", " kg pack"), ("intensity", ""), ("avg_heart_rate", " bpm")) if record[field] is not None]


def _in_words(record: dict) -> dict:
    """A food or exercise with the words a dashboard writes: ``title`` and ``icon`` of its type, and ``detail``,
    which names it without repeating the type.

    An exercise's own words stand there only without a measurement, which they often repeat; those of ``other``
    say what it was and always do. It also has the ``name`` and distance that earlier iPhone builds read."""
    kind = record["kind"]
    words = _title_and_icon(kind, record["type"])
    if kind == "food":
        return {**record, **words, "detail": record["name"]}
    measured, note, km = _measured(record), record["note"], record["distance_km"]
    said = [note, *measured] if record["type"] == "other" else measured or ([note] if note else [])
    return {**record, **words, "detail": " · ".join(said), "name": note or words["title"],
            "distance": None if km is None else calc.rounded(km, calc.HUNDREDTH), "distance_unit": None if km is None else "km"}


def on_screen(shown: dict) -> dict:
    """``shown``, an answer of ``day``, as the dashboards get it: its foods and exercises in words, and its ``flow``."""
    shown = {**shown, **{kind: [_in_words(record) for record in shown[kind]] for kind in ("food", "exercise")}}
    return {**shown, "flow": _flow(shown)}


def _flow(shown: dict) -> dict:
    """How the calories of the day move step by step: the base burn, each food and exercise in one
    order, and the net. Empty without food and exercise."""
    resting, net = shown["energy"]["resting"], shown["energy"]["net"]
    # The sort keeps equals in place: food before exercise, and each as in its list.
    items = sorted([*shown["food"], *shown["exercise"]], key=lambda record: (*_clock(record), record["created_at"]))
    if not items:
        return {"low": 0, "high": 0, "steps": []}
    # ``name`` and ``type`` are for iPhone builds from before ``title``.
    steps = [{**{key: record[key] for key in ("kind", "id", "title", "icon", "detail", "name")},
              "type": record["type"] if record["kind"] == "exercise" else None,
              "kcal": record["kcal"] if record["kind"] == "food" else -record["kcal"]} for record in items]
    if resting is not None:
        since = _short(shown["energy"]["resting_since"], shown["date"])
        steps.insert(0, _bare_step("base", -resting, f"{resting} a day since {since}"))
    spans = calc.levels([step["kcal"] for step in steps])
    if net is not None:
        steps.append(_bare_step("net", net, ""))
        spans.append((0, net))
    reached = [0, *(level for span in spans for level in span)]
    return {"low": min(reached), "high": max(reached),
            "steps": [{**step, "from": start, "to": end} for step, (start, end) in zip(steps, spans)]}


def _bare_step(kind: str, kcal: int, detail: str) -> dict:
    """A step that is no record."""
    words = schema.type_of("steps", kind)
    return {"kind": kind, "id": None, "title": words["name"], "icon": words["icon"], "detail": detail,
            "name": None, "type": None, "kcal": kcal}


def without_old_net(value):
    """``value`` without calories eaten minus exercise, which only older apps read: net is in ``energy``."""
    if isinstance(value, list):
        return [without_old_net(inner) for inner in value]
    if not isinstance(value, dict):
        return value
    kept = {key: without_old_net(inner) for key, inner in value.items() if key != "kcal_net"}
    if isinstance(kept.get("estimated"), dict):
        kept["estimated"].pop("net", None)
    return kept


def period(document: dict, end: str, days: int) -> dict:
    """The ``days`` days up to and including ``end``."""
    last = date.fromisoformat(valid_date(end, "end_date"))
    if type(days) is not int or not 1 <= days <= MOST_DAYS:
        raise Invalid("days", f"days must be a whole number from 1 to {MOST_DAYS}.")
    if last.toordinal() < days:
        raise Invalid("end_date", "end_date is too early for this many days.")
    per_day, all_food, all_exercise, points, unit = [], [], [], [], None
    for back in reversed(range(days)):
        shown = last - timedelta(days=back)
        date_ = shown.isoformat()
        food, exercise = _on(document, "food", date_), _on(document, "exercise", date_)
        all_food += food
        all_exercise += exercise
        totals = calc.totals(food, exercise)
        per_day.append({"date": date_, "weekday": _weekday(shown), "has_records": bool(food or exercise), **totals,
                        "energy": _energy(document, date_, food, totals)})
        weight = _shown_weight(document, date_)
        if weight:
            unit = weight["unit"]
            points.append({"date": date_, "value": weight["value"]})
    sums = calc.totals(all_food, all_exercise)
    counted = sum(entry["has_records"] for entry in per_day)
    return {"start": per_day[0]["date"], "end": end, "days": days, "days_with_records": counted, "per_day": per_day,
            "sums": {key: sums[key] for key in ("kcal_eaten", "kcal_burned", *calc.NUTRIENTS)},
            "averages": calc.averages(sums, counted), "estimated": sums["estimated"],
            "energy": calc.net_average([entry["energy"]["net"] for entry in per_day]),
            "weight": {"unit": unit, "points": points,
                       "change": calc.change(points[0]["value"], points[-1]["value"]) if len(points) > 1 else None}}


def week(document: dict, day: str, today: str) -> dict:
    """The week from Monday to Sunday that holds ``day``, seen on ``today``. ``calc.week`` has its arithmetic."""
    shown, now = date.fromisoformat(valid_date(day, "day")), date.fromisoformat(valid_date(today, "today"))
    monday, this_monday = (one - timedelta(days=one.weekday()) for one in (shown, now))
    days = [_week_day(document, (monday + timedelta(days=after)).isoformat(), today) for after in range(7)]
    foods = [record for one in days if one["state"] == "counted" for record in one["food"]]
    exercises = [record for one in days if one["date"] < today for record in one["exercise"]]
    sums = calc.week(days, _weight_before(document, days[0]["date"]), _by_type("food", foods), _by_type("exercise", exercises))
    aimed = {name for name in _TRACKERS if any(one["items"][name]["goal"] is not None for one in days)}
    return {"start": days[0]["date"], "end": days[-1]["date"], "today": today,
            "title": {0: "This week", 7: "Last week"}.get((this_monday - monday).days),
            "previous": (monday - timedelta(days=7)).isoformat(),
            "next": (monday + timedelta(days=7)).isoformat() if monday < this_monday else None,
            "empty": not any(one["food"] or one["exercise"] or one["weight"] for one in days),
            "counted": sums["counted"], "partial": _partial(sums["counted"], [one["state"] for one in days]),
            "days": [{"date": one["date"], "state": one["state"]} for one in days],
            "net": {"value": sums["net"]["value"], "unit": "kcal", "days": sums["net"]["days"],
                    "note": f"{sums['net']['days']} of 7 days" if sums["net"]["days"] else
                    "No base burn on days with food" if sums["counted"] else "No finished day with food"},
            **_week_weight(document, days, sums, monday == this_monday),
            "calories": _calories_card(days, sums) if any(one["food"] or one["exercise"] for one in days) else None,
            "no_goals": None if aimed else "No goals set, so there are no percentages to show. You can set one in chat.",
            "trackers": [_tracker(name, name in aimed, sums["items"][name], sums["counted"], [one["items"][name] for one in days])
                         for name in _TRACKERS] if any(one["food"] for one in days) else [],
            "food_types": {"kcal": sums["food_kcal"], "rows": [
                {"type": row["type"], **_title_and_icon("food", row["type"]), **{key: row[key] for key in ("count", "kcal", "pct")}}
                for row in sums["food"]]},
            "exercise": {"count": len(exercises), "kcal": sums["exercise_kcal"], "rows": [
                {"type": row["type"], **_title_and_icon("exercise", row["type"]), "count": row["count"], "kcal": row["kcal"],
                 "detail": _stated(row)} for row in sums["exercise"]]}}


def _week_day(document: dict, date_: str, today: str) -> dict:
    """A day of a week: its records and figures. A day after ``today`` has its goals only."""
    future = date_ > today
    food, exercise = ([], []) if future else (_on(document, kind, date_) for kind in ("food", "exercise"))
    weight = None if future else _shown_weight(document, date_)
    totals = calc.totals(food, exercise)
    energy = _energy(document, date_, food, totals)
    against = {row["name"]: row for row in _targets(document, date_, totals)}
    items = {}
    for name in ("kcal", *_TRACKERS):
        row = against.get(name, {"budget": None, "pct": None, "over": None})
        items[name] = {"amount": totals["kcal_eaten" if name == "kcal" else name] if food else None,
                       "goal": row["budget"], **{key: row[key] if food else None for key in ("pct", "over")}}
    return {"date": date_, "state": "future" if future else "today" if date_ == today else "counted" if food else "empty",
            "food": food, "exercise": exercise, "weight": weight and {"date": date_, "value": weight["value"]}, "items": items,
            "resting": energy["resting"], "burned": None if future else energy["burned"], "net": energy["net"]}


def _partial(counted: int, states: list[str]) -> str | None:
    """Which days of a week are not counted; None when all are."""
    if counted == 7:
        return None
    left_out = [f"{states.count('empty')} without food"] if "empty" in states else []
    left_out += ["today is still open"] if "today" in states else []
    left_out += [f"{states.count('future')} to come"] if "future" in states else []
    return f"{f'{counted} of 7 days counted' if counted else 'No day counted yet'}: {', '.join(left_out)}."


def _days(number: int) -> str:
    return "1 day" if number == 1 else f"{number} days"


def _week_weight(document: dict, days: list[dict], sums: dict, current: bool) -> dict:
    """A week's ``weight`` and the ``weight_line`` of its days."""
    weight, change, scale = sums["weight"], sums["change"], sums["scale"]
    if weight is None:
        return {"weight": {"value": None, "unit": None, "date": None, "note": "No weigh-in", "change": None}, "weight_line": None}
    unit = weight_unit(document)
    figure = f"{weight['value']} {unit}"
    return {"weight": {"value": weight["value"], "unit": unit, "date": weight["date"], "change": change,
                       "note": "first weigh-in" if change is None else f"now {figure}" if current else
                       f"{figure} on {_short(weight['date'], days[-1]['date'])}"},
            "weight_line": {"unit": unit, "low": scale["low"], "high": scale["high"],
                            "ticks": [{"value": tick, "label": f"{tick:.1f}"} for tick in scale["ticks"]],
                            "points": [one["weight"] and {"value": one["weight"]["value"], "label": f"{one['weight']['value']} {unit}"}
                                       for one in days]}}


def _calories_card(days: list[dict], sums: dict) -> dict:
    """What was burned and eaten on each day of a week, in parts, and how the day stands against its budget."""
    def parts(kind: str, records: list[dict]) -> list[dict]:
        return [part(kind, name, calc.summed(kind, some)["kcal"]) for name, some in _by_type(kind, records).items()]

    def part(kind: str, type_: str, kcal: int) -> dict:
        words = _title_and_icon(kind, type_)
        return {"type": type_, **words, "kcal": kcal, "detail": f"{words['title']}, {kcal} kcal"}

    def shown(one: dict) -> dict:
        eaten, budget, over = (one["items"]["kcal"][key] for key in ("amount", "goal", "over"))
        return {"date": one["date"], "state": one["state"], "net": one["net"],
                "budget": None if eaten is None else budget,
                "note": "no food" if one["state"] == "empty" else None,
                "burned": None if one["burned"] is None else {
                    "kcal": one["burned"], "parts": [part("steps", "base", one["resting"]), *parts("exercise", one["exercise"])]},
                "eaten": None if eaten is None else {"kcal": eaten, "parts": parts("food", one["food"])},
                "goal": None if over is None or one["state"] != "counted" else {
                    "over": over, "note": f"{over} over" if over else None, "spoken": f"{over} kcal over" if over else "on goal",
                    "detail": f"{eaten} of {budget} kcal"}}

    week, met = sums["items"]["kcal"], sums["calories"]["on_goal"]
    return {**{key: week[key] for key in ("average", "pct", "goal_days")}, "high": sums["calories"]["high"],
            "headline": {"met": met, "days": week["goal_days"], "note": f"{met} of {_days(week['goal_days'])} on goal"}
            if week["goal_days"] else None, "days": [shown(one) for one in days]}


def _tracker(name: str, aimed: bool, sums: dict, counted: int, days: list[dict]) -> dict:
    """One nutrient of a week: its figures, and each day's with what a tap on it says."""
    form = _unit_and_kind(name)

    def detail(item: dict) -> str:
        if item["amount"] is None:
            return ""
        return (f"{item['amount']} {form['unit']}" if item["goal"] is None else
                f"{item['pct']}% · {item['amount']} of {item['goal']} {form['unit']}")
    some = 0 < sums["goal_days"] < counted
    return {"name": name, "title": _TRACKERS[name], **form, "no_goal": None if aimed else "No goal set", **sums,
            "pct_note": _days(sums["goal_days"]) if some else None,
            "days": [{**{key: item[key] for key in ("amount", "goal", "pct")}, "detail": detail(item)} for item in days]}


def _stated(row: dict) -> str:
    """The distance and minutes that the exercises of a type state together, and in how many of them when not in all."""
    words = []
    for field, written in (("distance_km", _length), ("minutes", "{} min".format)):
        total, stating = row[field]["sum"], row[field]["records"]
        if stating:
            words.append(written(total) + ("" if stating == row["count"] else f" in {stating} of {row['count']}"))
    return " · ".join(words)


def _title_and_icon(kind: str, type_: str) -> dict:
    entry = schema.type_of(kind, type_)
    return {"title": entry["name"], "icon": entry["icon"]}


def records(document: dict, kind: str, from_date: str, to_date: str, type_: str | None = None) -> dict:
    """The foods or exercises of ``from_date`` to ``to_date``, both included, and their sums: of ``type_``,
    or of all with the same sums for each type."""
    first, last = valid_date(from_date, "from_date"), valid_date(to_date, "to_date")
    if not 0 <= (date.fromisoformat(last) - date.fromisoformat(first)).days < MOST_RECORD_DAYS:
        raise Invalid("from_date", f"from_date must be on or before {last}, and the days from it to that one at most "
                                   f"{MOST_RECORD_DAYS}.")
    types = schema.RECORDS[kind]["type"]
    wanted = types.values if type_ is None else [types.given("type", type_)]
    found = sorted((record for record in document[kind] if first <= record["date"] <= last and record["type"] in wanted),
                   key=_clock)
    answer = {"kind": kind, "type": type_, "from_date": first, "to_date": last, **calc.summed(kind, found)}
    if type_ is None:
        answer["by_type"] = [{"type": name, **calc.summed(kind, some)} for name, some in _by_type(kind, found).items()]
    return {**answer, "records": found if len(found) <= MOST_RECORDS else None}


def scans(document: dict, from_date: str | None = None, to_date: str | None = None) -> dict:
    """The scans, oldest first, all or from ``from_date`` to ``to_date`` including both."""
    first = from_date and valid_date(from_date, "from_date")
    last = to_date and valid_date(to_date, "to_date")
    ordered = sorted(document["scan"], key=lambda scan: scan["date"])
    rows = []
    for scan in ordered:
        if (first and scan["date"] < first) or (last and scan["date"] > last):
            continue
        shown, fat = in_shown_unit(document, scan), scan["body_fat_pct"]
        rows.append({**{field: shown[field] for field in ("id", "date", "method", *MEASURES, "note")},
                     "body_fat_pct": None if fat is None else calc.rounded(fat, calc.TENTH)})
    change = None
    if len(rows) > 1:
        change = {"from": rows[0]["date"], "to": rows[-1]["date"],
                  **{field: calc.change(rows[0][field], rows[-1][field]) for field in MEASURES}}
    any_mass = any(row[field] is not None for row in rows for field in MASSES)
    return {"unit": weight_unit(document) if any_mass else None, "scans": rows, "change": change}
