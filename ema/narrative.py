"""Ask the model to describe the numbers, check the answer with rules, retry once, else withhold."""
from __future__ import annotations

from dataclasses import dataclass, field

from .errors import LLMError
from .summary import Summary
from .verify import verify

SYSTEM = """You write the short narrative for an engineering metrics report.
You receive a data summary. Follow these rules exactly:
- Use only numbers that appear in the summary, copied exactly as written. Never calculate new numbers.
- Write 4 to 7 bullet lines. Every line starts with "- ".
- End every bullet with its citation in square brackets: a metric id such as [M1] or [M2, S3], or [data] for the data facts.
- Describe what the numbers show and how they changed. Do not give causes, advice or judgments. Avoid words like good, bad, slow, fast, because, should.
- For a metric marked "insufficient data", say that there is not enough data and give no value.
- For a metric marked THIN SAMPLE, state its sample size in that bullet.
- Never mention people, account names, pull request titles or code. Do not use outside knowledge about the project.
- Output only the bullets."""

MAX_ATTEMPTS = 2


@dataclass
class NarrativeResult:
    text: str | None
    attempts: int = 0
    problems: list[str] = field(default_factory=list)  # problems of the last failed attempt
    error: str = ""                                    # set when the model could not be reached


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
        user = (f"Data summary:\n\n{summary.text}\n\nYour previous answer failed these checks:\n"
                + "\n".join(f"- {p}" for p in check.problems)
                + "\n\nWrite the bullets again and fix every problem.")
    return result