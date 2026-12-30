"""Command-line entry: ``bin/diet records``."""
import argparse
import sys

from ..diet import records_cli


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="bin/diet", description="Diet Tracker.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("records", help="Print the saved records as JSON.", add_help=False)
    if argv[:1] == ["records"]:
        return records_cli.main(argv[1:])
    parser.parse_args(argv)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
