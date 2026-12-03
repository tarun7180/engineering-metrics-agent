"""Every expected value below was worked out by hand from the fixture data."""
from datetime import datetime, timezone

import pytest

from ema.cli import format_summary, run_metrics
from ema.collect import CollectSummary
from ema.metrics import Metric, compute_all, format_table, format_value
from ema.store import Store

NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)   # window: 2026-10-31 .. 2026-11-30 (30 days)
WEEKS = 30 / 7


def add_pr(s, n, created, merged, first=None, add=0, dele=0, title="", labels=(), bot=0, author="alice"):
    s.upsert_pull({"number": n, "title": title or f"PR {n}", "created_at": created, "first_commit_at": first,
                   "merged_at": merged, "additions": add, "deletions": dele, "labels": list(labels),
                   "is_bot": bot, "author": author, "details_fetched": 1})


def add_review(s, rid, pr, at, who, self_review=0):
    s.upsert_review({"review_id": rid, "pr_number": pr, "submitted_at": at, "reviewer": who,
                     "author_is_reviewer": self_review})


@pytest.fixture
def store():
    s = Store()
    # p1: lead 48h, size 100, first external review 12h after opening (bob 12:00; carol later)
    add_pr(s, 1, "2026-11-03T00:00:00Z", "2026-11-04T00:00:00Z", first="2026-11-02T00:00:00Z", add=80, dele=20)
    add_review(s, 10, 1, "2026-11-03T12:00:00Z", "bob")
    add_review(s, 11, 1, "2026-11-03T14:00:00Z", "carol")
    # p2: lead 24h, size 50, first review 6h
    add_pr(s, 2, "2026-11-05T06:00:00Z", "2026-11-06T00:00:00Z", first="2026-11-05T00:00:00Z", add=40, dele=10)
    add_review(s, 20, 2, "2026-11-05T12:00:00Z", "bob")
    # p3: lead 48h, size 30, only a self-review, so no external review
    add_pr(s, 3, "2026-11-10T00:00:00Z", "2026-11-12T00:00:00Z", first="2026-11-10T00:00:00Z", add=30)
    add_review(s, 30, 3, "2026-11-10T06:00:00Z", "alice", self_review=1)
    # p4: a bot, ignored everywhere
    add_pr(s, 4, "2026-11-08T00:00:00Z", "2026-11-09T00:00:00Z", add=999, bot=1, author="dependabot[bot]")
    # p5: a hotfix merged two days after release v1; lead 12h, size 10, review 1h
    add_pr(s, 5, "2026-11-15T12:00:00Z", "2026-11-16T00:00:00Z", first="2026-11-15T12:00:00Z", add=10,
           title="Hotfix: crash on start")
    add_review(s, 50, 5, "2026-11-15T13:00:00Z", "dave")
    # releases: v0 in the previous window; v1 and v2 in this one (v2 is under 7 days old)
    s.upsert_release({"release_id": 1, "tag": "v0", "published_at": "2026-10-10T00:00:00Z"})
    s.upsert_release({"release_id": 2, "tag": "v1", "published_at": "2026-11-14T00:00:00Z"})
    s.upsert_release({"release_id": 3, "tag": "v2", "published_at": "2026-11-25T00:00:00Z"})
    # issues: closed after 12h and 24h; one still open
    s.upsert_issue({"number": 1, "created_at": "2026-11-02T00:00:00Z", "closed_at": "2026-11-02T12:00:00Z", "labels": ["bug"]})
    s.upsert_issue({"number": 2, "created_at": "2026-11-10T00:00:00Z", "closed_at": "2026-11-11T00:00:00Z", "labels": ["bug"]})
    s.upsert_issue({"number": 3, "created_at": "2026-11-20T00:00:00Z", "closed_at": None, "labels": ["incident"]})
    yield s
    s.close()


def by_id(metrics):
    return {m.id: m for m in metrics}


def test_values_with_releases(store):
    m = by_id(compute_all(store, 30, NOW, min_n=1))
    assert m["M1"].value == pytest.approx(2 / WEEKS) and m["M1"].n == 2     # v1 and v2
    assert m["M2"].value == 36 and m["M2"].n == 4                            # median of 12, 24, 48, 48
    assert m["M3"].value == 100 and m["M3"].n == 1                           # only v1 is old enough; hotfix followed
    assert m["M4"].value == 18 and m["M4"].n == 2                            # median of 12 and 24
    assert m["S1"].value == 40 and m["S1"].n == 4                            # median of 10, 30, 50, 100
    assert m["S2"].value == 6 and m["S2"].n == 3                             # 12, 6, 1 hours; p3 has none
    assert m["S3"].value == pytest.approx(4 / WEEKS) and m["S3"].n == 4      # bot excluded
    assert m["S4"].value == 75 and m["S4"].n == 4                            # bob 2 + carol 1 of 4; self-review ignored


def test_bot_pull_requests_never_count(store):
    m = by_id(compute_all(store, 30, NOW, min_n=1))
    assert m["S1"].n == 4 and 999 not in (m["S1"].value,)


def test_notes_state_the_proxy_and_the_gaps(store):
    m = by_id(compute_all(store, 30, NOW, min_n=1))
    assert "proxy" in m["M1"].note
    assert "1 still open" in m["M4"].note
    assert "1 of 4" in m["S2"].note


def test_previous_window_and_trend(store):
    m = by_id(compute_all(store, 30, NOW, min_n=1))
    assert m["M1"].previous == pytest.approx(1 / WEEKS)     # only v0
    assert m["M1"].change_percent == pytest.approx(100)
    assert m["M3"].previous == 0 and m["M3"].change_percent is None   # division by zero is never shown
    assert m["M2"].previous is None and m["M2"].change_percent is None


def test_small_samples_are_insufficient_by_default(store):
    m = by_id(compute_all(store, 30, NOW))     # default min_n = 10
    assert all(x.insufficient for x in m.values())
    assert m["M2"].shown() == "insufficient data"
    assert all(x.change_percent is None for x in m.values())


def test_fallback_to_merges_when_no_releases():
    with Store() as s:
        add_pr(s, 1, "2026-11-03T00:00:00Z", "2026-11-04T00:00:00Z", add=5)
        add_pr(s, 2, "2026-11-05T00:00:00Z", "2026-11-06T00:00:00Z", add=5, title='Revert "add feature"')
        add_pr(s, 3, "2026-11-07T00:00:00Z", "2026-11-08T00:00:00Z", add=5, labels=["Hotfix"])
        add_pr(s, 4, "2026-11-09T00:00:00Z", "2026-11-10T00:00:00Z", add=5)
        m = by_id(compute_all(s, 30, NOW, min_n=1))
        assert m["M1"].value == pytest.approx(4 / WEEKS) and "merged pull requests" in m["M1"].note
        assert m["M3"].value == 50 and m["M3"].n == 4   # revert (title) and hotfix (label) of 4


def test_first_commit_after_merge_falls_back_to_created():
    with Store() as s:
        add_pr(s, 1, "2026-11-03T00:00:00Z", "2026-11-04T00:00:00Z", first="2026-11-20T00:00:00Z")
        assert by_id(compute_all(s, 30, NOW, min_n=1))["M2"].value == 24


def test_empty_cache_gives_no_numbers_and_no_crash():
    with Store() as s:
        m = compute_all(s, 30, NOW)
        assert len(m) == 8
        assert m[1].value is None and m[1].insufficient     # M2 has nothing to take a median of
        assert all(x.n == 0 for x in m)


def test_review_concentration_with_no_reviews_is_none():
    with Store() as s:
        add_pr(s, 1, "2026-11-03T00:00:00Z", "2026-11-04T00:00:00Z")
        assert by_id(compute_all(s, 30, NOW, min_n=1))["S4"].value is None


def test_format_value_rounding_rules():
    assert format_value(0.9333, "per week") == "0.9"
    assert format_value(36.0, "hours") == "36.0"
    assert format_value(40.0, "lines") == "40"
    assert format_value(74.6, "%") == "75"
    assert format_value(None, "hours") == "n/a"


def test_metric_shows_number_only_when_enough_data():
    thin = Metric("M2", "Lead time", "hours", 36.0, 4, None, 0, "note", min_n=10)
    ok = Metric("M2", "Lead time", "hours", 36.0, 12, None, 0, "note", min_n=10)
    assert thin.shown() == "insufficient data" and ok.shown() == "36.0"


def test_format_table_has_all_rows(store):
    text = format_table(compute_all(store, 30, NOW, min_n=1))
    assert len(text.splitlines()) == 9
    assert "Lead time for changes" in text and "36.0" in text


def test_summary_explains_zero_pull_requests():
    s = CollectSummary("o/r", "a", "b", "c")
    assert "No merged pull requests in this period" in format_summary(s)
    s.prs_total = 3
    assert "No merged pull requests" not in format_summary(s)


def test_run_metrics_without_cache_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    lines = []
    assert run_metrics("o/r", 30, 10, out=lines.append) == 1
    assert "ema fetch o/r" in lines[0]