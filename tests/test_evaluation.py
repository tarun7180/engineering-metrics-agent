import pytest

from ema.collect import collect
from ema.errors import TooBigError
from ema.evaluation import (compare, fetch_pr_facts, result_row, results_markdown, sample_prs,
                            summarize, tool_values)
from ema.github import GitHubClient
from ema.metrics import compute_all, window_facts
from tests.fakes import FakeFetch, ok
from tests.test_collect import BASE, listed, setup
from tests.test_collect import NOW as COLLECT_NOW
from tests.test_metrics import NOW, store  # noqa: F401
from ema.store import Store


def test_tool_values_and_sample_are_repeatable_and_human_only(store):
    sample = sample_prs(store, "o/r", 30, NOW, k=10)
    assert sorted(s["number"] for s in sample) == [1, 2, 3, 5]       # the bot #4 is never sampled
    again = sample_prs(store, "o/r", 30, NOW, k=10)
    assert [s["number"] for s in sample] == [s["number"] for s in again]
    assert len(sample_prs(store, "o/r", 30, NOW, k=2)) == 2
    by = {s["number"]: s for s in sample}
    assert by[1]["lead_hours"] == 48 and by[1]["size"] == 100 and by[1]["first_review_hours"] == 12
    assert by[3]["has_outside_review"] is False and by[3]["first_review_hours"] is None
    assert by[5]["lead_hours"] == 12 and by[5]["first_review_hours"] == 1
    assert by[1]["url"] == "https://github.com/o/r/pull/1"
    assert tool_values(store, "o/r", 999) is None


def test_result_row_and_markdown(store):
    metrics = compute_all(store, 30, NOW, min_n=3)
    row = result_row("o/r", metrics, window_facts(store, 30, NOW))
    assert row["M2"] == "36.0 h" and row["S1"] == "40" and row["S3"] == "0.9/wk" and row["S4"] == "75%"
    assert row["M1"] == "n/a (n=2)" and row["no_outside_review_pct"] == 25 and row["insufficient"] == 3
    md = results_markdown([row, {"repo": "x/y", "status": "skipped: too big"}], 30, "2026-12-15")
    assert "| o/r | 4 | 1 | 25% | 2 |" in md and "skipped: too big" in md


def fresh_client():
    routes = {
        f"{BASE}/pulls/1/commits": [ok([{"commit": {"author": {"date": "2026-11-12T00:00:00Z"}}},
                                         {"commit": {"author": {"date": "2026-11-09T12:00:00Z"}}}])],
        f"{BASE}/pulls/1/reviews": [ok([
            {"id": 1, "user": {"login": "ci[bot]"}, "submitted_at": "2026-11-10T01:00:00Z"},
            {"id": 2, "user": {"login": "alice"}, "submitted_at": "2026-11-10T02:00:00Z"},
            {"id": 3, "user": {"login": "bob"}, "submitted_at": "2026-11-11T00:00:00Z"}])],
        f"{BASE}/pulls/1": [ok({"number": 1, "user": {"login": "alice"}, "created_at": "2026-11-10T00:00:00Z",
                               "merged_at": "2026-11-15T00:00:00Z", "additions": 10, "deletions": 2})],
    }
    return GitHubClient(fetch=FakeFetch(routes), sleep=lambda s: None)


def test_independent_fetch_ignores_author_and_bot_reviews():
    facts = fetch_pr_facts(fresh_client(), "o/r", 1)
    assert facts == {"merged_at": "2026-11-15T00:00:00Z", "lead_hours": 132.0, "size": 12,
                     "first_review_hours": 24.0, "has_outside_review": True}


def test_compare_and_summarize():
    tool = {"merged_at": "2026-11-15T00:00:00Z", "lead_hours": 132.0, "size": 12,
            "first_review_hours": 24.0, "has_outside_review": True}
    fresh = fetch_pr_facts(fresh_client(), "o/r", 1)
    assert all(compare(tool, fresh).values())
    wrong = dict(tool, size=13, first_review_hours=None, has_outside_review=False)
    result = compare(wrong, fresh)
    assert result["size"] is False and result["has_outside_review"] is False
    assert result["first_review_hours"] is False and result["lead_hours"] is True
    s = summarize([compare(tool, fresh), result])
    assert s["size"] == (1, 2) and s["lead_hours"] == (2, 2)


def test_collect_refuses_a_repository_that_is_too_big():
    client, fetch = setup([listed(1), listed(2), listed(3)])
    with Store() as s:
        with pytest.raises(TooBigError, match="3 pull requests"):
            collect("o/r", 30, client, s, now=COLLECT_NOW, max_new_prs=2)
        assert s.get_pull(1) is None                      # nothing was fetched
        assert not any("/pulls/1" in url and "per_page" not in url for url, _ in fetch.calls)