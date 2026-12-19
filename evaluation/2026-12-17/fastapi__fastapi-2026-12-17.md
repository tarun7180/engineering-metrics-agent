# Engineering metrics: fastapi/fastapi

Generated 2026-12-17 - window 2026-11-17 to 2026-12-17 (30 days), compared with the 30 days before - ema 0.1.0

## The data behind the numbers

- 16 merged pull requests by people in the window; 66 more by bots were left out.
- 13 of 16 (81%) had no review by someone other than the author.
- 9 releases were published in the window.
- 0 issues labelled bug or incident were opened in the window.
- Data fetched from GitHub on 2026-12-17 08:06:32 UTC.

## Metrics

| ID | Metric | Value | Unit | n | Previous | Change |
| --- | --- | --- | --- | --- | --- | --- |
| M1 | Deployment frequency | insufficient data |  | 9 | 9.8 |  |
| M2 | Lead time for changes | 0.3 | hours | 16 | 0.2 | +36% |
| M3 | Change failure rate | insufficient data |  | 6 | 0 |  |
| M4 | Time to restore | insufficient data |  | 0 | insufficient data |  |
| S1 | Pull request size | 328 | lines | 16 | 162 | +102% |
| S2 | Time to first review | insufficient data |  | 3 | insufficient data |  |
| S3 | Pull request throughput | 3.7 | per week | 16 | 18.7 | -80% |
| S4 | Review concentration | 80 | % | 10 | 53 | +27 pts |

Values with fewer than 10 samples are shown as "insufficient data" and have no trend. Change is relative for most metrics and in percentage points (pts) for metrics measured in %.

## Narrative

Not generated (turned off with --no-narrative). The numbers above are computed by code from GitHub data.

## How this was measured

- Source: the GitHub REST API, read-only, cached locally. No model touched the numbers.
- Window: 2026-11-17T00:00:00Z to 2026-12-17T00:00:00Z; previous window starts 2026-10-18T00:00:00Z.
- Deployments are counted from published releases.
- Bot pull requests are excluded. Medians are used because delivery times are skewed.
- Team-level only. No individual names are shown or used to rank anyone.

What each metric means and where it falls short:

- **M1 Deployment frequency.** Counts published releases per week. A release is a proxy for a deployment.
- **M2 Lead time for changes.** Median hours from the first commit in a pull request to its merge. The true measure ends in production, which GitHub does not show.
- **M3 Change failure rate.** Share of releases followed within 7 days by a hotfix or revert pull request (title or label). Releases less than 7 days old are left out. This is a heuristic and can miss or over-count failures.
- **M4 Time to restore.** Median hours from opening to closing issues labelled bug or incident. None still open and not counted. Bug issues are not always incidents.
- **S1 Pull request size.** Median lines changed (additions plus deletions). Generated files inflate it.
- **S2 Time to first review.** Median hours from opening to the first review by a person other than the author (bots ignored). 13 of 16 merged pull requests had no such review and are not counted. Reviews held outside GitHub are invisible.
- **S3 Pull request throughput.** Merged pull requests per week. Says nothing about the value delivered.
- **S4 Review concentration.** Share of reviews done by the two most active reviewers, out of 4 reviewers. Names are not shown. It shows a risk pattern, not individual performance.
