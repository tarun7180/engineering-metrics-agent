from datetime import datetime, timezone

import pytest

from ema.cli import run_fetch
from ema.collect import collect, windows
from ema.errors import GitHubError, RateLimitError
from ema.github import GitHubClient
from ema.store import Store
from tests.fakes import FakeFetch, ok, status

BASE = "https://api.github.com/repos/o/r"
NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)


def listed(n, user="alice", utype="User", labels=()):
    return {
        "number": n, "title": f"PR {n}", "created_at": "2026-11-10T00:00:00Z",
        "updated_at": "2026-11-20T00:00:00Z", "merged_at": "2026-11-15T00:00:00Z",
        "user": {"login": user, "type": utype}, "base": {"ref": "main"},
        "labels": [{"name": l} for l in labels],
    }


def pr_routes(n, additions=10, deletions=2, commits=None, reviews=None):
    commits = commits if commits is not None else [
        {"commit": {"author": {"date": "2026-11-12T00:00:00Z"}}},
        {"commit": {"author": {"date": "2026-11-09T12:00:00Z"}}},
    ]
    reviews = reviews if reviews is not None else [
        {"id": n * 10, "user": {"login": "bob"}, "submitted_at": "2026-11-11T00:00:00Z"},
        {"id": n * 10 + 1, "user": {"login": "alice"}, "submitted_at": "2026-11-12T00:00:00Z"},
        {"id": n * 10 + 2, "user": {"login": "carol"}, "submitted_at": None},   # pending
        {"id": n * 10 + 3, "user": None, "submitted_at": "2026-11-12T00:00:00Z"},  # deleted account
    ]
    # most specific routes first: the fake matches by prefix, in order
    return {
        f"{BASE}/pulls/{n}/commits": [ok(commits)],
        f"{BASE}/pulls/{n}/reviews": [ok(reviews)],
        f"{BASE}/pulls/{n}": [ok({"number": n, "additions": additions, "deletions": deletions})],
    }


def setup(pulls, extra=None, releases=None, issues=None):
    routes = {}
    for n in [p["number"] for p in pulls]:
        routes.update(pr_routes(n))
    routes.update(extra or {})
    routes[f"{BASE}/pulls?"] = [ok(pulls)]
    routes[f"{BASE}/releases"] = [ok(releases or [])]
    routes[f"{BASE}/issues?per_page=100&state=all&labels=bug"] = [ok((issues or []))]
    routes[f"{BASE}/issues?per_page=100&state=all&labels=incident"] = [ok([])]
    f = FakeFetch(routes)
    return GitHubClient(fetch=f, sleep=lambda s: None), f


def test_windows_cover_window_and_the_one_before():
    start, end, earlier = windows(30, NOW)
    assert (start, end, earlier) == ("2026-10-31T00:00:00Z", "2026-11-30T00:00:00Z", "2026-10-01T00:00:00Z")


@pytest.mark.parametrize("days", [0, 366])
def test_windows_reject_bad_days(days):
    with pytest.raises(ValueError):
        windows(days, NOW)


def test_first_run_stores_computed_fields_and_filters_reviews():
    client, _ = setup([listed(1, labels=["hotfix"]), listed(2, user="dependabot[bot]", utype="Bot")],
                      releases=[{"id": 9, "tag_name": "v1", "published_at": "2026-11-14T00:00:00Z"}],
                      issues=[{"number": 5, "created_at": "2026-11-02T00:00:00Z", "closed_at": None, "labels": [{"name": "bug"}]}])
    with Store() as s:
        summary = collect("o/r", 30, client, s, now=NOW)
        pulls = s.pulls_merged_between("2026-10-01T00:00:00Z", "2026-12-01T00:00:00Z")
        assert [p["number"] for p in pulls] == [1, 2]
        p1, p2 = pulls
        assert p1["first_commit_at"] == "2026-11-09T12:00:00Z"   # earliest commit, not the first listed
        assert (p1["additions"], p1["deletions"]) == (10, 2)
        assert p1["labels"] == ["hotfix"] and p1["base_branch"] == "main"
        assert p2["is_bot"] is True and p1["is_bot"] is False
        reviews = s.reviews_for(1)
        assert [r["reviewer"] for r in reviews] == ["bob", "alice"]   # pending and deleted skipped
        assert [r["author_is_reviewer"] for r in reviews] == [0, 1]
        assert summary.prs_fetched == 2 and summary.prs_cached == 0
        assert summary.releases == 1 and summary.issues == 1
        assert s.counts()["fetch_log"] == 3


def test_rerun_uses_cache_and_makes_no_detail_requests():
    pulls = [listed(1), listed(2)]
    client, f = setup(pulls)
    with Store() as s:
        collect("o/r", 30, client, s, now=NOW)
        client2, f2 = setup(pulls)
        summary = collect("o/r", 30, client2, s, now=NOW)
        assert summary.prs_fetched == 0 and summary.prs_cached == 2
        assert not any("/commits" in url or "/reviews" in url for url, _ in f2.calls)


def test_rate_limit_keeps_progress_and_logs_stop():
    pulls = [listed(1), listed(2)]
    client, f = setup(pulls)
    limited = status(403, "API rate limit exceeded", **{"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1795000000"})
    f.routes[f"{BASE}/pulls/2/commits"] = [limited]
    with Store() as s:
        with pytest.raises(RateLimitError):
            collect("o/r", 30, client, s, now=NOW)
        assert s.has_pull_details(1) and not s.has_pull_details(2)
        log = s.db.execute("SELECT status FROM fetch_log ORDER BY id DESC").fetchone()
        assert log["status"] == "stopped"


def test_run_fetch_prints_summary_and_returns_zero():
    client, _ = setup([listed(1)])
    lines = []
    with Store() as s:
        code = run_fetch("o/r", 30, client, s, out=lines.append)
    assert code == 0
    assert "Cache filled for o/r" in lines[-1]
    assert "Merged pull requests: 1" in lines[-1]


def test_run_fetch_explains_rate_limit_and_returns_3():
    client, f = setup([listed(1)])
    f.routes[f"{BASE}/pulls/1/commits"] = [status(403, "rate limit", **{"X-RateLimit-Remaining": "0"})]
    lines = []
    with Store() as s:
        code = run_fetch("o/r", 30, client, s, out=lines.append)
    assert code == 3
    assert any("Run the same command again" in l for l in lines)



def test_other_github_errors_are_logged_and_progress_kept():
    client, f = setup([listed(1), listed(2)])
    f.routes[f"{BASE}/pulls/2/commits"] = [status(500)]
    with Store() as s:
        with pytest.raises(GitHubError):
            collect("o/r", 30, client, s, now=NOW)
        assert s.has_pull_details(1) and not s.has_pull_details(2)
        row = s.db.execute("SELECT status FROM fetch_log ORDER BY id DESC").fetchone()
        assert row["status"] == "failed"