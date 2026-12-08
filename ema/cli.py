"""Command-line entry point."""
from __future__ import annotations

import argparse
import sys

from . import __version__
from .collect import CollectSummary, collect
from .config import github_token, load_env
from .errors import EmaError, RateLimitError
from .github import GitHubClient, check_repo
from .llm import llm_from_env
from .metrics import compute_all, format_table
from .report import write_report
from .store import Store, cache_path

NOT_YET = "This command is not built yet. See the build order in the architecture document."


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ema", description="Engineering Metrics Agent")
    p.add_argument("--version", action="version", version=f"ema {__version__}")
    sub = p.add_subparsers(dest="command")

    report = sub.add_parser("report", help="Write a metrics report for a repository")
    report.add_argument("repo", help="owner/name, for example psf/requests")
    report.add_argument("--days", type=int, default=90, help="window length in days (default 90)")
    report.add_argument("--offline", action="store_true",
                        help="use only the local cache; make no GitHub requests")
    report.add_argument("--no-narrative", action="store_true",
                        help="skip the model-written narrative (numbers only)")
    report.add_argument("--min-n", type=int, default=10, help="smallest sample shown as a number (default 10)")

    fetch = sub.add_parser("fetch", help="Fill the local cache only, no report")
    fetch.add_argument("repo", help="owner/name, for example psf/requests")
    fetch.add_argument("--days", type=int, default=90, help="window length in days (default 90)")

    metrics = sub.add_parser("metrics", help="Print the metrics from the local cache (no network)")
    metrics.add_argument("repo", help="owner/name, for example psf/requests")
    metrics.add_argument("--days", type=int, default=90, help="window length in days (default 90)")
    metrics.add_argument("--min-n", type=int, default=10, help="smallest sample shown as a number (default 10)")

    sub.add_parser("eval", help="Run the evaluation set")
    return p


def format_summary(s: CollectSummary) -> str:
    quiet = ""
    if s.prs_total == 0:
        quiet = ("\n  No merged pull requests in this period. The repository may be quiet; "
                 "try a longer --days value.")
    return (
        f"Cache filled for {s.repo}\n"
        f"  Window: {s.window_start} to {s.window_end} (and the equal window before it)\n"
        f"  Merged pull requests: {s.prs_total} ({s.prs_fetched} fetched now, {s.prs_cached} from cache)\n"
        f"  Releases: {s.releases} | Issues with bug/incident labels: {s.issues}\n"
        f"  GitHub requests used: {s.requests}"
        f"{quiet}"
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


def run_metrics(repo: str, days: int, min_n: int, out=print) -> int:
    path = cache_path(repo)
    if not path.exists():
        out(f"No cache for {repo} yet. Run: ema fetch {repo} --days {days}")
        return 1
    with Store(path) as store:
        metrics = compute_all(store, days, min_n=min_n)
    out(f"Metrics for {repo}, last {days} days (from the local cache; compared with the {days} days before)")
    out(format_table(metrics))
    out(f"Values with fewer than {min_n} samples are shown as 'insufficient data'.")
    return 0


def run_report(repo: str, days: int, offline: bool, min_n: int, client: GitHubClient | None,
               store: Store, out=print, out_dir: str = "reports", llm=None, narrative: bool = True) -> int:
    if not offline:
        assert client is not None
        code = run_fetch(repo, days, client, store, out)
        if code != 0:
            out("No report was written, because the data is incomplete.")
            return code
    md_path, json_path, outcome = write_report(repo, days, store, min_n=min_n, out_dir=out_dir,
                                               llm=llm, narrative=narrative)
    out(outcome.short)
    out(f"Report written: {md_path}")
    out(f"Data written:   {json_path}")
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
        if args.command == "report":
            load_env()
            check_repo(args.repo)
            if args.offline and not cache_path(args.repo).exists():
                print(f"No cache for {args.repo} yet. Run without --offline once to fill it.")
                return 1
            client = None if args.offline else GitHubClient(token=github_token())
            with Store(cache_path(args.repo)) as store:
                return run_report(args.repo, args.days, args.offline, args.min_n, client, store,
                                  llm=llm_from_env(), narrative=not args.no_narrative)
        if args.command == "metrics":
            check_repo(args.repo)
            return run_metrics(args.repo, args.days, args.min_n)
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