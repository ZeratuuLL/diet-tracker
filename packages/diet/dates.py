"""Which calendar day or range of days a request means. "Today" is the day on the person's device."""
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .schema import Invalid, valid_date

RANGES = ("week", "last7", "month", "past-month")   # the kinds of ranges the dashboards show


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def now(zone: str | None) -> datetime:
    """The clock in ``zone``, an IANA name, or without one in this desktop's zone."""
    return _utc_now().astimezone(ZoneInfo(zone) if zone else None)


def today(zone: str | None) -> date:
    return now(zone).date()


def resolve(day: str | None, days_ago: int | None, zone: str | None) -> str:
    """The day given as a calendar date or as days before today; with neither, today."""
    if day is not None:
        if days_ago is not None:
            raise Invalid("days_ago", "Give date or days_ago, not both.")
        return valid_date(day)
    current = today(zone)
    back = 0 if days_ago is None else days_ago
    if type(back) is not int or not 0 <= back < current.toordinal():
        raise Invalid("days_ago", "days_ago must be a whole number that is 0 or more.")
    return (current - timedelta(days=back)).isoformat()


def short(day: str, year_of: str) -> str:
    """"Dec 28", with the year when ``year_of`` is a date of another."""
    shown = date.fromisoformat(day)
    return f"{shown:%b} {shown.day}{'' if day[:4] == year_of[:4] else f', {shown.year}'}"


def date_range(kind: str, day: str, today: str) -> tuple[date, int]:
    """The first day and the length of the range of ``kind`` that holds ``day``, seen on ``today``.

    A ``week`` runs from Monday to Sunday and a ``month`` from its 1st to its last day. ``last7`` are the 7 days that end
    today, or the 7 before them, and so on. A ``past-month`` ends on today's day number, or on the last day of a shorter
    month, and starts the day after the one before it ends; today's number holds for the earlier ones too.
    """
    if kind not in RANGES:
        raise Invalid("kind", f"kind must be one of {', '.join(RANGES)}.")
    shown, now = date.fromisoformat(valid_date(day, "day")), date.fromisoformat(valid_date(today, "today"))
    if kind == "week":
        return shown - timedelta(days=shown.weekday()), 7
    if kind == "month":
        return shown.replace(day=1), monthrange(shown.year, shown.month)[1]
    if shown > now:
        raise Invalid("day", f"day must be {today} or earlier: no range of {kind} ends after today.")
    if kind == "last7":
        return shown - timedelta(days=6 - (now - shown).days % 7), 7

    def end(month: date) -> date:
        return month.replace(day=min(now.day, monthrange(month.year, month.month)[1]))
    first = shown.replace(day=1)
    if shown > end(first):
        first = (first + timedelta(days=31)).replace(day=1)
    start = end(first - timedelta(days=1)) + timedelta(days=1)
    return start, (end(first) - start).days + 1


def ranges_ago(kind: str, ago: int, today: str) -> str:
    """A day of the range of ``kind`` that lies ``ago`` ranges before the one that holds ``today``."""
    if type(ago) is not int or ago < 0:
        raise Invalid("ago", "ago must be a whole number that is 0 or more.")
    day = today
    try:
        for _ in range(ago):
            day = (date_range(kind, day, today)[0] - timedelta(days=1)).isoformat()
    except OverflowError:
        raise Invalid("ago", "ago goes back too far.") from None
    return day
