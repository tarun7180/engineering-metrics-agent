"""Re-download the sampled pull requests and compare them with what the tool stored.

    python scripts/crosscheck.py evaluation/2026-12-15/samples.csv

Uses about 3 requests per sampled pull request. Writes crosscheck.csv next to the sample file.
"""
import sys
from pathlib import Path

sys.path.insert(0, ".")
sys.stdout.reconfigure(errors="replace")

from ema.config import github_token, load_env
from ema.errors import EmaError
from ema.evaluation import compare, fetch_pr_facts, read_sample_keys, summarize, tool_values, write_csv
from ema.github import GitHubClient
from ema.store import Store, cache_path


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 1
    path = Path(sys.argv[1])
    load_env()
    client = GitHubClient(token=github_token())
    checks, rows = [], []
    for repo, number in read_sample_keys(path):
        with Store(cache_path(repo)) as store:
            tool = tool_values(store, repo, number)
        if tool is None:
            print(f"{repo}#{number}: not in the cache, skipped")
            continue
        try:
            fresh = fetch_pr_facts(client, repo, number)
        except EmaError as e:
            print(f"{repo}#{number}: {e}")
            return 2
        result = compare(tool, fresh)
        checks.append(result)
        bad = [k for k, ok in result.items() if not ok]
        print(f"{repo}#{number}: " + ("all match" if not bad else "MISMATCH in " + ", ".join(bad)))
        row = {"repo": repo, "number": number, "url": tool["url"], "all_match": not bad}
        for k in result:
            row[f"tool_{k}"], row[f"github_{k}"], row[f"match_{k}"] = tool[k], fresh[k], result[k]
        rows.append(row)
    if not rows:
        print("Nothing was checked.")
        return 1
    fields = ["repo", "number", "url", "all_match"] + [f"{p}_{k}" for k in result for p in ("tool", "github", "match")]
    write_csv(path.with_name("crosscheck.csv"), fields, rows)
    print("\nAgreement per field (matches / checked):")
    for field, (ok, total) in summarize(checks).items():
        print(f"  {field:<20} {ok} / {total}")
    print(f"\nWritten: {path.with_name('crosscheck.csv')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())