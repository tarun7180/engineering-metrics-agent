"""Command-line entry point. Commands arrive in later build steps."""
from __future__ import annotations

import argparse
import sys

from . import __version__
from .errors import EmaError

NOT_YET = "This command is not built yet. See the build order in the architecture document."


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ema", description="Engineering Metrics Agent")
    p.add_argument("--version", action="version", version=f"ema {__version__}")
    sub = p.add_subparsers(dest="command")

    report = sub.add_parser("report", help="Write a metrics report for a repository")
    report.add_argument("repo", help="owner/name, for example psf/requests")
    report.add_argument("--days", type=int, default=90, help="window length in days (default 90)")

    fetch = sub.add_parser("fetch", help="Fill the local cache only, no report")
    fetch.add_argument("repo")
    fetch.add_argument("--days", type=int, default=90)

    sub.add_parser("eval", help="Run the evaluation set")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    try:
        print(NOT_YET)
        return 2
    except EmaError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())