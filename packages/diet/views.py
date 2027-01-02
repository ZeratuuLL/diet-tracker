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
_TO_REACH = ("protein_g", "fiber_g")   # targets a day is meant to reach; the others are limits


def _clock(record: dict) -> tuple:
    """Order by day, then time with none last. Records are kept, and sorted, in the order they were created."""
    return record["date"], record["time"] is None, record["time"] or ""


def _on(document: dict, kind: str, day: str) -> list[dict]:
    return sorted(on_day(document, kind, day), key=_clock)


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
    shown = _shown_weight(document, day)
    since = max((record["date"] for record in document["weight"] if record["date"] < day), default=None)
    if shown is None or since is None:
        return None
    return {"value": calc.change(_shown_weight(document, since)["value"], shown["value"]), "since": since}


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


def _targets(document: dict, day: str, totals: dict) -> list[dict]:
    """The day against its calorie budget and targets. Calories burned add to the budget only."""
    rows = []
    for name, entries in document["targets"].items():
        entry = in_force(entries, day)
        if entry is None or entry["value"] is None:
            continue
        kcal = name == "kcal"
        rows.append({"name": name, "unit": "kcal" if kcal else "g", "kind": "reach" if name in _TO_REACH else "limit",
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
    return {"date": date_, "weight_unit": weight_unit(document), "weekday": _weekday(shown), "has_records": bool(food or exercise),
            "totals": totals, "energy": _energy(document, date_, food, totals),
            "calories": calc.calories(totals, budget, [record for record in food if record["type"] == "alcohol"]), "split": calc.split(totals), "targets": against,
            "food": food, "exercise": exercise,
            "weight": _shown_weight(document, date_),
            "weights": [in_shown_unit(document, record) for record in _on(document, "weight", date_)],
            "summary": summary and {key: summary[key] for key in ("text", "totals", "confirmed_at")}}


def _measured(record: dict) -> list[str]:
    """Everything an exercise states in numbers, and its intensity, in words."""
    km, words = record["distance_km"], []
    if km is not None:
        words.append(f"{calc.rounded(calc.converted(km, 'km', 'm'), calc.WHOLE)} m" if km < 1 else
                     f"{calc.rounded(km, calc.HUNDREDTH)} km")
    return words + [f"{record[field]}{unit}" for field, unit in (
        ("minutes", " min"), ("steps", " steps"), ("incline_pct", "% incline"), ("elevation_gain_m", " m up"),
        ("pack_weight_kg", " kg pack"), ("intensity", ""), ("avg_heart_rate", " bpm")) if record[field] is not None]


def _in_words(record: dict) -> dict:
    """A food or exercise with the words a dashboard writes: ``title`` and ``icon`` of its type, and ``detail``,
    which names it without repeating the type.

    An exercise's own words stand there only without a measurement, which they often repeat; those of ``other``
    say what it was and always do. It also has the ``name`` and distance that earlier iPhone builds read."""
    kind = record["kind"]
    type_ = schema.type_of(kind, record["type"])
    words = {"title": type_["name"], "icon": type_["icon"]}
    if kind == "food":
        return {**record, **words, "detail": record["name"]}
    measured, note, km = _measured(record), record["note"], record["distance_km"]
    said = [note, *measured] if record["type"] == "other" else measured or ([note] if note else [])
    return {**record, **words, "detail": " · ".join(said), "name": note or type_["name"],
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
        since = date.fromisoformat(shown["energy"]["resting_since"])
        year = "" if shown["date"].startswith(f"{since.year:04}") else f", {since.year}"
        steps.insert(0, _bare_step("base", -resting, f"{resting} a day since {since:%b} {since.day}{year}"))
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
    return {"weight_unit": weight_unit(document), "start": per_day[0]["date"], "end": end, "days": days, "days_with_records": counted, "per_day": per_day,
            "sums": {key: sums[key] for key in ("kcal_eaten", "kcal_burned", *calc.NUTRIENTS)},
            "averages": calc.averages(sums, counted), "estimated": sums["estimated"],
            "energy": calc.net_average([entry["energy"]["net"] for entry in per_day]),
            "weight": {"unit": unit, "points": points,
                       "change": calc.change(points[0]["value"], points[-1]["value"]) if len(points) > 1 else None}}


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
        each = {name: [record for record in found if record["type"] == name] for name in wanted}
        answer["by_type"] = [{"type": name, **calc.summed(kind, some)} for name, some in each.items() if some]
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
    return {"weight_unit": weight_unit(document), "unit": weight_unit(document) if any_mass else None, "scans": rows, "change": change}
