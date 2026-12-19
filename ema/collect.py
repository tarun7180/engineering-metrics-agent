"""Collector: fills the local cache for a time window.

It fetches the window you ask for plus an equal window before it, so a trend can be
shown later. Every pull request is saved as soon as it is fetched, so if GitHub's rate
limit stops a run, the same command continues where it stopped.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from .errors import GitHubError, RateLimitError, TooBigError
from .github import GitHubClient, check_repo
from .store import Store

DEFAULT_LABELS = ("bug", "incident")
ISO = "%Y-%m-%dT%H:%M:%SZ"


@dataclass
class CollectSummary:
    repo: str
    window_start: str      # start of the window you asked for
    window_end: str
    fetched_from: str      # start of the previous window (also fetched)
    prs_total: int = 0
    prs_fetched: int = 0   # needed new requests
    prs_cached: int = 0    # already in the cache, no requests
    releases: int = 0
    issues: int = 0
    requests: int = 0


def windows(days: int, now: datetime | None = None) -> tuple[str, str, str]:
    """Return (window_start, window_end, fetched_from) as ISO UTC strings.

    The window ends at the start of the current UTC day, so every run on the same day uses
    the same whole days and gives the same numbers. Today's partial day is left out.
    """
    if days < 1 or days > 365:
        raise ValueError("days must be between 1 and 365")
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    end = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days)
    earlier = end - timedelta(days=2 * days)
    return start.strftime(ISO), end.strftime(ISO), earlier.strftime(ISO)


def _is_bot(user: dict | None) -> bool:
    if not user:
        return False
    return user.get("type") == "Bot" or str(user.get("login", "")).endswith("[bot]")


def _label_names(labels: list[dict] | None) -> list[str]:
    return [l.get("name", "") for l in (labels or [])]


def _first_commit_time(commits: list[dict]) -> str | None:
    times = [c["commit"]["author"]["date"] for c in commits
             if c.get("commit", {}).get("author", {}).get("date")]
    return min(times) if times else None


def collect(
    repo: str,
    days: int,
    client: GitHubClient,
    store: Store,
    labels: tuple[str, ...] = DEFAULT_LABELS,
    now: datetime | None = None,
    progress: Callable[[str], None] = lambda msg: None,
    max_new_prs: int | None = None,
) -> CollectSummary:
    check_repo(repo)
    start, end, earlier = windows(days, now)
    summary = CollectSummary(repo, start, end, earlier)
    requests_before = client.requests_made

    try:
        pulls = list(client.merged_pulls(repo, earlier))
        summary.prs_total = len(pulls)
        todo = [p for p in pulls if not store.has_pull_details(p["number"])]
        summary.prs_cached = len(pulls) - len(todo)
        if max_new_prs is not None and len(todo) > max_new_prs:
            raise TooBigError(
                f"{repo}: {len(todo)} pull requests still to fetch (about {3 * len(todo)} requests), "
                f"above the limit of {max_new_prs}. Use a smaller --days value.")
        progress(f"{len(pulls)} merged pull requests found; {summary.prs_cached} already cached; "
                 f"{len(todo)} to fetch (about {3 * len(todo)} requests).")

        for i, item in enumerate(todo, 1):
            n = item["number"]
            detail = client.pull(repo, n)
            commits = client.pull_commits(repo, n)
            reviews = client.reviews(repo, n)
            author = (item.get("user") or {}).get("login", "")
            store.upsert_pull({
                "number": n,
                "title": item.get("title", ""),
                "created_at": item["created_at"],
                "first_commit_at": _first_commit_time(commits),
                "merged_at": item["merged_at"],
                "additions": detail.get("additions", 0),
                "deletions": detail.get("deletions", 0),
                "is_bot": 1 if _is_bot(item.get("user")) else 0,
                "author": author,
                "base_branch": (item.get("base") or {}).get("ref", ""),
                "labels": _label_names(item.get("labels")),
                "details_fetched": 1,
            })
            for r in reviews:
                reviewer = (r.get("user") or {}).get("login", "")
                if not r.get("submitted_at") or not reviewer:
                    continue  # pending review, or deleted account
                store.upsert_review({
                    "review_id": r["id"],
                    "pr_number": n,
                    "submitted_at": r["submitted_at"],
                    "reviewer": reviewer,
                    "author_is_reviewer": 1 if reviewer == author else 0,
                })
            summary.prs_fetched += 1
            if i % 10 == 0 or i == len(todo):
                progress(f"  pull requests fetched: {i} of {len(todo)}")
        store.log_fetch("pulls", "ok", f"{len(pulls)} found, {len(todo)} fetched")

        n_rel = 0
        for rel in client.releases(repo, earlier):
            store.upsert_release({
                "release_id": rel["id"],
                "tag": rel.get("tag_name", ""),
                "published_at": rel["published_at"],
            })
            n_rel += 1
        summary.releases = n_rel
        store.log_fetch("releases", "ok", f"{n_rel} releases")
        progress(f"{n_rel} releases saved.")

        found = client.issues(repo, list(labels), earlier)
        for issue in found:
            store.upsert_issue({
                "number": issue["number"],
                "created_at": issue["created_at"],
                "closed_at": issue.get("closed_at"),
                "labels": _label_names(issue.get("labels")),
            })
        summary.issues = len(found)
        store.log_fetch("issues", "ok", f"{len(found)} issues with labels {', '.join(labels)}")
        progress(f"{len(found)} issues saved (labels: {', '.join(labels)}).")
    except RateLimitError as e:
        store.log_fetch("collect", "stopped", str(e))
        summary.requests = client.requests_made - requests_before
        raise
    except GitHubError as e:
        store.log_fetch("collect", "failed", str(e))
        summary.requests = client.requests_made - requests_before
        raise
    summary.requests = client.requests_made - requests_before
    return summary