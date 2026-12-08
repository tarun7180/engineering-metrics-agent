"""The only thing the language model ever sees: a plain-text summary of the computed numbers.

No pull request titles, no code, no names. The same text is used to decide which numbers
the verifier will allow in the narrative.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .metrics import Metric

ID_PATTERN = re.compile(r"\b[MS][1-4]\b")
NUMBER_PATTERN = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> list[float]:
    """Every number in the text, ignoring metric ids such as M1 or S4."""
    cleaned = ID_PATTERN.sub(" ", text)
    return [float(n.replace(",", "")) for n in NUMBER_PATTERN.findall(cleaned)]


@dataclass
class Summary:
    text: str
    allowed: set[float]
    metric_ids: set[str]
    insufficient: set[str] = field(default_factory=set)
    thin: dict[str, int] = field(default_factory=dict)  # metric id -> sample size


def build_summary(metrics: list[Metric], facts: dict, days: int) -> Summary:
    lines = [
        f"Window: the last {days} days, compared with the {days} days before.",
        "",
        "DATA FACTS (cite as [data])",
        f"- merged pull requests by people: {facts['human_prs']}",
        f"- merged pull requests by bots, left out: {facts['bots_excluded']}",
    ]
    if facts["human_prs"]:
        pct = round(facts["human_prs_without_outside_review"] / facts["human_prs"] * 100)
        lines.append(f"- pull requests with no review by someone other than the author: "
                     f"{facts['human_prs_without_outside_review']} of {facts['human_prs']} ({pct}%)")
    lines.append(f"- releases published in the window: {facts['releases_in_window']}")
    lines.append(f"- issues labelled bug or incident opened: {facts['bug_incident_issues']}")
    lines.append(f"- deployments are counted from: {facts['deployment_source']}")
    lines += ["", "METRICS (cite by id, for example [M1])"]
    insufficient, thin = set(), {}
    for m in metrics:
        if m.insufficient:
            insufficient.add(m.id)
            lines.append(f"{m.id} {m.name}: insufficient data (only {m.n} samples)")
            continue
        parts = [f"{m.id} {m.name}: {m.shown()} {m.unit}", f"samples n={m.n}"]
        if m.previous_shown() != "insufficient data":
            parts.append(f"previous window {m.previous_shown()}")
        if m.change_label:
            parts.append(f"change {m.change_label}")
        if m.n < 2 * m.min_n:
            thin[m.id] = m.n
            parts.append("THIN SAMPLE")
        lines.append("; ".join(parts))
    text = "\n".join(lines)
    return Summary(text=text, allowed=set(numbers_in(text)), metric_ids={m.id for m in metrics},
                   insufficient=insufficient, thin=thin)