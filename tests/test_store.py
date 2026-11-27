from ema.store import Store, cache_path


def pull(n, merged, **kw):
    return {"number": n, "created_at": "2026-11-01T00:00:00Z", "merged_at": merged, **kw}


def test_upsert_is_idempotent_and_updates():
    with Store() as s:
        s.upsert_pull(pull(1, "2026-11-05T00:00:00Z", additions=3))
        s.upsert_pull(pull(1, "2026-11-05T00:00:00Z", additions=9))
        rows = s.pulls_merged_between("2026-11-01T00:00:00Z", "2026-12-01T00:00:00Z")
        assert len(rows) == 1 and rows[0]["additions"] == 9


def test_window_is_start_inclusive_end_exclusive():
    with Store() as s:
        s.upsert_pull(pull(1, "2026-11-01T00:00:00Z"))
        s.upsert_pull(pull(2, "2026-12-01T00:00:00Z"))
        got = s.pulls_merged_between("2026-11-01T00:00:00Z", "2026-12-01T00:00:00Z")
        assert [p["number"] for p in got] == [1]


def test_labels_and_bot_flag_round_trip():
    with Store() as s:
        s.upsert_pull(pull(1, "2026-11-05T00:00:00Z", labels=["bug", "hotfix"], is_bot=1))
        p = s.pulls_merged_between("2026-11-01T00:00:00Z", "2026-12-01T00:00:00Z")[0]
        assert p["labels"] == ["bug", "hotfix"] and p["is_bot"] is True


def test_details_flag_lets_rerun_skip_requests():
    with Store() as s:
        s.upsert_pull(pull(1, "2026-11-05T00:00:00Z"))
        assert not s.has_pull_details(1)
        s.upsert_pull(pull(1, "2026-11-05T00:00:00Z", details_fetched=1))
        assert s.has_pull_details(1)
        assert not s.has_pull_details(99)


def test_reviews_releases_issues_and_counts():
    with Store() as s:
        s.upsert_review({"review_id": 10, "pr_number": 1, "submitted_at": "2026-11-02T00:00:00Z", "reviewer": "x"})
        s.upsert_review({"review_id": 10, "pr_number": 1, "submitted_at": "2026-11-02T00:00:00Z", "reviewer": "x"})
        s.upsert_release({"release_id": 5, "tag": "v1", "published_at": "2026-11-03T00:00:00Z"})
        s.upsert_issue({"number": 7, "created_at": "2026-11-04T00:00:00Z", "labels": ["bug"]})
        s.log_fetch("/pulls", "ok", "3 rows")
        assert len(s.reviews_for(1)) == 1
        assert [r["tag"] for r in s.releases_between("2026-11-01T00:00:00Z", "2026-12-01T00:00:00Z")] == ["v1"]
        assert s.issues_created_between("2026-11-01T00:00:00Z", "2026-12-01T00:00:00Z")[0]["labels"] == ["bug"]
        c = s.counts()
        assert c["reviews"] == 1 and c["fetch_log"] == 1


def test_file_cache_persists(tmp_path):
    p = cache_path("o/r", tmp_path)
    assert p.name == "o__r.sqlite"
    with Store(p) as s:
        s.upsert_pull(pull(1, "2026-11-05T00:00:00Z"))
    with Store(p) as s:
        assert s.counts()["pull_requests"] == 1