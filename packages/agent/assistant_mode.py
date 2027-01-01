"""What a chat runtime started by this app may use, and what it is told.

Only this project's tool server (``bin/diet-tools``), registered for the one turn; each
of its tools allowed by exact name; no shell, no native file access and none of the
account's own connectors. ``packages/diet/assistant.md`` is given as written, followed by
the turn's clock. ``CALL_LIMIT_SECONDS`` is the one call and idle limit the app sets on a runtime.
"""
import datetime
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .. import diet
from ..diet import tools
from ..paths import HOME_SETTING

SERVER_NAME = diet.SERVER_NAME
CALL_LIMIT_SECONDS = 120
TEXT_FILE = Path(diet.__file__).resolve().with_name("assistant.md")


def text() -> str:
    return TEXT_FILE.read_text(encoding="utf-8")


def bindings() -> list[str]:
    """Every tool the server offers, by the name a runtime's allow list takes."""
    return tools.names()


# A native CLI gets only the newest turn's clock, so an earlier "in 3 minutes" would seem to be counted from now.
NEWEST_ONLY = ("This is when the newest message was sent. Earlier messages of this chat were sent earlier, "
               "each at its own time, and times worked out for them were right then.\n")


def text_for_turn(context_update: str = "") -> str:
    """Append the driver's captured clock without changing the authored prefix."""
    return text() + ("\n" + context_update + NEWEST_ONLY if context_update else "")


def _known_zone(name) -> ZoneInfo | None:
    """The zone of that IANA name; None for a missing or unknown one."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, TypeError, OSError):
        return None


def context_update(*, now: datetime.datetime | None = None, timezone: str | None = None) -> str:
    """The clock lines of one turn: the time in UTC and, in a known zone, where the message was sent."""
    now = datetime.datetime.now(datetime.timezone.utc) if now is None else now
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("logical clock must include a timezone")
    timestamp = now.astimezone(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    clock, zone = f"Current date and time (UTC): {timestamp}\n", _known_zone(timezone)
    if zone is None:
        return clock
    local = now.astimezone(zone)
    return (clock + f"Time on the device this message came from: {local:%A} {local.isoformat(timespec='seconds')}, "
                    f"time zone {timezone}\n")


def tool_env(conversation_id: str, turn: int, timezone: str | None) -> dict[str, str]:
    """What the tool server of one turn is told: which turn it serves, the zone of the device the
    message came from when it is known, and the storage folder this server was started with, if any."""
    chosen = os.environ.get(HOME_SETTING)
    return {diet.TURN_SETTING: f"{conversation_id}:{turn}",
            **({diet.TIMEZONE_SETTING: timezone} if _known_zone(timezone) else {}),
            **({HOME_SETTING: chosen} if chosen else {})}


def server_command(checkout: Path) -> str:
    return str(Path(checkout) / "bin" / "diet-tools")


def write_config(path: Path, document: dict) -> Path:
    """Write one per-turn configuration file, readable by this user only."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as handle:
        json.dump(document, handle)
    return path
