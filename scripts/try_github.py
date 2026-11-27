"""Try the GitHub client on a real repository (read-only, a few requests).

Usage:  python scripts/try_github.py psf/requests --days 30
"""
from __future__ import annotations

import argparse
import itertools
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ema.config import github_token, load_env  # noqa: E402
from ema.errors import EmaError  # noqa: E402
from ema.github import GitHubClient  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--limit", type=int, default=20, help="stop after this many pull requests")
    args = ap.parse_args()

    load_env()
    client = GitHubClient(token=github_token())
    since = (datetime.now(timezone.utc) - timedelta(days=args.days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        core = client.rate_limit()
        print(f"Token: {'yes' if client.token else 'no'} | rate limit: {core['remaining']} of {core['limit']} left")
        pulls = list(itertools.islice(client.merged_pulls(args.repo, since), args.limit))
        print(f"Merged pull requests since {since}: {len(pulls)} (capped at {args.limit})")
        if pulls:
            detail = client.pull(args.repo, pulls[0]["number"])
            print(f"  newest #{detail['number']}: +{detail['additions']} -{detail['deletions']} lines, "
                  f"{detail['commits']} commits")
        releases = list(itertools.islice(client.releases(args.repo, since), 50))
        print(f"Releases since then: {len(releases)}")
        print(f"Requests used by this script: {client.requests_made}")
    except EmaError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())