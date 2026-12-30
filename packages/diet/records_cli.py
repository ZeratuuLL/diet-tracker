"""``bin/diet records``: print the saved records as JSON, read-only."""
import argparse
import json

from ..paths import home
from .store import KINDS, Records


def main(argv: list[str]) -> int:
    argparse.ArgumentParser(prog="bin/diet records", description="Print the saved records as JSON.").parse_args(argv)
    document = Records(home()).read()
    print(json.dumps({key: document[key] for key in (*KINDS, "day_summary")}, ensure_ascii=False, indent=2))
    return 0
