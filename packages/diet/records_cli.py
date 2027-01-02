"""``bin/diet records``: print the saved records as JSON, read-only, with weights and masses in the unit set in the app.
And ``bin/diet name``."""
import argparse
import json
import sys

from . import views
from ..paths import home
from .schema import KINDS, Invalid, valid_date
from .store import Records, Unusable


def _date(value: str) -> str:
    try:
        return valid_date(value)
    except Invalid as error:
        raise argparse.ArgumentTypeError(error.message) from None


def name(argv: list[str]) -> int:
    """``bin/diet name``."""
    parser = argparse.ArgumentParser(prog="bin/diet name", description="Set the name that stands in the dashboard's top bar.")
    parser.add_argument("name", help='"" for none')
    given = parser.parse_args(argv).name.strip()
    try:
        Records(home()).set_name(given or None)
    except Unusable as error:
        print(error.message, file=sys.stderr)
        return 1
    print(f"The name is {given} now." if given else "There is no name now.")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="bin/diet records", description="Print the saved records as JSON.")
    parser.add_argument("--date", metavar="YYYY-MM-DD", type=_date, help="only this day's records")
    day = parser.parse_args(argv).date
    try:
        document = Records(home()).read()
    except Unusable as error:
        print(error.message, file=sys.stderr)
        return 1

    def shown(entries: list[dict]) -> list[dict]:
        return [entry for entry in entries if day in (None, entry["date"])]
    printed = {**{kind: [views.in_shown_unit(document, record) for record in shown(document[kind])] for kind in KINDS},
               "nothing_eaten": [marked for marked in document["nothing_eaten"] if day in (None, marked)],
               "day_summary": shown(document["day_summary"]),
               "targets": {name: shown(entries) for name, entries in document["profile"]["targets"].items()},
               "resting": shown(document["profile"]["resting"])}
    print(json.dumps(views.without_app_fields(printed), ensure_ascii=False, indent=2))
    return 0
