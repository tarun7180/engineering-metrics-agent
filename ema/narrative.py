"""Ask the model to describe the numbers, check the answer with rules, retry once, else withhold."""
from __future__ import annotations

from dataclasses import dataclass, field

from .errors import LLMError
from .summary import Summary
from .verify import verify

SYSTEM = """You write the short narrative for an engineering metrics report.
You receive a data summary. Follow these rules exactly:
- Use only numbers that appear in the summary, copied exactly as written. Never calculate new numbers.
- Write 6 to 14 bullet lines. Every line starts with "- ". Put the data facts first, then cover EVERY metric M1 to S4 at least once (metrics may share a bullet when they belong together).
- End every bullet with exactly one citation in square brackets, and use no other square brackets in the bullet: a metric id such as [M1] or [M2, S3], or [data] for the data facts.
- Describe what the numbers show and how they changed. Do not give causes, advice or judgments. Avoid words like good, bad, slow, fast, because, should.
- For a metric marked "insufficient data", write exactly: "<metric name> has insufficient data" and give no value and no sample count.
- For a metric marked THIN SAMPLE, state its sample size in that bullet.
- Never mention people, account names, pull request titles or code. Do not use outside knowledge about the project.
- Write plain English sentences, one idea per bullet and at most two sentences. Do not copy the summary's labels or layout: never write "THIN SAMPLE", "n=" or "samples n". Say "based on only 12 samples" instead. Refer to metrics by name in words, and use ids only inside the brackets. Keep each bullet under 250 characters; split the data facts into several short bullets.
- Output only the bullets."""

MAX_ATTEMPTS = 2


@dataclass
class NarrativeResult:
    text: str | None
    attempts: int = 0
    problems: list[str] = field(default_factory=list)  # problems of the last failed attempt
    error: str = ""                                    # set when the model could not be reached
    last_draft: str = ""                               # the last answer that failed the checks

def generate_narrative(summary: Summary, llm, forbidden_names=frozenset()) -> NarrativeResult:
    user = f"Data summary:\n\n{summary.text}"
    result = NarrativeResult(text=None)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        result.attempts = attempt
        try:
            draft = llm.complete(SYSTEM, user)
        except LLMError as e:
            result.error = str(e)
            return result
        check = verify(draft, summary, forbidden_names)
        if check.ok:
            result.text, result.problems = draft, []
            return result
        result.problems = check.problems
        result.last_draft = draft
        user = (f"Data summary:\n\n{summary.text}\n\nYour previous answer failed these checks:\n"
                + "\n".join(f"- {p}" for p in check.problems)
                + "\n\nWrite the bullets again and fix every problem.")
    return result