"""Evaluation helpers: one results row per repository, a repeatable sample of pull requests,
and an independent re-fetch that checks the stored values against GitHub again.

The re-fetch uses its own small calculation (not the metrics code) on freshly downloaded data.
It tests the collector, the cache and the metric code together. It does not test whether
the metric definitions are the right ones; that is what the manual spot-check on the
GitHub website is for.
"""
from __future__ import annotations

import csv
import hashlib
from datetime import datetime
from pathlib import Path

from .collect import windows
from .metrics import Metric, first_review_hours, lead_hours
from .store import Store

DEFAULT_REPOS = [
    "fastapi/fastapi",        # maintainer-led, many bot pull requests
    "pallets/flask",          # small community library
    "psf/requests",           # very quiet: shows how thin data is handled
    "prometheus/prometheus",  # organisation-run, review-heavy
    "cli/cli",                # product team of a company
]
METRIC_IDS = ["M1", "M2", "M3", "M4", "S1", "S2", "S3", "S4"]
SHORT_UNITS = {"per week": "/wk", "hours": " h", "lines": "", "%": "%"}
SAMPLE_FIELDS = ["repo", "number", "url", "merged_at", "lead_hours", "size", "first_review_hours",
                 "has_outside_review"]
HOURS_TOLERANCE = 0.01  # 36 seconds


def short_value(m: Metric) -> str:
    if m.insufficient:
        return f"n/a (n={m.n})"
    return f"{m.shown()}{SHORT_UNITS.get(m.unit, '')}"


def result_row(repo: str, metrics: list[Metric], facts: dict) -> dict:
    by_id = {m.id: m for m in metrics}
    people = facts["human_prs"]
    row = {
        "repo": repo,
        "status": "ok",
        "people_prs": people,
        "bot_prs": facts["bots_excluded"],
        "no_outside_review_pct": (round(facts["human_prs_without_outside_review"] / people * 100)
                                  if people else ""),
        "releases": facts["releases_in_window"],
    }
    for mid in METRIC_IDS:
        row[mid] = short_value(by_id[mid])
    row["insufficient"] = sum(1 for m in metrics if m.insufficient)
    row["data_fetched_at"] = facts.get("data_fetched_at") or ""
    return row


def failed_row(repo: str, status: str) -> dict:
    row = {"repo": repo, "status": status}
    return row


RESULT_FIELDS = (["repo", "status", "people_prs", "bot_prs", "no_outside_review_pct", "releases"]
                 + METRIC_IDS + ["insufficient", "data_fetched_at"])


def results_markdown(rows: list[dict], days: int, day: str) -> str:
    head = ["Repository", "People PRs", "Bot PRs", "No outside review", "Releases"] + METRIC_IDS
    lines = [
        f"# Evaluation run {day}: last {days} days",
        "",
        "| " + " | ".join(head) + " |",
        "| " + " | ".join(["---"] * len(head)) + " |",
    ]
    for r in rows:
        if r["status"] != "ok":
            lines.append(f"| {r['repo']} | " + r["status"] + " |" + " |" * (len(head) - 2))
            continue
        pct = f"{r['no_outside_review_pct']}%" if r["no_outside_review_pct"] != "" else "n/a"
        cells = [r["repo"], r["people_prs"], r["bot_prs"], pct, r["releases"]] + [r[m] for m in METRIC_IDS]
        lines.append("| " + " | ".join(str(c) for c in cells) + " |")
    lines += ["", "n/a (n=...) means too few samples to show a number; the sample size is in brackets.", ""]
    return "\n".join(lines)


# ---- the sample ----------------------------------------------------------------
def tool_values(store: Store, repo: str, number: int) -> dict | None:
    pr = store.get_pull(number)
    if pr is None or not pr["merged_at"]:
        return None
    review = first_review_hours(store, pr)
    return {
        "repo": repo,
        "number": number,
        "url": f"https://github.com/{repo}/pull/{number}",
        "merged_at": pr["merged_at"],
        "lead_hours": round(lead_hours(pr), 4),
        "size": pr["additions"] + pr["deletions"],
        "first_review_hours": None if review is None else round(review, 4),
        "has_outside_review": review is not None,
    }


def sample_prs(store: Store, repo: str, days: int, now: datetime | None = None, k: int = 4) -> list[dict]:
    """A repeatable pick of merged pull requests by people in the window (hash order, no randomness)."""
    start, end, _ = windows(days, now)
    people = [p["number"] for p in store.pulls_merged_between(start, end) if not p["is_bot"]]
    people.sort(key=lambda n: hashlib.sha1(f"{repo}#{n}".encode()).hexdigest())
    rows = [tool_values(store, repo, n) for n in people[:k]]
    return [r for r in rows if r]


# ---- independent re-fetch ---------------------------------------------------------
def _parse(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _hours(a: str, b: str) -> float:
    return max(0.0, (_parse(b) - _parse(a)).total_seconds() / 3600)


def fetch_pr_facts(client, repo: str, number: int) -> dict:
    """Download one pull request again and compute the sampled values with separate code."""
    pr, _ = client.get(f"/repos/{repo}/pulls/{number}")
    commits = list(client.paginate(f"/repos/{repo}/pulls/{number}/commits"))
    reviews = list(client.paginate(f"/repos/{repo}/pulls/{number}/reviews"))
    author = (pr.get("user") or {}).get("login", "")
    merged, created = pr["merged_at"], pr["created_at"]
    dates = [c["commit"]["author"]["date"] for c in commits if c["commit"]["author"]["date"]]
    first = min(dates) if dates else created
    if first > merged:
        first = created
    outside = sorted(
        r["submitted_at"] for r in reviews
        if r.get("submitted_at") and r.get("user")
        and r["user"]["login"] != author and not r["user"]["login"].lower().endswith("[bot]")
    )
    return {
        "merged_at": merged,
        "lead_hours": round(_hours(first, merged), 4),
        "size": pr["additions"] + pr["deletions"],
        "first_review_hours": round(_hours(created, outside[0]), 4) if outside else None,
        "has_outside_review": bool(outside),
    }


def _close(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= HOURS_TOLERANCE


def compare(tool: dict, fresh: dict) -> dict[str, bool]:
    return {
        "merged_at": tool["merged_at"] == fresh["merged_at"],
        "lead_hours": _close(tool["lead_hours"], fresh["lead_hours"]),
        "size": tool["size"] == fresh["size"],
        "has_outside_review": tool["has_outside_review"] == fresh["has_outside_review"],
        "first_review_hours": _close(tool["first_review_hours"], fresh["first_review_hours"]),
    }


def summarize(checks: list[dict[str, bool]]) -> dict[str, tuple[int, int]]:
    """For each field: (matches, total)."""
    out = {}
    for field in ("merged_at", "lead_hours", "size", "has_outside_review", "first_review_hours"):
        out[field] = (sum(1 for c in checks if c[field]), len(checks))
    return out


# ---- csv ------------------------------------------------------------------------------
def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_sample_keys(path: Path) -> list[tuple[str, int]]:
    with open(path, newline="", encoding="utf-8") as f:
        return [(r["repo"], int(r["number"])) for r in csv.DictReader(f)]