"""Which calendar day a request means. "Today" is the day on the person's device."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .schema import Invalid, valid_date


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
