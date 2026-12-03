"""Command-line entry point."""
from __future__ import annotations

import argparse
import sys

from . import __version__
from .collect import CollectSummary, collect
from .config import github_token, load_env
from .errors import EmaError, RateLimitError
from .github import GitHubClient, check_repo
from .store import Store, cache_path

NOT_YET = "This command is not built yet. See the build order in the architecture document."


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ema", description="Engineering Metrics Agent")
    p.add_argument("--version", action="version", version=f"ema {__version__}")
    sub = p.add_subparsers(dest="command")

    report = sub.add_parser("report", help="Write a metrics report for a repository")
    report.add_argument("repo", help="owner/name, for example psf/requests")
    report.add_argument("--days", type=int, default=90, help="window length in days (default 90)")

    fetch = sub.add_parser("fetch", help="Fill the local cache only, no report")
    fetch.add_argument("repo", help="owner/name, for example psf/requests")
    fetch.add_argument("--days", type=int, default=90, help="window length in days (default 90)")

    sub.add_parser("eval", help="Run the evaluation set")
    return p


def format_summary(s: CollectSummary) -> str:
    return (
        f"Cache filled for {s.repo}\n"
        f"  Window: {s.window_start} to {s.window_end} (and the equal window before it)\n"
        f"  Merged pull requests: {s.prs_total} ({s.prs_fetched} fetched now, {s.prs_cached} from cache)\n"
        f"  Releases: {s.releases} | Issues with bug/incident labels: {s.issues}\n"
        f"  GitHub requests used: {s.requests}"
    )


def run_fetch(repo: str, days: int, client: GitHubClient, store: Store, out=print) -> int:
    try:
        summary = collect(repo, days, client, store, progress=out)
    except RateLimitError as e:
        out(f"Stopped: {e}")
        out("Progress is saved. Run the same command again after the reset and it will continue.")
        return 3
    out(format_summary(summary))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    try:
        if args.command == "fetch":
            load_env()
            check_repo(args.repo)
            client = GitHubClient(token=github_token())
            with Store(cache_path(args.repo)) as store:
                return run_fetch(args.repo, args.days, client, store)
        print(NOT_YET)
        return 2
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except EmaError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())