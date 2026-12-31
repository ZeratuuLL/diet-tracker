"""``bin/diet records``: print the saved records as JSON, read-only."""
import argparse
import json

from ..paths import home
from .store import KINDS, Invalid, Records, valid_date


def _date(value: str) -> str:
    try:
        return valid_date(value)
    except Invalid as error:
        raise argparse.ArgumentTypeError(error.message) from None


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="bin/diet records", description="Print the saved records as JSON.")
    parser.add_argument("--date", metavar="YYYY-MM-DD", type=_date, help="only this day's records")
    day = parser.parse_args(argv).date
    document = Records(home()).read()
    print(json.dumps({key: [entry for entry in document.get(key, []) if day in (None, entry["date"])]
                      for key in (*KINDS, "day_summary", "targets", "resting")}, ensure_ascii=False, indent=2))
    return 0
