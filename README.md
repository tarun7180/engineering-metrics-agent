# Engineering Metrics Agent (EMA)

A command-line tool that reads a GitHub repository's history through the free GitHub REST API, computes
DORA-style and SPACE-style delivery metrics **in plain code**, and writes a report. An optional language
model writes a short narrative, but it only ever sees a summary of the finished numbers, and a rule-based
checker rejects any sentence that is not backed by those numbers.

It is a practice project built by an engineering manager who has run delivery metrics programmes, to show
how to use an LLM where it helps (explaining) and keep it away from where it must not be trusted (counting).

> **Read this first.** These metrics are proxies built from GitHub data. A release is not always a
> deployment, a bug issue is not always an incident, and reviews held outside GitHub are invisible.
> Use the numbers to ask questions about a **team**, never to rank **people**. The tool shows no names.

## What it does

```
GitHub API --> local SQLite cache --> metrics (code only) --> report (.md and .json)
                                                  \
                                                   `--> summary of numbers --> LLM --> checker --> narrative
```

1. **Fetch** merged pull requests, reviews, releases and bug/incident issues, for the window you choose and
   an equal window before it. Everything is cached in SQLite; a rerun resumes and only fetches what is new.
2. **Compute** eight metrics with medians (not averages), bots excluded, and `insufficient data` when a
   metric has fewer than 10 samples.
3. **Report** a Markdown file and a JSON file with the numbers, the facts behind them, how each number was
   measured, and where it falls short.
4. **Narrative (optional)**: a model describes the numbers. Eight rules (V1 to V8, below) check the text.
   If the draft fails twice, it is withheld and the report says why. The numbers are never affected.

## The metrics

| ID | Metric | How it is measured | Main limit |
| --- | --- | --- | --- |
| M1 | Deployment frequency | Published releases per week (merged PRs per week if a repo has no releases) | A release is not always a deployment |
| M2 | Lead time for changes | Median hours from the first commit to the merge | Ends at merge, not at production |
| M3 | Change failure rate | Share of releases followed within 7 days by a hotfix or revert PR (title or label) | A heuristic; can miss or over-count |
| M4 | Time to restore | Median hours to close issues labelled bug or incident | Bugs are not always incidents |
| S1 | Pull request size | Median lines changed (additions plus deletions) | Generated files inflate it |
| S2 | Time to first review | Median hours from opening to the first review by a person other than the author | Reviews outside GitHub are invisible |
| S3 | Throughput | Merged PRs per week | Says nothing about value |
| S4 | Review concentration | Share of reviews done by the top two reviewers (no names shown) | A risk pattern, not performance |

## Quick start

Needs Python 3.10 or newer. The tool itself has no runtime dependencies (standard library only).

```powershell
git clone https://github.com/tarun7180/engineering-metrics-agent
cd engineering-metrics-agent
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env        # then edit .env
python -m pytest
```

On macOS or Linux, use `source .venv/bin/activate` and `cp .env.example .env`.

Put a free GitHub token in `.env` (`GITHUB_TOKEN=...`; a fine-grained token with read-only access to public
repositories is enough). Without a token GitHub allows 60 requests an hour; with one, 5,000. The language
model is optional: set `LLM_API_KEY` for any OpenAI-compatible service (Google's Gemini free tier is the
default in `.env.example`).

```powershell
ema fetch fastapi/fastapi --days 30                  # fill the cache (about 3 requests per pull request)
ema metrics fastapi/fastapi --days 30                # print the table from the cache, no network
ema report fastapi/fastapi --days 30                 # fetch if needed, write reports\*.md and *.json
ema report fastapi/fastapi --days 30 --offline       # no GitHub requests, uses the cache only
ema report fastapi/fastapi --days 30 --no-narrative  # numbers only
```

Windows end at the start of the current UTC day, so every run on the same day gives the same numbers. The
report states when the data was fetched and warns if it is more than a day old.

## Sample output

From `ema report fastapi/fastapi --days 30` (30 days to 10 December 2026, data fetched 8 December):

| ID | Metric | Value | Unit | n | Previous | Change |
| --- | --- | --- | --- | --- | --- | --- |
| M1 | Deployment frequency | 2.8 | per week | 12 | 8.9 | -68% |
| M2 | Lead time for changes | 0.5 | hours | 22 | 0.2 | +183% |
| M3 | Change failure rate | 0 | % | 10 | 0 |  |
| M4 | Time to restore | insufficient data |  | 0 | insufficient data |  |
| S1 | Pull request size | 324 | lines | 22 | 124 | +161% |
| S2 | Time to first review | insufficient data |  | 4 | insufficient data |  |
| S3 | Pull request throughput | 5.1 | per week | 22 | 17.0 | -70% |
| S4 | Review concentration | insufficient data |  | 9 | 50 |  |

Narrative written by `gemini-flash-lite-latest` and accepted by the checker:

- There were 22 merged pull requests by people, while 57 merged pull requests by bots were left out [data].
- A total of 18 of 22, or 82%, of pull requests had no review by someone other than the author [data].
- Deployment frequency [M1] was 2.8 per week based on only 12 samples, changing by -68% from the previous window of 8.9 [M1].
- Time to restore [M4] has insufficient data [M4].
- Pull request throughput [S3] was 5.1 per week with 22 samples, changing by -70% from the previous window of 17.0 [S3].

(Abridged. This run came before the "one citation at the end" rule, which is why some bullets cite twice.)

## How the narrative is kept honest

The model receives a plain-text summary of the computed numbers: no pull request titles, no code, no account
names. Its answer is accepted only if all of these hold:

| Rule | Check |
| --- | --- |
| V1 | Every number in the text appears in the summary (so it cannot invent or calculate its own) |
| V2 | Every bullet ends with a citation of a real metric id, or `[data]` |
| V3 | No causes, advice or judgments ("because", "should", "slow", "good" and similar) |
| V4 | No account name from the data, no `@` handles |
| V5 | A metric with insufficient data must be described as such; a thin sample (under 20) must state its size |
| V6 | 4 to 14 bullets, nothing outside bullets |
| V7 | Every metric is covered at least once |
| V8 | Plain prose: ids only inside the closing brackets, no copied labels, at most 260 characters per bullet |

If the first answer fails, the model gets the list of failed checks and tries once more. If it fails again,
the report shows the failures instead of the text, and the rejected draft is kept in the JSON file for
inspection. If the model service is unreachable (it retries timeouts and server errors twice), the report is
still written with all numbers.

**What this does and does not prove:** the checker shows the text is faithful to the numbers and free of
judgment words. It cannot show the text is insightful. The accepted narratives mostly restate the table.

## Evaluation

Run on five public repositories of different kinds, last 30 days to 17 December 2026
(`python scripts/evaluate.py`, about 1,500 GitHub requests; files in `evaluation/2026-12-17/`):

| Repository | People PRs | Bot PRs | No outside review | Releases | M1 | M2 | M3 | M4 | S1 | S2 | S3 | S4 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fastapi/fastapi | 16 | 66 | 81% | 9 | n/a (n=9) | 0.3 h | n/a (n=6) | n/a (n=0) | 328 | n/a (n=3) | 3.7/wk | 80% |
| pallets/flask | 0 | 0 | n/a | 0 | n/a (n=0) | n/a (n=0) | n/a (n=0) | n/a (n=0) | n/a (n=0) | n/a (n=0) | n/a (n=0) | n/a (n=0) |
| psf/requests | 0 | 1 | n/a | 0 | n/a (n=0) | n/a (n=0) | n/a (n=0) | n/a (n=0) | n/a (n=0) | n/a (n=0) | n/a (n=0) | n/a (n=0) |
| prometheus/prometheus | 135 | 21 | 0% | 5 | n/a (n=5) | 100.5 h | n/a (n=4) | n/a (n=0) | 99 | 9.9 h | 31.5/wk | 33% |
| cli/cli | 44 | 28 | 0% | 5 | n/a (n=5) | 20.1 h | n/a (n=3) | n/a (n=3) | 218 | 1.8 h | 10.3/wk | 79% |

`n/a (n=...)` means fewer than 10 samples; the sample size is in brackets.

**How accurate are the stored values?**

| Check | Result |
| --- | --- |
| Independent re-download of 12 sampled pull requests (4 each from fastapi, prometheus, cli): merge time, lead time, size, outside-review flag, time to first review, recomputed with separate code | 60 of 60 values match (`scripts/crosscheck.py`) |
| FastAPI releases in the window: tool against the GitHub releases page | 12 and 12, after a stale-cache bug was found and fixed (see lessons) |
| FastAPI PR #16856, lead time: first commit 18:54:40, merged 18:58:24 | 3 min 44 s, matches the stored 0.06 h |
| FastAPI PR #16781, no review by anyone but the author | matches |
| FastAPI 19 to 30 Nov, no merged PRs in the cache | GitHub also shows none; the gap is real |
| pallets/flask, 1 merged PR in 60 days | GitHub also shows 1 |
| Unit tests, expected values worked out by hand, no network | 98 passing |

What these checks do **not** show: the cross-check uses the same API and the same metric definitions as the
tool, so it tests the plumbing, not whether the definitions are the right ones; it checks single pull
requests, not the totals and medians in the table; and four of five repositories are well known open source
projects, not private company repositories with different habits.

## What I learned

- **Medians over bursty, small samples move with the window edge.** On FastAPI, shifting the window by one
  day moved 14 of 39 human PRs (a burst on 8 November) out of it: median PR size went from 110 to 268 lines.
  Windows now end at UTC midnight so same-day runs agree, but the sensitivity is a property of the data.
- **A stale cache looks like a real number.** My first report said 11 releases; GitHub showed 12 because the
  cache was a day old. Reports now print when the data was fetched and warn if it is over a day old.
- **A percentage change of a percentage misleads.** 50% to 80% reported as "+60%" hid a 30-point move; `%`
  metrics now show points.
- **Bots dominate some repositories.** 66 of 82 merged PRs on FastAPI in the window were from bots. Counting
  them would have inflated throughput and shrunk lead time. Bot reviewers are ignored too.
- **My own rules failed before the model did.** The first real narrative was withheld because my cap of 10
  bullets conflicted with my rule to cover all 8 metrics (the model wrote 12). Another early narrative
  copied my summary line by line and passed every check, which led to rule V8.
- **Free-tier models fail at busy times.** I saw read timeouts and HTTP 503 from the model service. The client
  now retries, and the report is written without a narrative if the model is unavailable.
- **Self-merging explains fast lead times.** FastAPI shows a 0.3 hour median lead time and 81% of PRs without an
  outside review. Lead time alone would have read as an efficient process.

## Limits

- GitHub only, public data only. Not tested on private repositories, GitLab or Jira.
- Deployment frequency and change failure rate rest on releases. At 30 days, four of the five repositories
  had too few releases to show them; longer windows are needed for projects that release monthly.
- Lead time ends at merge. Time to restore and failure rate are crude heuristics.
- The narrative is faithful but flat; it deliberately gives no causes, advice or judgments.
- Medians over fewer than about 30 samples swing with single events.
- A login that is also a common English word would wrongly trip the name check.

## Not built

- An "analyst" mode where the model queries the data with tools. Left out on purpose: it adds cost and risk
  and the narrative is limited by the rules, not by missing data.
- Lead time measured to the first release containing the change.

## Project layout

```
ema/            collect.py (fetch), store.py (SQLite), metrics.py, report.py, summary.py (what the model
                sees), narrative.py (ask, check, retry), verify.py (rules V1-V8), llm.py, github.py, cli.py,
                evaluation.py
scripts/        evaluate.py, crosscheck.py, try_github.py, try_llm.py, inspect_cache.py, list_releases.py,
                pr_by_day.py, pr_check.py
tests/          98 tests with a fake network and a fake model
evaluation/     results of the evaluation run, the cross-check and one report per repository
```

## Using it responsibly

Delivery metrics describe how work flows through a team. They do not measure how good any person is. The
reports are team-level on purpose and contain no names. Do not use them for individual performance reviews.