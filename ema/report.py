"""Report builder: metric tables, plain facts, the verified narrative and "How this was measured".

The numbers are produced by code from the cache. The narrative is written by a model that sees
only a numbers summary, and is shown only if rule-based checks pass. Nothing names a person.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import __version__
from .metrics import Metric, compute_all, window_facts
from .narrative import generate_narrative
from .store import Store
from .summary import build_summary

NARRATIVE_PLACEHOLDER = (
    "The numbers above are computed by code from GitHub data."
)


@dataclass
class NarrativeOutcome:
    status: str          # written | withheld | unavailable | off
    section: str         # Markdown for the Narrative section
    text: str | None = None
    attempts: int = 0
    problems: list[str] = field(default_factory=list)
    short: str = ""      # one line for the terminal
    rejected_draft: str = ""   # kept in the JSON file only, to see what the model wrote

def make_narrative(metrics: list[Metric], facts: dict, days: int, store: Store, llm,
                   enabled: bool = True) -> NarrativeOutcome:
    if not enabled:
        return NarrativeOutcome("off", "Not generated (turned off with --no-narrative). " + NARRATIVE_PLACEHOLDER,
                                short="Narrative: off")
    if llm is None:
        return NarrativeOutcome(
            "off", "Not generated: no language model is configured (set LLM_API_KEY in .env). "
            + NARRATIVE_PLACEHOLDER, short="Narrative: skipped, no LLM_API_KEY set")
    summary = build_summary(metrics, facts, days)
    res = generate_narrative(summary, llm, store.all_logins())
    if res.error:
        return NarrativeOutcome("unavailable", f"Not generated: {res.error}. " + NARRATIVE_PLACEHOLDER,
                                attempts=res.attempts, short=f"Narrative: not generated ({res.error})")
    if res.text is None:
        lines = "\n".join(f"- {p}" for p in res.problems)
        section = ("Withheld: the model's draft failed these automatic checks on both attempts, "
                   "so it is not shown.\n\n" + lines + "\n\n" + NARRATIVE_PLACEHOLDER)
        return NarrativeOutcome("withheld", section, attempts=res.attempts, problems=res.problems,
                                rejected_draft=res.last_draft, 
                                short=f"Narrative: withheld, failed {len(res.problems)} checks "
                                      f"after {res.attempts} attempts")
    model = getattr(llm, "model", "a language model")
    section = (res.text + "\n\n_Written by " + model + ". A rule-based checker confirmed every number, "
               "citation and wording rule; it cannot judge whether the interpretation is wise._")
    return NarrativeOutcome("written", section, text=res.text, attempts=res.attempts,
                            short=f"Narrative: written and verified (attempt {res.attempts})")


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


def _freshness_line(f: dict, generated: datetime) -> str:
    at = f.get("data_fetched_at")
    if not at:
        return "- Data freshness unknown: no completed fetch is recorded in the cache."
    fetched = datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    line = f"- Data fetched from GitHub on {at.replace('T', ' ').replace('Z', ' UTC')}."
    if generated - fetched > timedelta(days=1):
        line += (" **Warning: this is more than a day old, so newer pull requests and releases are "
                 "missing. Run the report again without --offline.**")
    return line


def build_report(repo: str, days: int, metrics: list[Metric], facts: dict, generated: datetime,
                 narrative: str = NARRATIVE_PLACEHOLDER) -> str:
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
        _freshness_line(facts, generated),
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
        narrative,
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


def metrics_payload(repo: str, days: int, metrics: list[Metric], facts: dict, generated: datetime,
                    outcome: NarrativeOutcome | None = None) -> dict:
    return {
        "repo": repo,
        "days": days,
        "generated_at": generated.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tool_version": __version__,
        "facts": facts,
        "narrative": None if outcome is None else {
            "status": outcome.status, "attempts": outcome.attempts,
            "problems": outcome.problems, "text": outcome.text,
            "rejected_draft": outcome.rejected_draft or None,
        },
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
                 out_dir: str | Path = "reports", llm=None, narrative: bool = True
                 ) -> tuple[Path, Path, NarrativeOutcome]:
    now = now or datetime.now(timezone.utc)
    metrics = compute_all(store, days, now, min_n)
    facts = window_facts(store, days, now)
    outcome = make_narrative(metrics, facts, days, store, llm, enabled=narrative)
    stem = f"{repo.replace('/', '__')}-{now.strftime('%Y-%m-%d')}"
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    md_path, json_path = folder / f"{stem}.md", folder / f"{stem}.json"
    md_path.write_text(build_report(repo, days, metrics, facts, now, outcome.section), encoding="utf-8")
    json_path.write_text(
        json.dumps(metrics_payload(repo, days, metrics, facts, now, outcome), indent=2), encoding="utf-8"
    )
    return md_path, json_path, outcome