"""Every figure this app computes from the records.

The arithmetic is decimal and rounds halves up, so 68.9 / 2 is 34.5 and not the 34.4 of
binary floats. Results are plain JSON numbers; a whole one has no decimal point.
"""
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from itertools import count

WHOLE, TENTH, HUNDREDTH, THOUSANDTH = Decimal("1"), Decimal("0.1"), Decimal("0.01"), Decimal("0.001")
TEN_THOUSANDTH = Decimal("0.0001")
NUTRIENTS = ("protein_g", "fat_g", "carbs_g", "fiber_g")
AMOUNTS = ("minutes", "distance_km", "steps", "elevation_gain_m")   # of an exercise, that can be added up
# Each unit of length in metres and of mass in kilograms.
_UNITS = {"m": Decimal(1), "km": Decimal(1000), "mi": Decimal("1609.344"), "yd": Decimal("0.9144"), "ft": Decimal("0.3048"),
          "kg": Decimal(1), "lb": Decimal("0.45359237")}
# Calories per gram. Fiber is reported in grams only.
_KCAL_PER_GRAM = {"protein": 4, "fat": 9, "carbs": 4}
_EXPLAINED = Decimal("0.95")   # of the calories eaten; what is missing above it is rounding on labels


def number(value: Decimal) -> int | float:
    """``value`` as it is written in JSON: a whole number without a decimal point."""
    return int(value) if value == value.to_integral_value() else float(value)


def rounded(value: int | float | Decimal, step: Decimal) -> int | float:
    return number(_exact(value).quantize(step, ROUND_HALF_UP))


def _exact(value: int | float | Decimal) -> Decimal:
    return Decimal(str(value))


def _sum(records: list[dict], field: str) -> Decimal:
    return sum((_exact(record[field]) for record in records), Decimal(0))


def totals(food: list[dict], exercise: list[dict]) -> dict:
    """The sums over these records, and which of them include an estimate."""
    eaten, burned = _sum(food, "kcal"), _sum(exercise, "kcal")
    estimated = {"eaten": any(r["estimated"] for r in food), "burned": any(r["estimated"] for r in exercise)}
    return {"kcal_eaten": number(eaten), "kcal_burned": number(burned), "kcal_net": number(eaten - burned),
            **{field: number(_sum(food, field)) for field in NUTRIENTS},
            "estimated": {**estimated, "net": any(estimated.values())}}


def summed(kind: str, records: list[dict]) -> dict:
    """How many foods or exercises these are and their sums. An exercise's amounts are optional, so each
    sum comes with how many ``records`` state it, and is None when none does."""
    if kind == "food":
        amounts = {field: number(_sum(records, field)) for field in NUTRIENTS}
    else:
        stated = {field: [record for record in records if record[field] is not None] for field in AMOUNTS}
        amounts = {field: {"sum": number(_sum(some, field)) if some else None, "records": len(some)}
                   for field, some in stated.items()}
    return {"count": len(records), "kcal": number(_sum(records, "kcal")), **amounts,
            "estimated": any(record["estimated"] for record in records)}


def energy(sums: dict, resting: int | None, ate: bool) -> dict:
    """What the day burned in all and, when food was logged, its net: calories eaten minus all of
    that. Without a ``resting`` burn there is neither."""
    burned = None if resting is None else resting + sums["kcal_burned"]
    return {"exercise": sums["kcal_burned"], "burned": burned,
            "net": sums["kcal_eaten"] - burned if ate and burned is not None else None}


def margin(target: int | float) -> Decimal:
    """How far a value may be from a target to hit, a tenth of it."""
    return abs(_exact(target)) / 10


def compare(value: int | float, target: int | float, rule: str) -> dict:
    """A value against its target, which it must be at most (``le``), at least (``ge``) or exactly (``eq``). Nothing else
    knows good from bad.

    ``pct`` is its whole percent, None of a target of 0, ``met`` whether it keeps the rule, and ``level`` from 0, bad, to
    1, good, makes its color. A target that lies from 0 in the direction of its rule is reached step by step, and one in
    the other direction is used up. One to hit is met within its ``margin``, and is as bad at twice itself as at 0."""
    value, target = _exact(value), _exact(target)
    if not target:
        met = value <= 0 if rule == "le" else value >= 0
        return {"pct": None, "met": met, "level": int(met)}
    share = value / target
    if rule == "eq":
        met, good = abs(value - target) <= margin(target), 1 - abs(share - 1)
    elif (rule == "ge") == (target > 0):
        met, good = share >= 1, share
    else:
        met, good = share <= 1, 1 - share
    return {"pct": rounded(100 * share, WHOLE), "met": met, "level": rounded(min(max(good, Decimal(0)), Decimal(1)), TEN_THOUSANDTH)}


def levels(amounts: list[int | float]) -> list[tuple[int | float, int | float]]:
    """Where each of these amounts starts and ends when they are added one after another from 0."""
    spans, level = [], Decimal(0)
    for amount in amounts:
        start, level = level, level + _exact(amount)
        spans.append((number(start), number(level)))
    return spans


def net_average(nets: list[int | None]) -> dict:
    """The average over the days that have a net, and how many they are."""
    known = [net for net in nets if net is not None]
    return {"net_average": rounded(_exact(sum(known)) / len(known), WHOLE) if known else None, "net_days": len(known)}


def split(sums: dict) -> dict | None:
    """Each nutrient's whole percent of the calories in protein, fat and carbs; None without any."""
    kcal = _kcal_of_grams(sums)
    whole = sum(kcal.values())
    return {f"{name}_pct": rounded(100 * part / whole, WHOLE) for name, part in kcal.items()} if whole else None


def calories(sums: dict, budget: int | None, alcohol: list[dict]) -> dict:
    """What the ``budget``, the calories that can be eaten on the day, or the calories eaten when it is None or passed,
    is made up of.

    ``total`` is in whole ``slices`` without empty ones. What the records in ``alcohol`` have beyond
    their own protein, fat and carbs is ``other``. Of the calories left, protein, fat and carbs share
    all when their grams explain nearly all of them or more; else what is missing is ``other`` too.
    """
    eaten, kcal = sums["kcal_eaten"], _kcal_of_grams(sums)
    explained = sum(kcal.values())
    beyond = sum((max(_exact(record["kcal"]) - sum(_kcal_of_grams(record).values()), Decimal(0)) for record in alcohol), Decimal(0))
    rest = eaten - beyond
    if explained < rest * _EXPLAINED or not explained:
        kcal["other"] = eaten - explained
    else:   # the three share ``rest``; both sides times ``explained``, so that nothing is divided
        kcal = {**{name: part * rest for name, part in kcal.items()}, "other": beyond * explained}
    within = budget is not None and eaten <= budget
    total = budget if within else eaten
    parts = _shares(eaten, kcal) if eaten else {}
    parts["left"] = total - eaten
    return {"whole": "budget" if within else "eaten", "total": total,
            "slices": [{"name": name, "kcal": part, "pct": rounded(100 * _exact(part) / total, WHOLE)}
                       for name, part in parts.items() if part]}


def _kcal_of_grams(sums: dict) -> dict[str, Decimal]:
    return {name: factor * _exact(sums[f"{name}_g"]) for name, factor in _KCAL_PER_GRAM.items()}


def _shares(amount: int, weights: dict[str, Decimal]) -> dict[str, int]:
    """The whole ``amount`` in whole parts in proportion to ``weights``: each is rounded down, and
    what is missing goes one by one to those that lost most, the first of equals first."""
    whole = sum(weights.values())
    divided = {name: divmod(amount * weight, whole) for name, weight in weights.items()}
    parts = {name: int(part) for name, (part, _) in divided.items()}
    by_loss = sorted(divided, key=lambda name: divided[name][1], reverse=True)
    for name in by_loss[:amount - sum(parts.values())]:
        parts[name] += 1
    return parts


def against(target: int | float, eaten: int | float, extra: int | float = 0) -> dict:
    """What was eaten of a day's ``budget``: its ``target`` and the ``extra`` that adds to
    it. One of ``left`` and ``over`` is 0."""
    budget = _exact(target) + _exact(extra)
    left = budget - _exact(eaten)
    return {"target": target, "extra": extra, "budget": number(budget), "eaten": eaten,
            "pct": rounded(100 * _exact(eaten) / budget, WHOLE),
            "left": number(max(left, Decimal(0))), "over": number(max(-left, Decimal(0)))}


def date_range(days: list[dict], before: dict | None, food: dict[str, list[dict]], exercise: dict[str, list[dict]]) -> dict:
    """Every figure of a range of days that is not one day's own.

    Each of the ``days`` has its ``state``, ``eaten``, ``burned``, ``net``, ``weight`` (``date`` and shown ``value``)
    and, by nutrient, its ``amounts`` and its ``goals``; what it does not have is None. Only days that are
    ``counted`` are summed. A nutrient's ``high`` leaves its largest goal at least half of the height. ``before`` is the last weigh-in before the range. ``food`` and ``exercise`` are the records
    that count, by type in the order of the types.
    """
    counted = [day for day in days if day["state"] == "counted"]
    nets = [day["net"] for day in counted if day["net"] is not None]

    items = {}
    for name in NUTRIENTS:
        eaten = [day["amounts"] for day in counted]
        most, goal = (max((day[key][name] or 0 for day in days if day["state"] != "future"), default=0) for key in ("amounts", "goals"))
        items[name] = {"average": rounded(_sum(eaten, name) / len(eaten), TENTH) if eaten else None,
                       "high": max(number(min(_exact(max(most, goal)), 2 * _exact(goal))) if goal else most, 1)}

    calories = {"average": rounded(_sum(counted, "eaten") / len(counted), WHOLE) if counted else None,
                "high": max(amount or 0 for day in days for amount in (day["burned"], day["eaten"])) or 1}

    by_type = {kind: sorted(({"type": name, **summed(kind, records)} for name, records in types.items()),
                            key=lambda row: -row["kcal"]) for kind, types in (("food", food), ("exercise", exercise))}
    eaten = sum(row["kcal"] for row in by_type["food"])
    shares = _shares(100, {row["type"]: Decimal(row["kcal"]) for row in by_type["food"]}) if eaten else {}

    weights = [day["weight"] for day in days if day["weight"]]
    first = before or (weights[0] if len(weights) > 1 else None)

    return {"counted": len(counted), "net": {"value": sum(nets) if nets else None, "days": len(nets)}, "items": items,
            "calories": calories,
            "food_kcal": eaten, "food": [{**row, "pct": shares.get(row["type"])} for row in by_type["food"]],
            "exercise_kcal": sum(row["kcal"] for row in by_type["exercise"]), "exercise": by_type["exercise"],
            "scale": weight_scale([weight["value"] for weight in weights]) if weights else None,
            "weight": {"from": first if weights else None, "to": weights[-1] if weights else None,
                       "change": change(first["value"], weights[-1]["value"]) if weights and first else None}}


def amount_scale(values: list[int | None], step: int) -> dict:
    """The scale of bars that stand on 0: up to the whole ``step`` that holds the largest, which is its one tick."""
    given = [value for value in values if value is not None]
    if not given:
        return {"low": 0, "high": 100, "ticks": []}
    high = max(-(-max(given) // step) * step, step)
    return {"low": 0, "high": high, "ticks": [high]}


def net_scale(nets: list[int], goals: list[int]) -> dict:
    """The scale of bars of ``nets`` up and down from 0 that holds the ``goals`` too, between whole hundreds. So that one
    far day does not press the others flat, none counts beyond 1000, three times the typical net, which is the lower
    median of those that are not 0, and three times the largest goal."""
    sizes = sorted(abs(net) for net in nets if net)
    cap = max(1000, 3 * sizes[(len(sizes) - 1) // 2] if sizes else 0, *(3 * abs(goal) for goal in goals))
    held = [0, *goals, *(max(-cap, min(cap, net)) for net in nets)]
    low, high = min(held) // 100 * 100, -(-max(held) // 100) * 100
    return {"low": low, "high": high} if low < high else {"low": -100, "high": 100}


def weight_scale(values: list[int | float]) -> dict:
    """The scale around these weights, with at most five ticks a step apart: the smallest that does of 0.5, 1, 2, 5, 10 ..."""
    least, most = _exact(min(values)), _exact(max(values))
    for step in (Decimal(first).scaleb(power) for power in count() for first in ("0.5", "1", "2")):
        low, high = (least / step).to_integral_value(ROUND_FLOOR), (most / step).to_integral_value(ROUND_CEILING)
        if low == high:
            low, high = low - 1, high + 1
        if high - low < 5:
            ticks = [number(step * tick) for tick in range(int(low), int(high) + 1)]
            return {"low": ticks[0], "high": ticks[-1], "ticks": ticks}


def averages(sums: dict, days: int) -> dict | None:
    """``sums`` per day over ``days`` days; None over no days."""
    if not days:
        return None
    return {**{field: rounded(_exact(sums[field]) / days, WHOLE) for field in ("kcal_eaten", "kcal_burned")},
            **{field: rounded(_exact(sums[field]) / days, TENTH) for field in NUTRIENTS}}


def converted(value: int | float, unit: str, into: str) -> Decimal:
    """A length or a mass in another unit, not rounded."""
    return _exact(value) if unit == into else _exact(value) * _UNITS[unit] / _UNITS[into]


def kilograms(value: int | float, unit: str) -> int | float:
    """A body weight or a scan's mass given in ``unit``, as it is saved: to a gram, which keeps a tenth of a pound."""
    return rounded(converted(value, unit, "kg"), THOUSANDTH)


def mass(kg: int | float, unit: str) -> int | float:
    """A saved body weight or mass as it is shown in ``unit``, to one decimal."""
    return rounded(converted(kg, "kg", unit), TENTH)


def change(first: int | float | None, last: int | float | None) -> int | float | None:
    """From ``first`` to ``last``, two shown values; None when either is missing."""
    return None if first is None or last is None else rounded(_exact(last) - _exact(first), TENTH)
