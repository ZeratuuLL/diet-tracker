"""What the dashboards and the reading tools show, built from the records document.

``calc`` does the arithmetic. Every number here is final: nothing that receives a view
adds, rounds or converts. ``README.md`` describes the shapes.
"""
from datetime import date, timedelta

from . import calc, dates, schema
from .schema import BODY_MASSES, MASSES, MEASURES, Invalid, valid_date
from .store import in_force, on_day

MOST_DAYS = 30
MOST_RECORD_DAYS, MOST_RECORDS = 366, 100   # of ``records``
_TRACKERS = {"protein_g": "Protein", "fat_g": "Fat", "carbs_g": "Carbs", "fiber_g": "Fiber"}
_RANGE_TITLES = {"week": {"current": "This week", "last": "Last week"}, "last7": {"current": "Last 7 days"}}
_SIGNS = {"le": "\u2264", "ge": "\u2265", "eq": "="}
_IN_WORDS = {"le": "at most ", "ge": "at least ", "eq": "exactly "}
_ONLY_DRAWN = ("level", "cut", "up", "low", "high", "ticks")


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
    return document["profile"]["weight_unit"]


def _profile(document: dict) -> dict:
    """What every answer of the dashboard has of the person."""
    return {"profile_name": document["profile"]["name"], "weight_unit": weight_unit(document)}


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


def _target_on(document: dict, name: str, day: str) -> dict:
    """The value and rule of the target in force; None for both when there is none, or none any more."""
    return in_force(document["profile"]["targets"][name], day) or {"value": None, "rule": None}


def _against(value: int | float | None, target: dict) -> dict:
    """``calc.compare``, with None for all without a value or a target."""
    if value is None or target["value"] is None:
        return dict.fromkeys(("pct", "met", "level"))
    return calc.compare(value, target["value"], target["rule"])


def _targets(document: dict, day: str, food: list[dict], totals: dict, energy: dict) -> list[dict]:
    """The day against what it may eat and its targets. The calories it may eat are the base burn, the net target and
    exercise together, and there are none to show without the first two or when they come to 0 or less. Whether they
    are ``met`` and their ``level`` are those of the day's net against its target. A day without food meets nothing."""
    def row(name: str, unit: str, target: dict, against: dict, compared: dict, estimated: bool) -> dict:
        # ``kind`` is for iPhone builds from before ``rule``.
        return {"name": name, "unit": unit, "kind": "reach" if target["rule"] == "ge" else "limit", "rule": target["rule"], **against,
                "met": compared["met"], "level": compared["level"], "estimated": estimated}

    rows, resting, net = [], energy["resting"], _target_on(document, "net_kcal", day)
    if None not in (resting, net["value"]) and resting + net["value"] + energy["exercise"] > 0:
        rows.append(row("kcal", "kcal", net, calc.against(resting + net["value"], totals["kcal_eaten"], energy["exercise"]),
                        _against(energy["net"], net), totals["estimated"]["net"]))
    for name in _TRACKERS:
        target = _target_on(document, name, day)
        if target["value"] is not None:
            rows.append(row(name, "g", target, calc.against(target["value"], totals[name]), _against(totals[name] if food else None, target),
                            totals["estimated"]["eaten"]))
    return rows


def eaten_as_net(document: dict, day: str) -> dict:
    """The calories to eat that were just set for ``day``, and the net target they were saved as, in words too."""
    resting, net = in_force(document["profile"]["resting"], day)["kcal"], _target_on(document, "net_kcal", day)["value"]
    return {"eat_kcal": resting + net, "resting": resting, "net_kcal": net,
            "text": f"{resting + net} kcal to eat a day is a net target of {_signed(net)} kcal with the base burn of {resting} kcal. "
                    "Exercise adds to what can be eaten."}


def targets_in_words(document: dict, names: list[str], day: str) -> list[str]:
    """What holds from ``day`` on for the targets that were just set for it, each in a sentence."""
    said = []
    for name in names:
        title, unit = ("Net", "kcal") if name == "net_kcal" else (_TRACKERS[name], "g")
        value, rule = (_target_on(document, name, day)[key] for key in ("value", "rule"))
        number = _signed(value) if value is not None and name == "net_kcal" else value
        margin = f", met within {calc.number(calc.margin(value))} {unit}" if rule == "eq" else ""
        said.append(f"{title}: no target." if value is None else f"{title}: {_IN_WORDS[rule]}{number} {unit} a day{margin}.")
    return said


def target_starts(document: dict, day: str) -> dict[str, str | None]:
    """Since when each target, or none, holds on ``day``; None where no entry does."""
    return {name: (in_force(entries, day) or {"date": None})["date"] for name, entries in document["profile"]["targets"].items()}


def _energy(document: dict, day: str, food: list[dict], totals: dict) -> dict:
    """The day's base burn and since when it, or none, holds, exercise, both together, and net."""
    entry = in_force(document["profile"]["resting"], day) or {"kcal": None, "date": None}
    return {"resting": entry["kcal"], "resting_since": entry["date"],
            **calc.energy(totals, entry["kcal"], bool(food))}


def day(document: dict, date_: str) -> dict:
    """The day's records and its figures."""
    shown = date.fromisoformat(valid_date(date_))
    food, exercise = _on(document, "food", date_), _on(document, "exercise", date_)
    totals = calc.totals(food, exercise)
    energy, net = _energy(document, date_, food, totals), _target_on(document, "net_kcal", date_)
    against = _targets(document, date_, food, totals, energy)
    budget = next((row["budget"] for row in against if row["name"] == "kcal"), None)
    summary = next((s for s in document["day_summary"] if s["date"] == date_), None)
    return {"date": date_, **_profile(document), "weekday": _weekday(shown), "has_records": bool(food or exercise),
            "totals": totals,
            "energy": {**energy, "net_target": net["value"], "net_rule": net["rule"], "net_met": _against(energy["net"], net)["met"]},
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


def without_app_fields(value):
    """``value`` without what only the apps read: the profile's name, what is for drawing, and calories eaten minus
    exercise, which is for older ones: net is in ``energy``."""
    if isinstance(value, list):
        return [without_app_fields(inner) for inner in value]
    if not isinstance(value, dict):
        return value
    kept = {key: without_app_fields(inner) for key, inner in value.items() if key not in ("profile_name", "kcal_net", *_ONLY_DRAWN)}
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
    return {**_profile(document), "start": per_day[0]["date"], "end": end, "days": days, "days_with_records": counted, "per_day": per_day,
            "sums": {key: sums[key] for key in ("kcal_eaten", "kcal_burned", *calc.NUTRIENTS)},
            "averages": calc.averages(sums, counted), "estimated": sums["estimated"],
            "energy": calc.net_average([entry["energy"]["net"] for entry in per_day]),
            "weight": {"unit": unit, "points": points,
                       "change": calc.change(points[0]["value"], points[-1]["value"]) if len(points) > 1 else None}}


def date_range(document: dict, kind: str, day: str, today: str) -> dict:
    """The range of ``kind`` that holds ``day``, seen on ``today``. ``dates.date_range`` has its dates and
    ``calc.date_range`` its arithmetic; the kinds differ in their dates and in a few words only."""
    start, length = dates.date_range(kind, day, today)
    current = dates.date_range(kind, today, today)[0]
    end = start + timedelta(days=length - 1)
    days = [_day_in_range(document, (start + timedelta(days=after)).isoformat(), today) for after in range(length)]
    foods = [record for one in days if one["state"] == "counted" for record in one["food"]]
    exercises = [record for one in days if one["date"] < today for record in one["exercise"]]
    sums = calc.date_range(days, _weight_before(document, days[0]["date"]), _by_type("food", foods), _by_type("exercise", exercises))
    eaten, empty = any(one["food"] for one in days), not any(one["food"] or one["exercise"] or one["weight"] for one in days)
    return {**_profile(document), "kind": kind, "start": start.isoformat(), "end": end.isoformat(), "length": length, "today": today,
            "title": _RANGE_TITLES[kind].get("current" if start == current else
                                             "last" if end + timedelta(days=1) == current else None),
            "previous": (start - timedelta(days=1)).isoformat(),
            "next": (end + timedelta(days=1)).isoformat() if end.isoformat() < today else None,
            "empty": empty,
            "counted": sums["counted"], "partial": _partial(sums["counted"], [one["state"] for one in days]),
            "days": [{"date": one["date"], "state": one["state"]} for one in days],
            "net": {"value": sums["net"]["value"], "unit": "kcal", "days": sums["net"]["days"],
                    "detail": f"{sums['net']['days']} of {_days(length)}" if sums["net"]["days"] else
                    "No base burn on the counted days" if sums["counted"] else "\u2014" if empty else "No finished day yet"},
            **_weight_of_range(document, days, sums),
            "calories": _calories_card(days, sums) if eaten or any(one["exercise"] for one in days) else None,
            "trackers": [_tracker(name, sums["items"][name], days) for name in _TRACKERS] if eaten else [],
            "food_types": {"kcal": sums["food_kcal"], "rows": [
                {"type": row["type"], **_title_and_icon("food", row["type"]), **{key: row[key] for key in ("count", "kcal", "pct")}}
                for row in sums["food"]]},
            "exercise": {"count": len(exercises), "kcal": sums["exercise_kcal"], "rows": [
                {"type": row["type"], **_title_and_icon("exercise", row["type"]), "count": row["count"], "kcal": row["kcal"],
                 "detail": _stated(row)} for row in sums["exercise"]]}}


def _day_in_range(document: dict, date_: str, today: str) -> dict:
    """A day of a range: its records and figures. A day after ``today`` has its targets only."""
    future = date_ > today
    food, exercise = ([], []) if future else (_on(document, kind, date_) for kind in ("food", "exercise"))
    weight = None if future else _shown_weight(document, date_)
    totals = calc.totals(food, exercise)
    energy, targets = _energy(document, date_, food, totals), {name: _target_on(document, name, date_) for name in schema.TARGETS}
    return {"date": date_, "state": "future" if future else "today" if date_ == today else "counted" if food else "empty",
            "eaten": totals["kcal_eaten"] if food else None, "food": food, "exercise": exercise, "weight": weight and {"date": date_, "value": weight["value"]},
            "amounts": {name: totals[name] if food else None for name in _TRACKERS},
            "targets": targets, "goals": {name: target["value"] for name, target in targets.items()},
            "resting": energy["resting"], "burned": None if future else energy["burned"], "net": energy["net"]}


def _last_target(name: str, days: list[dict]) -> dict:
    """The target that held last up to today, or else the first one to come; of a None ``value`` when there is none."""
    past, later = ([target for one in days if (one["state"] == "future") is future and (target := one["targets"][name])["value"] is not None]
                   for future in (False, True))
    return [*past[-1:], *later, {"value": None, "rule": None}][0]


def _days(number: int) -> str:
    return "1 day" if number == 1 else f"{number} days"


def _partial(counted: int, states: list[str]) -> str | None:
    """Which days of a range are not counted; None when all are."""
    if counted == len(states):
        return None
    left_out = [f"{states.count('empty')} without a food record"] if "empty" in states else []
    left_out += ["today is still open"] if "today" in states else []
    left_out += [f"{states.count('future')} to come"] if "future" in states else []
    return f"{f'{counted} of {len(states)} days counted' if counted else 'No day counted yet'}: {', '.join(left_out)}."


def _weight_of_range(document: dict, days: list[dict], sums: dict) -> dict:
    """A range's ``weight``, from the last weigh-in before it, or else its first, to its last, and the ``weight_line`` of its days."""
    weight, scale, unit = sums["weight"], sums["scale"], weight_unit(document)
    first, last, change = weight["from"], weight["to"], weight["change"]
    if last is None:
        detail = "No weigh-in"
    elif first is None:
        detail = f"{_short(last['date'], last['date'])}, first weigh-in"
    else:
        detail = f"{_short(first['date'], last['date'])} to {_short(last['date'], last['date'])}"
    return {"weight": {"unit": unit, **weight, "way": None if change is None else "up" if change > 0 else "down" if change < 0 else "level",
                       "detail": detail},
            "weight_line": last and {
                "unit": unit, "low": scale["low"], "high": scale["high"],
                "ticks": [{"value": tick, "label": f"{tick:.1f}"} for tick in scale["ticks"]],
                "points": [one["weight"] and {"value": one["weight"]["value"], "label": f"{one['weight']['value']} {unit}"} for one in days]}}


def _signed(kcal: int) -> str:
    return f"{kcal:+}".replace("-", "\u2212") if kcal else "0"


def _calories_card(days: list[dict], sums: dict) -> dict:
    """What was burned and eaten on each day of a range, in parts, and its net against its goal."""
    def part(kind: str, type_: str, kcal: int) -> dict:
        words = _title_and_icon(kind, type_)
        return {"type": type_, **words, "kcal": kcal, "detail": f"{words['title']}, {kcal} kcal"}

    def parts(kind: str, records: list[dict]) -> list[dict]:
        return [part(kind, name, calc.summed(kind, some)["kcal"]) for name, some in _by_type(kind, records).items()]

    def line(one: dict) -> str | None:
        """What was eaten and burned, and the net."""
        if one["state"] == "future":
            return None
        so_far, eaten, burned = _so_far(one), one["eaten"], one["burned"]
        if eaten is None:
            return _no_food(one).capitalize() + ("" if burned is None else f" · Burned {burned} kcal")
        if burned is None:
            return f"Eaten {eaten} kcal{so_far}"
        return f"Eaten {eaten} · Burned {burned} · Net {_signed(one['net'])} kcal{so_far}"

    return {**sums["calories"], "net": _net_chart(days), "days": [
        {"date": one["date"], "state": one["state"], "net": one["net"], "note": "no record" if one["state"] == "empty" else None,
         "burned": None if one["burned"] is None else {
             "kcal": one["burned"], "parts": [part("steps", "base", one["resting"]), *parts("exercise", one["exercise"])]},
         "eaten": None if one["eaten"] is None else {"kcal": one["eaten"], "parts": parts("food", one["food"])},
         "line": line(one)} for one in days]}


def _net_chart(days: list[dict]) -> dict:
    """Each day's net against the goal it had. Only finished days are compared and in the scale. The sign of the goal
    that held last is drawn upward."""
    if all(one["resting"] is None for one in days if one["state"] != "future"):
        return {"up": None, "low": None, "high": None, "ticks": [], "headline": None,
                "notice": "No base burn set. You can set it in chat.", "days": None}

    def detail(one: dict) -> str | None:
        if one["state"] == "future":
            return None
        if one["eaten"] is None:
            return _no_food(one)
        if one["net"] is None:
            return "no base burn, so no net"
        goal = one["goals"]["net_kcal"]
        aim = "" if goal is None or one["state"] == "today" else f" · goal {_signed(goal)}"
        return f"Net {_signed(one['net'])} kcal{_so_far(one)}{aim}"

    scale = calc.net_scale([one["net"] for one in days if one["state"] == "counted" and one["net"] is not None],
                           [goal for one in days if (goal := one["goals"]["net_kcal"]) is not None])

    def shown(one: dict) -> dict:
        net, target = one["net"] if one["state"] == "counted" else None, one["targets"]["net_kcal"]
        against = _against(net, target)
        return {"value": one["net"], "goal": target["value"], "rule": target["rule"], "met": against["met"], "level": against["level"],
                "cut": net is not None and not scale["low"] <= net <= scale["high"], "detail": detail(one)}

    shown_days, last = [shown(one) for one in days], _last_target("net_kcal", days)
    met, goal = [day["met"] for day in shown_days if day["met"] is not None], last["value"]
    ticks = [{"value": 0, "label": "0"}] + ([] if goal is None else [{"value": goal, "label": _signed(goal), "goal": True}])
    return {"up": "negative" if goal is not None and (goal < 0 or goal == 0 and last["rule"] == "le") else "positive", **scale,
            "ticks": ticks[-1:] if goal == 0 else ticks,
            "headline": {"met": sum(met), "days": len(met), "note": f"{sum(met)} of {_days(len(met))} met"} if met else None,
            "notice": "No net target set. You can set one in chat." if goal is None else None, "days": shown_days}


def _tracker(name: str, sums: dict, days: list[dict]) -> dict:
    """One nutrient of a range: its figures, and each day's against the goal it had. Only finished days are ``met``."""
    def shown(one: dict) -> dict:
        amount, target = one["amounts"][name], one["targets"][name]
        against = _against(amount, target)
        detail = None if one["state"] == "future" else _no_food(one) if amount is None else f"{amount} g{_so_far(one)}"
        if against["pct"] is not None:
            detail += f" · {against['pct']}% of {target['value']} g"
        return {"amount": amount, "goal": target["value"], "rule": target["rule"], **against, **({"met": None} if one["state"] == "today" else {}),
                "cut": amount is not None and amount > sums["high"], "detail": detail}

    last = _last_target(name, days)
    return {"name": name, "title": _TRACKERS[name], "unit": "g", "average": sums["average"],
            "target": None if last["value"] is None else {"value": last["value"], "rule": last["rule"], "label": f"{_SIGNS[last['rule']]} {last['value']} g"},
            "high": sums["high"], "days": [shown(one) for one in days]}


def _so_far(one: dict) -> str:
    return " so far" if one["state"] == "today" else ""


def _no_food(one: dict) -> str:
    """What a day of a range says in the place of what was eaten: a day with exercise does have a record."""
    return f"no{' food' if one['exercise'] else ''} record{_so_far(one)}"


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
    return {**_profile(document), "unit": weight_unit(document) if any_mass else None, "scans": rows, "change": change}
