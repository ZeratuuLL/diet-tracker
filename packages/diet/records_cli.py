"""``bin/diet records``: print the saved records as JSON, read-only."""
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
    printed = {**{key: shown(document[key]) for key in (*KINDS, "day_summary")},
               "targets": {name: shown(entries) for name, entries in document["targets"].items()},
               "resting": shown(document["resting"])}
    print(json.dumps(views.without_old_net(printed), ensure_ascii=False, indent=2))
    return 0
