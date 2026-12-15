"""Rule-based checks on the narrative. No model is involved in checking.

V1 every number must appear in the summary      V2 every bullet cites a real metric id or [data]
V3 no causes, advice or judgment words          V4 no names of people or accounts
V5 insufficient and thin metrics are handled honestly      V6 format: 4 to 14 bullets
V7 every metric is cited at least once (nothing important is skipped)
V8 plain prose: metric ids only inside [brackets], no copied labels, one citation at the end of each bullet, at most 260 characters
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .summary import ID_PATTERN, Summary, numbers_in

BANNED = [
    "because", "due to", "caused", "causes", "led to", "leads to", "thanks to", "driven by",
    "reason", "blame", "result of", "as a result",
    "good", "bad", "poor", "great", "excellent", "healthy", "unhealthy", "struggling",
    "slow", "fast", "underperform",
    "should", "must", "need to", "recommend", "improve",
]
BANNED_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in BANNED) + r")\b", re.IGNORECASE)
CITATION_RE = re.compile(r"\[([^\]]+)\]")
TRAILING_CITATION_RE = re.compile(r"\s*\[[^\]]+\]\.?$")
COPIED_LABEL_RE = re.compile(r"THIN SAMPLE|\bn=|\bsamples n\b|previous window \d", re.IGNORECASE)
MAX_BULLET = 260      # characters per bullet
MAX_BULLETS = 14      # bullets per narrative

@dataclass
class VerifyResult:
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def _bullets(text: str) -> tuple[list[str], list[str]]:
    bullets, stray = [], []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        (bullets if line.startswith("- ") else stray).append(line)
    return bullets, stray


def _close(a: float, b: float) -> bool:
    return abs(a - b) < 1e-9


def verify(narrative: str, summary: Summary, forbidden_names: set[str] | frozenset[str] = frozenset()) -> VerifyResult:
    problems: list[str] = []
    bullets, stray = _bullets(narrative)

    # V6 format
    if stray:
        problems.append(f"V6: every line must start with '- ' (found: {stray[0][:50]!r})")
    if not 4 <= len(bullets) <= MAX_BULLETS:
        problems.append(f"V6: write 4 to {MAX_BULLETS} bullets (found {len(bullets)})")

    # V1 numbers, over the whole text
    for n in numbers_in(CITATION_RE.sub(" ", narrative)):
        if not any(_close(n, a) for a in summary.allowed):
            problems.append(f"V1: the number {n:g} is not in the data summary")

    # V3 banned words
    for w in sorted({m.group(0).lower() for m in BANNED_RE.finditer(narrative)}):
        problems.append(f"V3: the word '{w}' is not allowed (no causes, advice or judgments)")

    # V4 names
    lowered = narrative.lower()
    if "@" in narrative:
        problems.append("V4: do not use @ handles")
    for name in sorted(forbidden_names):
        if re.search(r"(?<![\w-])" + re.escape(name.lower()) + r"(?![\w-])", lowered):
            problems.append("V4: the text contains an account name from the data")
            break

    # V2 citations and V5 honesty, per bullet
    valid = summary.metric_ids | {"data"}
    for b in bullets:
        short = b[:60]
        cited: set[str] = set()
        for group in CITATION_RE.findall(b):
            cited |= {c.strip() for c in re.split(r"[,\s]+", group) if c.strip()}
        if not cited:
            problems.append(f"V2: no citation like [M1] or [data] in: {short!r}")
            continue
        for c in sorted(cited - valid):
            problems.append(f"V2: '{c}' is not a metric id or [data] (in: {short!r})")
        body = CITATION_RE.sub(" ", b)
        body_numbers = numbers_in(body)
        for mid in sorted(cited & summary.insufficient):
            if not re.search(r"insufficient|not enough", body, re.IGNORECASE):
                problems.append(f"V5: {mid} has insufficient data; the bullet must say so (in: {short!r})")
        for mid in sorted(cited & set(summary.thin)):
            if not any(_close(n, summary.thin[mid]) for n in body_numbers):
                problems.append(f"V5: {mid} is a thin sample; the bullet must state its sample size "
                                f"{summary.thin[mid]} (in: {short!r})")

    # V8 plain prose
    for b in bullets:
        body = CITATION_RE.sub(" ", b)
        if not TRAILING_CITATION_RE.search(b) or "[" in TRAILING_CITATION_RE.sub("", b):
            problems.append(f"V8: put exactly one citation at the very end of the bullet (in: {b[:50]!r})")
        if len(b) > MAX_BULLET:
            problems.append(f"V8: a bullet is longer than {MAX_BULLET} characters; split it (in: {b[:50]!r})")
        if ID_PATTERN.search(body):
            problems.append(f"V8: metric ids may appear only inside [brackets] (in: {b[:50]!r})")
        if COPIED_LABEL_RE.search(body):
            problems.append(f"V8: do not copy labels such as 'THIN SAMPLE' or 'n=' from the summary (in: {b[:50]!r})")
    
    # V7 coverage
    cited_anywhere: set[str] = set()
    for group in CITATION_RE.findall(narrative):
        cited_anywhere |= {c.strip() for c in re.split(r"[,\s]+", group) if c.strip()}
    missing = sorted(summary.metric_ids - cited_anywhere)
    if missing:
        problems.append("V7: these metrics are not covered: " + ", ".join(missing)
                        + " (several metrics may share a bullet)")
    
    return VerifyResult(problems)