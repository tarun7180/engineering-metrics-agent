"""Run the tool on several public repositories and write a results table and a sample of pull requests.

    python scripts/evaluate.py                    # the five default repositories, last 30 days
    python scripts/evaluate.py --days 30 --narrative
    python scripts/evaluate.py --repos pallets/flask psf/requests

It is safe to run again: pull requests already fetched are read from the cache.
Needs GITHUB_TOKEN in .env (about 1,000 requests per busy repository).
"""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, ".")
sys.stdout.reconfigure(errors="replace")

from ema.collect import collect
from ema.config import github_token, load_env
from ema.errors import EmaError, RateLimitError, TooBigError
from ema.evaluation import (DEFAULT_REPOS, RESULT_FIELDS, SAMPLE_FIELDS, failed_row, result_row,
                            results_markdown, sample_prs, write_csv)
from ema.github import GitHubClient, check_repo
from ema.llm import llm_from_env
from ema.metrics import compute_all, window_facts
from ema.report import write_report
from ema.store import Store, cache_path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repos", nargs="+", default=DEFAULT_REPOS)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--min-n", type=int, default=10)
    ap.add_argument("--sample", type=int, default=4, help="pull requests per repository for the cross-check")
    ap.add_argument("--max-new-prs", type=int, default=450, help="skip a repository needing more fetches than this")
    ap.add_argument("--narrative", action="store_true", help="also write the model narrative for each repository")
    args = ap.parse_args()

    load_env()
    token = github_token()
    if not token:
        print("No GITHUB_TOKEN in .env. Without it GitHub allows only 60 requests an hour; stopping.")
        return 1
    client = GitHubClient(token=token)
    llm = llm_from_env() if args.narrative else None
    now = datetime.now(timezone.utc)
    day = now.strftime("%Y-%m-%d")
    out_dir = Path("evaluation") / day
    out_dir.mkdir(parents=True, exist_ok=True)

    rows, samples, stopped = [], [], False
    for repo in args.repos:
        print(f"\n=== {repo} ===")
        if stopped:
            rows.append(failed_row(repo, "not run (rate limit reached earlier)"))
            continue
        try:
            check_repo(repo)
            with Store(cache_path(repo)) as store:
                collect(repo, args.days, client, store, progress=print, max_new_prs=args.max_new_prs, now=now)
                metrics = compute_all(store, args.days, now, args.min_n)
                facts = window_facts(store, args.days, now)
                write_report(repo, args.days, store, min_n=args.min_n, now=now, out_dir=out_dir,
                             llm=llm, narrative=args.narrative)
                rows.append(result_row(repo, metrics, facts))
                samples += sample_prs(store, repo, args.days, now, args.sample)
        except RateLimitError as e:
            print(f"Stopped: {e}\nProgress is saved; run the same command again after the reset.")
            rows.append(failed_row(repo, "stopped: rate limit (run again later)"))
            stopped = True
        except TooBigError as e:
            print(f"Skipped: {e}")
            rows.append(failed_row(repo, "skipped: too many new pull requests for one run"))
        except EmaError as e:
            print(f"Failed: {e}")
            rows.append(failed_row(repo, f"failed: {e}"))
        except Exception as e:  # keep going with the other repositories; the cause is printed
            print(f"Failed with an unexpected error: {type(e).__name__}: {e}")
            rows.append(failed_row(repo, f"failed: unexpected {type(e).__name__}"))

    write_csv(out_dir / "results.csv", RESULT_FIELDS, rows)
    write_csv(out_dir / "samples.csv", SAMPLE_FIELDS, samples)
    table = results_markdown(rows, args.days, day)
    (out_dir / "results.md").write_text(table, encoding="utf-8")
    print("\n" + table)
    print(f"GitHub requests used in this run: {client.requests_made}")
    print(f"Files are in {out_dir}: results.md, results.csv, samples.csv and one report per repository.")
    return 2 if stopped else 0


if __name__ == "__main__":
    raise SystemExit(main())