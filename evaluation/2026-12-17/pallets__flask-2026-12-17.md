# Engineering metrics: pallets/flask

Generated 2026-12-17 - window 2026-11-17 to 2026-12-17 (30 days), compared with the 30 days before - ema 0.1.0

## The data behind the numbers

- No merged pull requests by people in this window. The repository may be quiet; try a longer window.
- No releases were found, so merged pull requests stand in for deployments.
- 0 issues labelled bug or incident were opened in the window.
- Data fetched from GitHub on 2026-12-17 08:06:40 UTC.

## Metrics

| ID | Metric | Value | Unit | n | Previous | Change |
| --- | --- | --- | --- | --- | --- | --- |
| M1 | Deployment frequency | insufficient data |  | 0 | insufficient data |  |
| M2 | Lead time for changes | insufficient data |  | 0 | insufficient data |  |
| M3 | Change failure rate | insufficient data |  | 0 | insufficient data |  |
| M4 | Time to restore | insufficient data |  | 0 | insufficient data |  |
| S1 | Pull request size | insufficient data |  | 0 | insufficient data |  |
| S2 | Time to first review | insufficient data |  | 0 | insufficient data |  |
| S3 | Pull request throughput | insufficient data |  | 0 | insufficient data |  |
| S4 | Review concentration | insufficient data |  | 0 | insufficient data |  |

Values with fewer than 10 samples are shown as "insufficient data" and have no trend. Change is relative for most metrics and in percentage points (pts) for metrics measured in %.

## Narrative

Not generated (turned off with --no-narrative). The numbers above are computed by code from GitHub data.

## How this was measured

- Source: the GitHub REST API, read-only, cached locally. No model touched the numbers.
- Window: 2026-11-17T00:00:00Z to 2026-12-17T00:00:00Z; previous window starts 2026-10-18T00:00:00Z.
- Deployments are counted from merged pull requests, because no releases were found.
- Bot pull requests are excluded. Medians are used because delivery times are skewed.
- Team-level only. No individual names are shown or used to rank anyone.

What each metric means and where it falls short:

- **M1 Deployment frequency.** No releases found, so this counts merged pull requests per week. A merge is not always a deployment.
- **M2 Lead time for changes.** Median hours from the first commit in a pull request to its merge. The true measure ends in production, which GitHub does not show.
- **M3 Change failure rate.** No releases found, so this is the share of merged pull requests that are themselves hotfixes or reverts (title or label). This is a heuristic.
- **M4 Time to restore.** Median hours from opening to closing issues labelled bug or incident. None still open and not counted. Bug issues are not always incidents.
- **S1 Pull request size.** Median lines changed (additions plus deletions). Generated files inflate it.
- **S2 Time to first review.** Median hours from opening to the first review by a person other than the author (bots ignored). 0 of 0 merged pull requests had no such review and are not counted. Reviews held outside GitHub are invisible.
- **S3 Pull request throughput.** Merged pull requests per week. Says nothing about the value delivered.
- **S4 Review concentration.** Share of reviews done by the two most active reviewers, out of 0 reviewers. Names are not shown. It shows a risk pattern, not individual performance.
