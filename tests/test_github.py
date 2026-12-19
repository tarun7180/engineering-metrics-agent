import pytest

from ema.errors import GitHubError, NotFoundError, RateLimitError
from ema.github import GitHubClient
from tests.fakes import FakeFetch, ok, status

BASE = "https://api.github.com"


def client(routes, token=None):
    f = FakeFetch(routes)
    return GitHubClient(token=token, fetch=f, sleep=lambda s: None), f


def pr(n, updated, merged):
    return {"number": n, "updated_at": updated, "merged_at": merged}


def test_token_header_only_when_given():
    c, f = client({f"{BASE}/x": [ok([])]})
    c.get(f"{BASE}/x")
    assert "Authorization" not in f.calls[0][1]
    c, f = client({f"{BASE}/x": [ok([])]}, token="abc")
    c.get(f"{BASE}/x")
    assert f.calls[0][1]["Authorization"] == "Bearer abc"


def test_paginate_follows_link_header():
    page2 = f"{BASE}/repos/o/r/things?page=2"
    c, f = client({
        f"{BASE}/repos/o/r/things?per_page=100": [ok([{"a": 1}], link=page2)],
        page2: [ok([{"a": 2}])],
    })
    assert [i["a"] for i in c.paginate("/repos/o/r/things")] == [1, 2]
    assert len(f.calls) == 2


def test_merged_pulls_stops_at_since_and_skips_unmerged():
    items = [
        pr(5, "2026-11-10T00:00:00Z", "2026-11-09T00:00:00Z"),
        pr(4, "2026-11-08T00:00:00Z", None),  # closed, not merged
        pr(3, "2026-10-01T00:00:00Z", "2026-09-30T00:00:00Z"),  # older than since -> stop
        pr(2, "2026-09-01T00:00:00Z", "2026-08-30T00:00:00Z"),
    ]
    c, f = client({f"{BASE}/repos/o/r/pulls": [ok(items)]})
    got = [p["number"] for p in c.merged_pulls("o/r", "2026-11-01T00:00:00Z")]
    assert got == [5]
    assert len(f.calls) == 1  # did not read further pages


def test_merged_pulls_keeps_pr_updated_late_but_merged_before_since_out():
    items = [pr(7, "2026-11-10T00:00:00Z", "2026-10-15T00:00:00Z")]
    c, _ = client({f"{BASE}/repos/o/r/pulls": [ok(items)]})
    assert list(c.merged_pulls("o/r", "2026-11-01T00:00:00Z")) == []


def test_not_found_message_mentions_token_when_none():
    c, _ = client({f"{BASE}/repos/o/r/pulls/1": [status(404)]})
    with pytest.raises(NotFoundError) as e:
        c.pull("o/r", 1)
    assert "private" in str(e.value)


def test_rate_limit_error_has_reset_time_and_token_hint():
    resp = status(403, "API rate limit exceeded", **{"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1795000000"})
    c, _ = client({f"{BASE}/repos/o/r/pulls/1": [resp]})
    with pytest.raises(RateLimitError) as e:
        c.pull("o/r", 1)
    assert e.value.reset_at and "UTC" in e.value.reset_at
    assert "GITHUB_TOKEN" in str(e.value)


def test_plain_403_is_not_reported_as_rate_limit():
    c, _ = client({f"{BASE}/repos/o/r/pulls/1": [status(403, "Resource not accessible")]})
    with pytest.raises(GitHubError) as e:
        c.pull("o/r", 1)
    assert not isinstance(e.value, RateLimitError)


def test_retries_on_503_then_succeeds():
    c, f = client({f"{BASE}/repos/o/r/pulls/1": [status(503), ok({"number": 1})]})
    assert c.pull("o/r", 1)["number"] == 1
    assert len(f.calls) == 2


def test_network_error_retried_then_raised():
    c, f = client({f"{BASE}/repos/o/r/pulls/1": [OSError("boom")]})
    with pytest.raises(GitHubError) as e:
        c.pull("o/r", 1)
    assert "network error" in str(e.value)
    assert len(f.calls) == 3  # first try plus two retries


def test_download_cut_off_half_way_is_retried():
    import http.client
    cut = http.client.IncompleteRead(b"abc", 100)
    c, f = client({f"{BASE}/repos/o/r/pulls/1": [cut, ok({"number": 1})]})
    assert c.pull("o/r", 1) == {"number": 1}
    assert len(f.calls) == 2

def test_bad_repo_name_rejected_before_any_call():
    c, f = client({})
    with pytest.raises(GitHubError):
        c.pull("not a repo", 1)
    assert f.calls == []


def test_releases_skip_drafts_and_stop_at_since():
    items = [
        {"tag_name": "v3", "published_at": "2026-11-10T00:00:00Z"},
        {"tag_name": "draft", "published_at": None},
        {"tag_name": "v2", "published_at": "2026-10-01T00:00:00Z"},
    ]
    c, _ = client({f"{BASE}/repos/o/r/releases": [ok(items)]})
    assert [r["tag_name"] for r in c.releases("o/r", "2026-11-01T00:00:00Z")] == ["v3"]


def test_issues_drop_pull_requests_and_merge_labels():
    bug = [{"number": 1}, {"number": 2, "pull_request": {}}]
    inc = [{"number": 1}, {"number": 3}]
    c, f = client({
        f"{BASE}/repos/o/r/issues?per_page=100&state=all&labels=bug": [ok(bug)],
        f"{BASE}/repos/o/r/issues?per_page=100&state=all&labels=incident": [ok(inc)],
    })
    got = c.issues("o/r", ["bug", "incident"], "2026-11-01T00:00:00Z")
    assert [i["number"] for i in got] == [1, 3]


def test_rate_limit_reads_core_bucket():
    c, _ = client({f"{BASE}/rate_limit": [ok({"resources": {"core": {"limit": 60, "remaining": 59}}})]})
    assert c.rate_limit()["remaining"] == 59