"""Metrics M1-M4 (DORA-style) and S1-S4 (SPACE-style signals), computed from the cache.

Everything here is plain code: no model is involved. All metrics are proxies built from
git and GitHub data, and each one carries a note that says so. Bot pull requests are
excluded. Medians are used because delivery times are skewed.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from .collect import ISO, windows
from .store import Store

FAILURE_TITLE = re.compile(r"\b(revert|reverts|hotfix|rollback)\b", re.IGNORECASE)
FAILURE_LABELS = {"hotfix", "revert", "rollback"}
FAILURE_DAYS = 7


@dataclass
class Metric:
    id: str
    name: str
    unit: str
    value: float | None
    n: int
    previous: float | None
    previous_n: int
    note: str
    min_n: int = 10

    @property
    def insufficient(self) -> bool:
        return self.value is None or self.n < self.min_n

    @property
    def change_percent(self) -> float | None:
        """Change against the previous window. None when either side is too thin."""
        if self.insufficient or self.previous is None or self.previous_n < self.min_n:
            return None
        if self.previous == 0:
            return None
        return (self.value - self.previous) / self.previous * 100  # type: ignore[operator]

    def shown(self) -> str:
        return "insufficient data" if self.insufficient else format_value(self.value, self.unit)
        
    @property
    def change_label(self) -> str:
        """Change against the previous window as text. Percent metrics use points, not percent."""
        pct = self.change_percent
        if pct is None:
            return ""
        if self.unit == "%":
            return f"{self.value - self.previous:+.0f} pts"  # type: ignore[operator]
        return f"{pct:+.0f}%"

    def previous_shown(self) -> str:
        if self.previous is None or self.previous_n < self.min_n:
            return "insufficient data"
        return format_value(self.previous, self.unit)
    
def format_value(value: float | None, unit: str) -> str:
    """The one place that decides how a number is displayed (the verifier uses it too)."""
    if value is None:
        return "n/a"
    if unit in ("lines", "%"):
        return f"{value:.0f}"
    return f"{value:.1f}"


# ---- helpers -------------------------------------------------------------
def _parse(s: str) -> datetime:
    return datetime.strptime(s, ISO).replace(tzinfo=timezone.utc)


def _hours(a: str, b: str) -> float:
    return max(0.0, (_parse(b) - _parse(a)).total_seconds() / 3600)


def _weeks(start: str, end: str) -> float:
    return (_parse(end) - _parse(start)).total_seconds() / (7 * 86400)


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def _is_failure(pr: dict) -> bool:
    if FAILURE_TITLE.search(pr.get("title", "")):
        return True
    return any(l.lower() in FAILURE_LABELS for l in pr.get("labels", []))


def is_bot_login(login: str) -> bool:
    return login.lower().endswith("[bot]")


def outside_reviews(store: Store, pr_number: int) -> list[dict]:
    """Reviews by someone other than the author, with a submit time, and not by a bot."""
    return [r for r in store.reviews_for(pr_number)
            if not r["author_is_reviewer"] and r["submitted_at"] and r["reviewer"]
            and not is_bot_login(r["reviewer"])]

def lead_hours(pr: dict) -> float:
    """Hours from the first commit to the merge; falls back to the opening time."""
    first = pr["first_commit_at"]
    if not first or first > pr["merged_at"]:
        first = pr["created_at"]
    return _hours(first, pr["merged_at"])


def first_review_hours(store: Store, pr: dict) -> float | None:
    """Hours from opening to the first review by a person other than the author, or None."""
    times = [r["submitted_at"] for r in outside_reviews(store, pr["number"])]
    return _hours(pr["created_at"], min(times)) if times else None

@dataclass
class Ctx:
    store: Store
    source: str  # "releases" or "merges": what counts as a deployment

    def pulls(self, start: str, end: str) -> list[dict]:
        return [p for p in self.store.pulls_merged_between(start, end) if not p["is_bot"]]


# ---- metric functions: (ctx, start, end) -> (value, n, note) ---------------
def m1_deployment_frequency(ctx: Ctx, start: str, end: str):
    if ctx.source == "releases":
        n = len(ctx.store.releases_between(start, end))
        note = "Counts published releases per week. A release is a proxy for a deployment."
    else:
        n = len(ctx.pulls(start, end))
        note = ("No releases found, so this counts merged pull requests per week. "
                "A merge is not always a deployment.")
    return n / _weeks(start, end), n, note


def m2_lead_time(ctx: Ctx, start: str, end: str):
    hours = [lead_hours(p) for p in ctx.pulls(start, end)]
    note = ("Median hours from the first commit in a pull request to its merge. "
            "The true measure ends in production, which GitHub does not show.")
    return _median(hours), len(hours), note


def m3_change_failure_rate(ctx: Ctx, start: str, end: str):
    if ctx.source == "releases":
        cutoff = (_parse(end) - timedelta(days=FAILURE_DAYS)).strftime(ISO)
        eligible = [r for r in ctx.store.releases_between(start, end) if r["published_at"] <= cutoff]
        failures = [p for p in ctx.pulls(start, end) if _is_failure(p)]
        failed = 0
        for r in eligible:
            limit = (_parse(r["published_at"]) + timedelta(days=FAILURE_DAYS)).strftime(ISO)
            if any(r["published_at"] < p["merged_at"] <= limit for p in failures):
                failed += 1
        n = len(eligible)
        note = (f"Share of releases followed within {FAILURE_DAYS} days by a hotfix or revert pull request "
                f"(title or label). Releases less than {FAILURE_DAYS} days old are left out. "
                "This is a heuristic and can miss or over-count failures.")
        return (failed / n * 100 if n else None), n, note
    pulls = ctx.pulls(start, end)
    failed = sum(1 for p in pulls if _is_failure(p))
    note = ("No releases found, so this is the share of merged pull requests that are themselves "
            "hotfixes or reverts (title or label). This is a heuristic.")
    return (failed / len(pulls) * 100 if pulls else None), len(pulls), note


def m4_time_to_restore(ctx: Ctx, start: str, end: str):
    issues = ctx.store.issues_created_between(start, end)
    closed = [i for i in issues if i["closed_at"]]
    hours = [_hours(i["created_at"], i["closed_at"]) for i in closed]
    still_open = len(issues) - len(closed)
    note = ("Median hours from opening to closing issues labelled bug or incident. "
            f"{'None' if not still_open else still_open} still open and not counted. "
            "Bug issues are not always incidents.")
    return _median(hours), len(hours), note


def s1_pr_size(ctx: Ctx, start: str, end: str):
    sizes = [p["additions"] + p["deletions"] for p in ctx.pulls(start, end)]
    return _median(sizes), len(sizes), "Median lines changed (additions plus deletions). Generated files inflate it."


def s2_time_to_first_review(ctx: Ctx, start: str, end: str):
    hours, without = [], 0
    pulls = ctx.pulls(start, end)
    for p in pulls:
        h = first_review_hours(ctx.store, p)
        if h is not None:
            hours.append(h)
        else:
            without += 1
    note = (f"Median hours from opening to the first review by a person other than the author (bots ignored). "
            f"{without} of {len(pulls)} merged pull requests had no such review and are not counted. "
            "Reviews held outside GitHub are invisible.")
    return _median(hours), len(hours), note


def s3_throughput(ctx: Ctx, start: str, end: str):
    n = len(ctx.pulls(start, end))
    return n / _weeks(start, end), n, "Merged pull requests per week. Says nothing about the value delivered."


def s4_review_concentration(ctx: Ctx, start: str, end: str):
    counts: Counter[str] = Counter()
    for p in ctx.pulls(start, end):
        for r in outside_reviews(ctx.store, p["number"]):
            counts[r["reviewer"]] += 1
    total = sum(counts.values())
    top2 = sum(c for _, c in counts.most_common(2))
    note = (f"Share of reviews done by the two most active reviewers, out of {len(counts)} reviewers. "
            "Names are not shown. It shows a risk pattern, not individual performance.")
    return (top2 / total * 100 if total else None), total, note


METRICS: list[tuple[str, str, str, Callable]] = [
    ("M1", "Deployment frequency", "per week", m1_deployment_frequency),
    ("M2", "Lead time for changes", "hours", m2_lead_time),
    ("M3", "Change failure rate", "%", m3_change_failure_rate),
    ("M4", "Time to restore", "hours", m4_time_to_restore),
    ("S1", "Pull request size", "lines", s1_pr_size),
    ("S2", "Time to first review", "hours", s2_time_to_first_review),
    ("S3", "Pull request throughput", "per week", s3_throughput),
    ("S4", "Review concentration", "%", s4_review_concentration),
]


def compute_all(store: Store, days: int, now: datetime | None = None, min_n: int = 10) -> list[Metric]:
    """Compute every metric for the window and for the equal window before it."""
    start, end, earlier = windows(days, now)
    total_releases = len(store.releases_between(earlier, end))
    ctx = Ctx(store, "releases" if total_releases else "merges")
    out = []
    for mid, name, unit, fn in METRICS:
        value, n, note = fn(ctx, start, end)
        prev_value, prev_n, _ = fn(ctx, earlier, start)
        out.append(Metric(mid, name, unit, value, n, prev_value, prev_n, note, min_n))
    return out


def format_table(metrics: list[Metric]) -> str:
    """A plain-text table for the terminal."""
    rows = [("ID", "Metric", "Value", "Unit", "n", "Change")]
    for m in metrics:
        ch = m.change_percent
        change = "" if ch is None else f"{ch:+.0f}%"
        rows.append((m.id, m.name, m.shown(), "" if m.insufficient else m.unit, str(m.n), m.change_label))
    widths = [max(len(r[i]) for r in rows) for i in range(6)]
    return "\n".join("  ".join(c.ljust(widths[i]) for i, c in enumerate(r)).rstrip() for r in rows)

def window_facts(store: Store, days: int, now: datetime | None = None) -> dict:
    """Plain counts about the data behind the metrics. No names, no titles."""
    start, end, earlier = windows(days, now)
    everything = store.pulls_merged_between(start, end)
    people = [p for p in everything if not p["is_bot"]]
    without_review = sum(
        1 for p in people
                if not outside_reviews(store, p["number"])
    )
    return {
        "window_start": start,
        "window_end": end,
        "previous_start": earlier,
        "merged_total": len(everything),
        "bots_excluded": len(everything) - len(people),
        "human_prs": len(people),
        "human_prs_without_outside_review": without_review,
        "releases_in_window": len(store.releases_between(start, end)),
        "deployment_source": "releases" if store.releases_between(earlier, end) else "merges",
        "bug_incident_issues": len(store.issues_created_between(start, end)),
        "data_fetched_at": store.last_fetch(),
    }