"""Command-line entry: ``bin/diet serve``, ``bin/diet records``, ``bin/diet convert`` and ``bin/diet name``.

``serve`` runs the one server for a storage folder, when its records can be read. The others hand their
arguments to ``packages.diet.records_cli`` and ``packages.diet.convert``.
"""
import argparse
import sys
from urllib.parse import urlsplit

from . import server
from .. import paths
from ..diet import convert, records_cli
from ..diet.store import Records, Unusable


def _host_name(value: str) -> str:
    """A bare host name, lower-cased; a scheme, port, path or anything else is refused."""
    name = value.strip().lower()
    try:
        bare = bool(name) and urlsplit("//" + name).hostname == name
    except ValueError:
        bare = False
    if not bare:
        raise argparse.ArgumentTypeError("give a bare host name, without a scheme, port or path")
    return name


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="bin/diet", description="Diet Tracker: the server, and the saved records.")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Run the server on 127.0.0.1.", allow_abbrev=False)
    serve.add_argument("--port", type=int, default=server.DEFAULT_PORT, help=f"default {server.DEFAULT_PORT}")
    serve.add_argument("--allow-host", metavar="NAME", type=_host_name,
                       help="also answer requests addressed to this host name on any port, for a private proxy "
                            "on this desktop; the server still listens on 127.0.0.1 only")
    commands.add_parser("records", help="Print the saved records as JSON.", add_help=False)
    commands.add_parser("convert", help="Convert older saved records to this version.", add_help=False)
    commands.add_parser("name", help="Set the name that stands in the dashboard.", add_help=False)
    for command, run in (("records", records_cli.main), ("convert", convert.main), ("name", records_cli.name)):
        if argv[:1] == [command]:
            return run(argv[1:])
    args = parser.parse_args(argv)
    try:
        Records(paths.home()).read()
    except Unusable as error:
        print(error.message, file=sys.stderr)
        return 1
    return server.serve(args.port, args.allow_host)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
