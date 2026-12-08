"""Report builder: metric tables, plain facts and the "How this was measured" section.

Everything here is produced by code from the cache. Nothing in the report names a person.
A model-written narrative is added in a later step.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .metrics import Metric, compute_all, window_facts
from .store import Store

NARRATIVE_PLACEHOLDER = (
    "Not generated in this version. The numbers above are computed by code from GitHub data."
)


def _facts_lines(f: dict) -> list[str]:
    if f["human_prs"] == 0:
        lines = ["- No merged pull requests by people in this window. The repository may be quiet; "
                 "try a longer window."]
    else:
        pct = round(f["human_prs_without_outside_review"] / f["human_prs"] * 100)
        lines = [
            f"- {f['human_prs']} merged pull requests by people in the window; "
            f"{f['bots_excluded']} more by bots were left out.",
            f"- {f['human_prs_without_outside_review']} of {f['human_prs']} ({pct}%) had no review "
            "by someone other than the author.",
        ]
    if f["deployment_source"] == "releases":
        lines.append(f"- {f['releases_in_window']} releases were published in the window.")
    else:
        lines.append("- No releases were found, so merged pull requests stand in for deployments.")
    lines.append(f"- {f['bug_incident_issues']} issues labelled bug or incident were opened in the window.")
    return lines


def build_report(repo: str, days: int, metrics: list[Metric], facts: dict, generated: datetime) -> str:
    min_n = metrics[0].min_n if metrics else 10
    out = [
        f"# Engineering metrics: {repo}",
        "",
        f"Generated {generated.strftime('%Y-%m-%d')} - window {facts['window_start'][:10]} to "
        f"{facts['window_end'][:10]} ({days} days), compared with the {days} days before - "
        f"ema {__version__}",
        "",
        "## The data behind the numbers",
        "",
        *_facts_lines(facts),
        "",
        "## Metrics",
        "",
        "| ID | Metric | Value | Unit | n | Previous | Change |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for m in metrics:
        unit = "" if m.insufficient else m.unit
        out.append(f"| {m.id} | {m.name} | {m.shown()} | {unit} | {m.n} | {m.previous_shown()} | {m.change_label} |")
    out += [
        "",
        f"Values with fewer than {min_n} samples are shown as \"insufficient data\" and have no trend. "
        "Change is relative for most metrics and in percentage points (pts) for metrics measured in %.",
        "",
        "## Narrative",
        "",
        NARRATIVE_PLACEHOLDER,
        "",
        "## How this was measured",
        "",
        "- Source: the GitHub REST API, read-only, cached locally. No model touched the numbers.",
        f"- Window: {facts['window_start']} to {facts['window_end']}; "
        f"previous window starts {facts['previous_start']}.",
        "- Deployments are counted from "
        + ("published releases." if facts["deployment_source"] == "releases"
           else "merged pull requests, because no releases were found."),
        "- Bot pull requests are excluded. Medians are used because delivery times are skewed.",
        "- Team-level only. No individual names are shown or used to rank anyone.",
        "",
        "What each metric means and where it falls short:",
        "",
    ]
    out += [f"- **{m.id} {m.name}.** {m.note}" for m in metrics]
    out.append("")
    return "\n".join(out)


def metrics_payload(repo: str, days: int, metrics: list[Metric], facts: dict, generated: datetime) -> dict:
    return {
        "repo": repo,
        "days": days,
        "generated_at": generated.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tool_version": __version__,
        "facts": facts,
        "metrics": [
            {
                "id": m.id, "name": m.name, "unit": m.unit, "value": m.value, "shown": m.shown(),
                "n": m.n, "previous": m.previous, "previous_n": m.previous_n,
                "change": m.change_label or None, "insufficient": m.insufficient, "note": m.note,
            }
            for m in metrics
        ],
    }


def write_report(repo: str, days: int, store: Store, min_n: int = 10, now: datetime | None = None,
                 out_dir: str | Path = "reports") -> tuple[Path, Path]:
    now = now or datetime.now(timezone.utc)
    metrics = compute_all(store, days, now, min_n)
    facts = window_facts(store, days, now)
    stem = f"{repo.replace('/', '__')}-{now.strftime('%Y-%m-%d')}"
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    md_path, json_path = folder / f"{stem}.md", folder / f"{stem}.json"
    md_path.write_text(build_report(repo, days, metrics, facts, now), encoding="utf-8")
    json_path.write_text(
        json.dumps(metrics_payload(repo, days, metrics, facts, now), indent=2), encoding="utf-8"
    )
    return md_path, json_path