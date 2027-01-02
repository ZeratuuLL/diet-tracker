"""What the dashboards and the reading tools show, built from the records document.

``calc`` does the arithmetic. Every number here is final: nothing that receives a view
adds, rounds or converts. ``README.md`` describes the shapes.
"""
from datetime import date, timedelta

from . import calc, dates, schema
from .schema import BODY_MASSES, MASSES, MEASURES, Invalid, valid_date
from .store import eaten_known, in_force, on_day

MOST_DAYS = 30
MOST_RECORD_DAYS, MOST_RECORDS = 366, 100   # of ``records``
_TRACKERS = {"protein_g": "Protein", "fat_g": "Fat", "carbs_g": "Carbs", "fiber_g": "Fiber"}
_RANGE_TITLES = {"week": {"current": "This week", "last": "Last week"}, "last7": {"current": "Past 7 days"},
                 "month": {"current": "This month", "last": "Last month"}, "past-month": {"current": "Past month"}}
_SIGNS = {"le": "\u2264", "ge": "\u2265", "eq": "="}
_IN_WORDS = {"le": "at most ", "ge": "at least ", "eq": "exactly "}
_ONLY_DRAWN = ("level", "cut", "up", "low", "high", "ticks", "sides", "goals")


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


def _targets(document: dict, day: str, known: bool, totals: dict, energy: dict) -> list[dict]:
    """The day against what it may eat and its targets. The calories it may eat are the base burn, the net target and
    exercise together, and there are none to show without the first two or when they come to 0 or less. Whether they
    are ``met`` and their ``level`` are those of the day's net against its target. Without ``known`` eating nothing is met."""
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
            rows.append(row(name, "g", target, calc.against(target["value"], totals[name]), _against(totals[name] if known else None, target),
                            totals["estimated"]["eaten"]))
    return rows


def eaten_as_net(document: dict, day: str) -> dict:
    """The calories to eat that were just set for ``day``, and the net target they were saved as, in words too."""
    resting, net = in_force(document["profile"]["resting"], day)["kcal"], _target_on(document, "net_kcal", day)["value"]
    return {"eat_kcal": resting + net, "resting": resting, "net_kcal": net,
            "text": f"{resting + net} kcal to eat a day is a net target of {_net(net)} with the base burn of {resting} kcal. "
                    "Exercise adds to what can be eaten."}


def targets_in_words(document: dict, names: list[str], day: str) -> list[str]:
    """What holds from ``day`` on for the targets that were just set for it, each in a sentence."""
    said = []
    for name in names:
        title, unit = ("Net", "kcal") if name == "net_kcal" else (_TRACKERS[name], "g")
        value, rule = (_target_on(document, name, day)[key] for key in ("value", "rule"))
        margin = f", met within {calc.number(calc.margin(value))} {unit}" if rule == "eq" else ""
        if value is None:
            words = "no target"
        elif name != "net_kcal":
            words = f"{_IN_WORDS[rule]}{value} {unit} a day{margin}"
        else:
            words = f"{_ruled_net(value, rule, "kcal ")} a day{margin}" if value else _net_goal(value, rule)
        said.append(f"{title}: {words}.")
    return said


def target_starts(document: dict, day: str) -> dict[str, str | None]:
    """Since when each target, or none, holds on ``day``; None where no entry does."""
    return {name: (in_force(entries, day) or {"date": None})["date"] for name, entries in document["profile"]["targets"].items()}


def _energy(document: dict, day: str, known: bool, totals: dict) -> dict:
    """The day's base burn and since when it, or none, holds, exercise, both together, and net."""
    entry = in_force(document["profile"]["resting"], day) or {"kcal": None, "date": None}
    return {"resting": entry["kcal"], "resting_since": entry["date"],
            **calc.energy(totals, entry["kcal"], known)}


def _eating(document: dict, day: str) -> dict:
    """Whether the day is marked as one on which nothing was eaten, and whether what was eaten is known, from that or from
    its food."""
    return {"nothing_eaten": day in document["nothing_eaten"], "eaten_known": eaten_known(document, day)}


def day(document: dict, date_: str) -> dict:
    """The day's records and its figures."""
    shown = date.fromisoformat(valid_date(date_))
    food, exercise = _on(document, "food", date_), _on(document, "exercise", date_)
    totals, known = calc.totals(food, exercise), eaten_known(document, date_)
    energy, net = _energy(document, date_, known, totals), _target_on(document, "net_kcal", date_)
    against = _targets(document, date_, known, totals, energy)
    budget = next((row["budget"] for row in against if row["name"] == "kcal"), None)
    summary = next((s for s in document["day_summary"] if s["date"] == date_), None)
    return {"date": date_, **_profile(document), "weekday": _weekday(shown), "has_records": bool(known or exercise),
            **_eating(document, date_), "totals": totals,
            "energy": {**energy, "net_target": net["value"], "net_rule": net["rule"], "net_met": _against(energy["net"], net)["met"]},
            "calories": calc.calories(totals, budget, [record for record in food if record["type"] == "alcohol"]), "split": calc.split(totals), "targets": against,
            "food": food, "exercise": exercise,
            "weight": _shown_weight(document, date_),
            "weights": [in_shown_unit(document, record) for record in _on(document, "weight", date_)],
            "summary": summary and {key: summary[key] for key in ("text", "totals", "confirmed_at")}}


def _length(km: int | float) -> str:
    return f"{calc.rounded(calc.converted(km, 'km', 'm'), calc.WHOLE)} m" if km < 1 else f"{calc.rounded(km, calc.HUNDREDTH)} km"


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
    order, and the net. A day on which nothing was eaten says so after the base burn. Empty without any of them."""
    resting, net = shown["energy"]["resting"], shown["energy"]["net"]
    # The sort keeps equals in place: food before exercise, and each as in its list.
    items = sorted([*shown["food"], *shown["exercise"]], key=lambda record: (*_clock(record), record["created_at"]))
    if not items and not shown["nothing_eaten"]:
        return {"low": 0, "high": 0, "steps": []}
    # ``name`` and ``type`` are for iPhone builds from before ``title``.
    steps = [{**{key: record[key] for key in ("kind", "id", "title", "icon", "detail", "name")},
              "type": record["type"] if record["kind"] == "exercise" else None, "figure": None,
              "kcal": record["kcal"] if record["kind"] == "food" else -record["kcal"]} for record in items]
    if shown["nothing_eaten"]:
        steps.insert(0, _bare_step("nothing", 0, ""))
    if resting is not None:
        since = dates.short(shown["energy"]["resting_since"], shown["date"])
        steps.insert(0, _bare_step("base", -resting, f"{resting} a day since {since}"))
    spans = calc.levels([step["kcal"] for step in steps])
    if net is not None:
        steps.append({**_bare_step("net", net, ""), "figure": _net(net)})
        spans.append((0, net))
    reached = [0, *(level for span in spans for level in span)]
    return {"low": min(reached), "high": max(reached),
            "steps": [{**step, "from": start, "to": end} for step, (start, end) in zip(steps, spans)]}


def _bare_step(kind: str, kcal: int, detail: str) -> dict:
    """A step that is no record."""
    words = schema.type_of("steps", kind)
    return {"kind": kind, "id": None, "title": words["name"], "icon": words["icon"], "detail": detail,
            "name": None, "type": None, "figure": None, "kcal": kcal}


def without_app_fields(value):
    """``value`` without what only the apps read: the profile's name, what is for drawing, and calories eaten minus
    exercise, which is for older ones: net is in ``energy``. Of a month's calories it has no ``rows`` either, nor the types
    of each day, which would make it very long: a day's ``line`` has its amounts."""
    if isinstance(value, list):
        return [without_app_fields(inner) for inner in value]
    if not isinstance(value, dict):
        return value
    kept = {key: without_app_fields(inner) for key, inner in value.items() if key not in ("profile_name", "kcal_net", *_ONLY_DRAWN)}
    if isinstance(kept.get("estimated"), dict):
        kept["estimated"].pop("net", None)
    calories = kept.get("calories")
    if isinstance(calories, dict) and calories.pop("rows", None):
        for one in calories["days"]:
            del one["burned"], one["eaten"]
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
        totals, known = calc.totals(food, exercise), eaten_known(document, date_)
        per_day.append({"date": date_, "weekday": _weekday(shown), "has_records": bool(known or exercise), **_eating(document, date_), **totals,
                        "energy": _energy(document, date_, known, totals)})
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
    monthly = kind in ("month", "past-month")
    eaten, empty = any(one["known"] for one in days), not any(one["known"] or one["exercise"] or one["weight"] for one in days)
    return {**_profile(document), "kind": kind, "start": start.isoformat(), "end": end.isoformat(), "length": length, "today": today,
            "title": _RANGE_TITLES[kind].get("current" if start == current else
                                             "last" if end + timedelta(days=1) == current else None),
            "previous": (start - timedelta(days=1)).isoformat(),
            "next": (end + timedelta(days=1)).isoformat() if end.isoformat() < today else None,
            "empty": empty,
            "counted": sums["counted"], "partial": _partial(sums["counted"], [one["state"] for one in days]),
            "days": [{"date": one["date"], "state": one["state"], "nothing_eaten": one["nothing_eaten"], "label": label}
                     for one, label in zip(days, _labels(kind, start, length))],
            "net": {"value": sums["net"]["value"], "unit": "kcal", "figure": _net(sums["net"]["value"]), "days": sums["net"]["days"],
                    "detail": f"{sums['net']['days']} of {_days(length)}" if sums["net"]["days"] else
                    "No base burn on the counted days" if sums["counted"] else "\u2014" if empty else "No finished day yet"},
            **_weight_of_range(document, days, sums),
            "calories": _calories_card(days, sums, monthly) if eaten or any(one["exercise"] for one in days) else None,
            "trackers": [_tracker(name, sums["items"][name], days) for name in _TRACKERS] if eaten else [],
            "food_types": {"kcal": sums["food_kcal"], "rows": [
                {"type": row["type"], **_title_and_icon("food", row["type"]), **{key: row[key] for key in ("count", "kcal", "pct")}}
                for row in sums["food"]]},
            "exercise": {"count": len(exercises), "kcal": sums["exercise_kcal"], "rows": [
                {"type": row["type"], **_title_and_icon("exercise", row["type"]), "count": row["count"], "kcal": row["kcal"],
                 "detail": _stated(row)} for row in sums["exercise"]]}}


def _labels(kind: str, start: date, length: int) -> list[str | None]:
    """What stands under each day's column: in a month every seventh day's number, in a past month with the name of
    the month where a new one begins. Under the days of a week the apps write the weekdays."""
    labels, named = [None] * length, None
    for column in range(0, length, 7) if kind in ("month", "past-month") else ():
        day = start + timedelta(days=column)
        labels[column] = str(day.day) if kind == "month" or day.month == named else f"{day:%b} {day.day}"
        named = day.month
    return labels


def _day_in_range(document: dict, date_: str, today: str) -> dict:
    """A day of a range: its records and figures. A day after ``today`` has the targets
    of ``today`` only: one that starts later is not used before its day."""
    future = date_ > today
    food, exercise = ([], []) if future else (_on(document, kind, date_) for kind in ("food", "exercise"))
    weight = None if future else _shown_weight(document, date_)
    totals, known = calc.totals(food, exercise), not future and eaten_known(document, date_)
    energy, targets = _energy(document, date_, known, totals), {name: _target_on(document, name, min(date_, today)) for name in schema.TARGETS}
    return {"date": date_, "state": "future" if future else "today" if date_ == today else "counted" if known else "empty",
            "known": known, "nothing_eaten": not future and date_ in document["nothing_eaten"],
            "eaten": totals["kcal_eaten"] if known else None, "food": food, "exercise": exercise, "weight": weight and {"date": date_, "value": weight["value"]},
            "amounts": {name: totals[name] if known else None for name in _TRACKERS},
            "targets": targets, "goals": {name: target["value"] for name, target in targets.items()},
            "resting": energy["resting"], "exercised": totals["kcal_burned"] if exercise else None,
            "burned": None if future else energy["burned"], "net": energy["net"]}


def _last_target(name: str, days: list[dict]) -> dict:
    """The target that held last; of a None ``value`` when there is none."""
    return next((one["targets"][name] for one in reversed(days) if one["targets"][name]["value"] is not None), {"value": None, "rule": None})


def _grams(target: dict) -> str:
    return f"{_SIGNS[target['rule']]} {target['value']} g"


def _goals(name: str, days: list[dict]) -> dict | None:
    """The goals of ``name`` in words and the places of the days on which another one starts; None when the same holds on all."""
    held = [one["targets"][name] for one in days]
    firsts = [at for at, target in enumerate(held) if at == 0 or any(target[key] != held[at - 1][key] for key in ("value", "rule"))]
    if len(firsts) == 1:
        return None

    def goal(target: dict) -> str:
        if target["value"] is None:
            return "none"
        if name != "net_kcal":
            return _grams(target)
        named = target["rule"] != schema.usual_rule(name, target["value"]) or any(
            other["value"] == target["value"] and other["rule"] != target["rule"] for other in held)
        return (_ruled_net if named and target["value"] else _net_goal)(target["value"], target["rule"])

    said = []
    for first, after in zip(firsts, [*firsts[1:], len(days)]):
        words, start, end = goal(held[first]), *(dates.short(days[at]["date"], days[at]["date"]) for at in (first, after - 1))
        if len(firsts) > 3:
            said.append(f"{start} {words}")
        elif first == 0:
            said.append(f"{words} to {end}")
        elif after == len(days):
            said.append(f"{words} from {start}")
        else:
            said.append(f"{words} on {start}" if start == end else f"{words} {start} to {end}")
    return {"caption": "Goal: " + " \u00b7 ".join(said), "starts": firsts[1:]}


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
        detail = f"{dates.short(last['date'], last['date'])}, first weigh-in"
    else:
        detail = f"{dates.short(first['date'], last['date'])} to {dates.short(last['date'], last['date'])}"
    return {"weight": {"unit": unit, **weight, "way": None if change is None else "up" if change > 0 else "down" if change < 0 else "level",
                       "detail": detail},
            "weight_line": last and {
                "unit": unit, "low": scale["low"], "high": scale["high"],
                "ticks": [{"value": tick, "label": f"{tick:.1f}"} for tick in scale["ticks"]],
                "points": [one["weight"] and {"value": one["weight"]["value"], "label": f"{one['weight']['value']} {unit}"} for one in days]}}


def _side(kcal: int) -> str:
    """The name of the side of 0 on which a net or its goal lies."""
    return "deficit" if kcal < 0 else "surplus"


def _net(kcal: int | None) -> str | None:
    """A net in words; None without one."""
    return None if kcal is None else f"{abs(kcal)} kcal {_side(kcal)}" if kcal else "0 kcal"


def _net_goal(kcal: int, rule: str) -> str:
    """A net goal in words. One of 0 has no size, so its ``rule`` says which side it rules out."""
    return f"{abs(kcal)} {_side(kcal)}" if kcal else "no surplus" if rule == "le" else "no deficit"


def _ruled_net(kcal: int, rule: str, unit: str = "") -> str:
    """A net goal other than 0 with its ``rule``, which goes with the size of the side: at most -400 is a deficit of at least 400."""
    turned = {"le": "ge", "ge": "le"}.get(rule, rule) if kcal < 0 else rule
    return f"{_IN_WORDS[turned]}{abs(kcal)} {unit}{_side(kcal)}"


def _net_tick(kcal: int) -> dict:
    return {"value": kcal, "label": str(abs(kcal)), **({"side": _side(kcal)} if kcal else {})}


def _amount_tick(amount: int) -> dict:
    return {"value": amount, "label": str(amount)}


def _rows(days: list[dict], sums: dict, net: dict) -> list[dict]:
    """What was eaten, exercised and left as net on each day of a month, as three rows of bars with their scales. The row of
    the net has the direction and the scale of its chart, ``net``, which an open today does not count in."""
    def row(name: str, title: str, figure: str | None, values: list[int | None], scale: dict, tick=_amount_tick, up: str = "positive") -> dict:
        return {"name": name, "title": title, "figure": figure, "up": up, "low": scale["low"], "high": scale["high"],
                "ticks": [tick(value) for value in scale["ticks"]], "values": values}
    eaten, exercised, nets = ([one[key] for one in days] for key in ("eaten", "exercised", "net"))
    average, total = sums["calories"]["average"], sums["net"]["value"]
    ends = {key: net[key] for key in ("low", "high")} if net["days"] else calc.net_scale([], [])
    ends["ticks"] = [0, max(ends["low"], ends["high"], key=abs)] if any(value is not None for value in nets) else []
    return [row("eaten", "Eaten", None if average is None else f"{average} kcal a day", eaten, calc.amount_scale(eaten, 500)),
            row("exercise", "Exercise", f"{sums['exercise_kcal']} kcal" if sums["exercise"] else
                "No exercise" if all(value is None for value in exercised) else None,
                exercised, calc.amount_scale(exercised, 100)),
            row("net", "Net", _net(total), nets, ends, _net_tick, net["up"] or "positive")]


def _calories_card(days: list[dict], sums: dict, monthly: bool) -> dict:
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
        return f"Eaten {eaten} · Burned {burned} · {_named_net(one)}"

    def monthly_line(one: dict) -> str | None:
        """The same in the words of the rows, which a month draws instead of the parts."""
        if one["state"] == "future":
            return None
        exercised = [] if one["exercised"] is None else [f"Exercise {one['exercised']}"]
        if one["eaten"] is None:
            return " · ".join([_no_food(one).capitalize(), *(f"{words} kcal" for words in exercised)])
        if one["resting"] is None:
            return " · ".join([f"Eaten {one['eaten']}", *exercised]) + f" kcal{_so_far(one)}"
        return " · ".join([f"Eaten {one['eaten']}", *exercised, f"Base burn {one['resting']}", _named_net(one)])

    net = _net_chart(days)
    return {**sums["calories"], "net": net, "rows": _rows(days, sums, net) if monthly else None, "days": [
        {"date": one["date"], "state": one["state"], "net": one["net"], "note": "no record" if one["state"] == "empty" else "0 kcal" if one["nothing_eaten"] else None,
         "burned": None if one["burned"] is None else {
             "kcal": one["burned"], "parts": [part("steps", "base", one["resting"]), *parts("exercise", one["exercise"])]},
         "eaten": None if one["eaten"] is None else {"kcal": one["eaten"], "parts": parts("food", one["food"])},
         "line": monthly_line(one) if monthly else line(one)} for one in days]}


def _named_net(one: dict) -> str:
    """The net of a day among its other figures: an exact 0, which has no side, with its name."""
    return ("" if one["net"] else "Net ") + _net(one["net"]) + _so_far(one)


def _net_chart(days: list[dict]) -> dict:
    """Each day's net against the goal it had. Only finished days are compared and in the scale. The sign of the goal
    that held last is drawn upward."""
    if all(one["resting"] is None for one in days if one["state"] != "future"):
        return {"up": None, "low": None, "high": None, "ticks": [], "sides": None, "headline": None,
                "notice": "No base burn set. You can set it in chat.", "goals": None, "days": None}

    def detail(one: dict) -> str | None:
        if one["state"] == "future":
            return None
        if one["eaten"] is None:
            return _no_food(one)
        if one["net"] is None:
            return "no base burn, so no net"
        goal = one["targets"]["net_kcal"]
        aim = "" if goal["value"] is None or one["state"] == "today" else f" · goal {_net_goal(goal['value'], goal['rule'])}"
        return _net(one["net"]) + _so_far(one) + aim

    scale = calc.net_scale([one["net"] for one in days if one["state"] == "counted" and one["net"] is not None],
                           [goal for one in days if (goal := one["goals"]["net_kcal"]) is not None])

    def shown(one: dict) -> dict:
        net, target = one["net"] if one["state"] == "counted" else None, one["targets"]["net_kcal"]
        against = _against(net, target)
        return {"value": one["net"], "figure": None if one["net"] is None else _net(one["net"]) + _so_far(one), "goal": target["value"], "rule": target["rule"], "met": against["met"], "level": against["level"],
                "cut": net is not None and not scale["low"] <= net <= scale["high"], "detail": detail(one)}

    shown_days, last = [shown(one) for one in days], _last_target("net_kcal", days)
    met, goal = [day["met"] for day in shown_days if day["met"] is not None], last["value"]
    ticks = [_net_tick(0)] + ([] if goal is None else [{**_net_tick(goal), "goal": True}])
    down = goal is not None and (goal < 0 or goal == 0 and last["rule"] == "le")
    upper, lower = ("deficit", "surplus") if down else ("surplus", "deficit")
    reached = {"deficit": scale["low"], "surplus": scale["high"]}
    return {"up": "negative" if down else "positive", **scale,
            "ticks": ticks[-1:] if goal == 0 else ticks,
            # The words that stand alone: the label of a goal other than 0 already names the upper side.
            "sides": {"up": upper if not goal and reached[upper] else None, "down": lower if reached[lower] else None},
            "headline": {"met": sum(met), "days": len(met), "note": f"{sum(met)} of {_days(len(met))} met"} if met else None,
            "notice": "No net target set. You can set one in chat." if goal is None else None, "goals": _goals("net_kcal", days), "days": shown_days}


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
            "target": None if last["value"] is None else {"value": last["value"], "rule": last["rule"], "label": _grams(last)},
            "goals": _goals(name, days), "high": sums["high"], "days": [shown(one) for one in days]}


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
    or of all with the same sums for each type. With foods come the days on which nothing was eaten."""
    first, last = valid_date(from_date, "from_date"), valid_date(to_date, "to_date")
    if not 0 <= (date.fromisoformat(last) - date.fromisoformat(first)).days < MOST_RECORD_DAYS:
        raise Invalid("from_date", f"from_date must be on or before {last}, and the days from it to that one at most "
                                   f"{MOST_RECORD_DAYS}.")
    types = schema.RECORDS[kind]["type"]
    wanted = types.values if type_ is None else [types.given("type", type_)]
    found = sorted((record for record in document[kind] if first <= record["date"] <= last and record["type"] in wanted),
                   key=_clock)
    answer = {"kind": kind, "type": type_, "from_date": first, "to_date": last, **calc.summed(kind, found)}
    if kind == "food":
        answer["nothing_eaten"] = [day for day in document["nothing_eaten"] if first <= day <= last]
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
