import json

from ema.metrics import Metric
from ema.report import write_report

from tests.test_metrics import NOW, store  # noqa: F401  (reuse the hand-computed fixture)


def make(store, tmp_path, min_n=1):
    return write_report("o/r", 30, store, min_n=min_n, now=NOW, out_dir=tmp_path)[:2]


def test_report_has_sections_and_rows(store, tmp_path):
    md, js = make(store, tmp_path)
    text = md.read_text(encoding="utf-8")
    assert md.name == "o__r-2026-11-30.md" and js.exists()
    for heading in ("## The data behind the numbers", "## Metrics", "## Narrative", "## How this was measured"):
        assert heading in text
    assert "| M2 | Lead time for changes | 36" in text
    assert "| S1 | Pull request size | 40" in text


def test_report_facts(store, tmp_path):
    text = make(store, tmp_path)[0].read_text(encoding="utf-8")
    assert "4 merged pull requests by people" in text
    assert "1 more by bots" in text
    assert "1 of 4 (25%) had no review by someone other than the author" in text
    assert "2 releases were published" in text


def test_no_logins_in_markdown_or_json(store, tmp_path):
    md, js = make(store, tmp_path)
    blob = (md.read_text(encoding="utf-8") + js.read_text(encoding="utf-8")).lower()
    for login in ("alice", "bob", "carol", "dave", "dependabot"):
        assert login not in blob


def test_insufficient_data_shown(store, tmp_path):
    md, js = make(store, tmp_path, min_n=10)
    assert "insufficient data" in md.read_text(encoding="utf-8")
    data = json.loads(js.read_text(encoding="utf-8"))
    assert all(m["insufficient"] for m in data["metrics"])
    assert data["repo"] == "o/r"


def test_change_label_uses_points_for_percent():
    m = Metric(id="S4", name="x", unit="%", value=80, n=10, previous=50, previous_n=10, min_n=10, note="")
    assert m.change_label == "+30 pts"
    r = Metric(id="S1", name="x", unit="lines", value=60, n=10, previous=100, previous_n=10, min_n=10, note="")
    assert r.change_label == "-40%"

def test_freshness_unknown_without_fetch_log(store, tmp_path):
    text = make(store, tmp_path)[0].read_text(encoding="utf-8")
    assert "Data freshness unknown" in text


def test_stale_cache_warns(store, tmp_path):
    store.db.execute("INSERT INTO fetch_log (endpoint, fetched_at, status, note) "
                     "VALUES ('issues', '2026-11-27T10:00:00Z', 'ok', '')")
    store.db.commit()
    text = make(store, tmp_path)[0].read_text(encoding="utf-8")
    assert "fetched from GitHub on 2026-11-27 10:00:00 UTC" in text
    assert "Warning" in text


def test_fresh_cache_has_no_warning(store, tmp_path):
    store.db.execute("INSERT INTO fetch_log (endpoint, fetched_at, status, note) "
                     "VALUES ('issues', '2026-11-30T00:00:00Z', 'ok', '')")
    store.db.commit()
    assert "Warning" not in make(store, tmp_path)[0].read_text(encoding="utf-8")