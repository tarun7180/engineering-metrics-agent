"""Look inside the local cache to hand-check the metrics (no network, nothing is sent anywhere).

Usage:  python scripts/inspect_cache.py fastapi/fastapi --days 30

This is a debugging aid for you. It prints titles and logins from your own cache;
reports and model prompts never include them.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ema.collect import windows  # noqa: E402
from ema.metrics import _hours  # noqa: E402
from ema.store import Store, cache_path  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # titles may contain emoji; Windows consoles can not print them
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--rows", type=int, default=8, help="how many rows to show in each list")
    args = ap.parse_args()

    path = cache_path(args.repo)
    if not path.exists():
        print(f"No cache for {args.repo}. Run: ema fetch {args.repo} --days {args.days}")
        return 1
    start, end, earlier = windows(args.days)
    with Store(path) as s:
        print("Rows in cache:", s.counts())
        everything = s.pulls_merged_between(start, end)
        pulls = [p for p in everything if not p["is_bot"]]
        print(f"Window {start} to {end}")
        print(f"Merged pull requests: {len(everything)} ({len(everything) - len(pulls)} bots left out)")
        rels = s.releases_between(earlier, end)
        newest = ", ".join(f"{r['tag']} ({r['published_at'][:10]})" for r in rels[-3:][::-1]) or "none"
        print(f"Releases in cache, both windows: {len(rels)}; newest: {newest}")
        print("  (if GitHub shows releases in this period but this says 0, tell me)")

        rows = []
        for p in pulls:
            first = p["first_commit_at"]
            if not first or first > p["merged_at"]:
                first = p["created_at"]
            reviews = [r for r in s.reviews_for(p["number"])
                       if not r["author_is_reviewer"] and r["submitted_at"]]
            rows.append((_hours(first, p["merged_at"]), p, len(reviews)))
        rows.sort(key=lambda r: r[0])

        def show(title: str, subset) -> None:
            print(f"\n{title}")
            for lead, p, k in subset:
                size = p["additions"] + p["deletions"]
                print(f"  #{p['number']:<6} lead {lead:7.1f} h  size {size:6}  reviews {k:2}  "
                      f"{p['author'][:14]:<14} {p['title'][:46]}")

        show("Shortest lead times (first commit to merge):", rows[: args.rows])
        show("Longest lead times:", rows[-args.rows:][::-1])
        without = sum(1 for _, _, k in rows if k == 0)
        print(f"\nPull requests with no review by someone other than the author: {without} of {len(rows)}")
        print("Most frequent authors:", Counter(p["author"] for _, p, _ in rows).most_common(5))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())