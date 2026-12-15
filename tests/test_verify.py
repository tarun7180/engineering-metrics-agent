"""The checker is tested against a summary built from the hand-computed fixture (min_n=3)."""
import pytest

from ema.metrics import compute_all, window_facts
from ema.summary import build_summary
from ema.verify import verify

from tests.test_metrics import NOW, store  # noqa: F401

GOOD = """- 4 merged pull requests by people were included and 1 by a bot was left out [data]
- Lead time for changes is 36.0 hours, based on only 4 samples [M2]
- Pull request size is 40 lines, based on only 4 samples [S1]
- Deployment frequency has insufficient data in this window [M1]
- Time to first review is 6.0 hours across 3 samples [S2]
- Throughput is 0.9 per week from 4 samples [S3]
- Review concentration is 75 % from 4 samples [S4]
- Change failure rate and time to restore have insufficient data [M3, M4]"""


@pytest.fixture
def summary(store):
    return build_summary(compute_all(store, 30, NOW, min_n=3), window_facts(store, 30, NOW), 30)


def problems(text, summary, names=frozenset({"alice", "bob", "carol", "dave", "dependabot"})):
    return verify(text, summary, names).problems


def test_summary_has_no_names_or_titles(store, summary):
    text = summary.text.lower()
    for word in ("alice", "bob", "carol", "dave", "dependabot", "hotfix: crash"):
        assert word not in text


def test_summary_marks_thin_and_insufficient(summary):
    assert summary.insufficient == {"M1", "M3", "M4"}
    assert summary.thin["M2"] == 4


def test_good_narrative_passes(summary):
    assert problems(GOOD, summary) == []


def test_v1_invented_number(summary):
    bad = GOOD.replace("36.0 hours", "37.0 hours")
    assert any(p.startswith("V1") and "37" in p for p in problems(bad, summary))


def test_v1_citation_ids_are_not_numbers(summary):
    assert not any(p.startswith("V1") for p in problems(GOOD, summary))


def test_v2_missing_and_unknown_citation(summary):
    bad = GOOD.replace(" [S1]", "").replace("[M2]", "[M9]")
    found = problems(bad, summary)
    assert any(p.startswith("V2") and "no citation" in p for p in found)
    assert any(p.startswith("V2") and "M9" in p for p in found)


@pytest.mark.parametrize("word", ["because", "should", "slow", "good"])
def test_v3_banned_words(summary, word):
    bad = GOOD.replace("is 40 lines", f"is 40 lines, {word}")
    assert any(p.startswith("V3") and word in p for p in problems(bad, summary))


def test_v4_names_and_handles(summary):
    assert any(p.startswith("V4") for p in problems(GOOD.replace("by people", "by bob"), summary))
    assert any(p.startswith("V4") for p in problems(GOOD.replace("by people", "by @someone"), summary))
    assert not any(p.startswith("V4") for p in problems(GOOD.replace("by people", "by bobsled"), summary))


def test_v5_insufficient_must_be_said(summary):
    bad = GOOD.replace("has insufficient data in this window", "is unchanged")
    assert any(p.startswith("V5") and "M1" in p for p in problems(bad, summary))


def test_v5_thin_must_state_sample_size(summary):
    bad = GOOD.replace(", based on only 4 samples [M2]", " [M2]")
    assert any(p.startswith("V5") and "M2" in p for p in problems(bad, summary))


def test_v6_format(summary):
    assert any(p.startswith("V6") for p in problems("Here you go:\n" + GOOD, summary))
    assert any(p.startswith("V6") for p in problems("- Lead time is 36.0 hours with 4 samples [M2]", summary))


def test_v7_every_metric_must_be_covered(summary):
    bad = "\n".join(l for l in GOOD.splitlines() if "[S3]" not in l)
    assert any(p.startswith("V7") and "S3" in p and "S4" not in p for p in problems(bad, summary))


def test_v8_copied_labels_ids_and_long_bullets(summary):
    copied = GOOD.replace("is 40 lines, based on only 4 samples", "is 40 lines (samples n=4; THIN SAMPLE)")
    assert any(p.startswith("V8") and "copy labels" in p for p in problems(copied, summary))
    with_id = GOOD.replace("Pull request size is", "S1 Pull request size is")
    assert any(p.startswith("V8") and "ids may appear only" in p for p in problems(with_id, summary))
    long_ = GOOD.replace("Lead time for changes is 36.0 hours", "Lead time for changes is 36.0 hours " + "and so on " * 30)
    assert any(p.startswith("V8") and "longer than" in p for p in problems(long_, summary))


def test_v6_too_many_bullets(summary):
    many = GOOD + "\n" + "\n".join(f"- Releases published: 12 [data]" for _ in range(10))
    assert any(p.startswith("V6") and "4 to 14" in p for p in problems(many, summary))


def test_v8_one_citation_at_the_end(summary):
    double = GOOD.replace("Lead time for changes is", "Lead time for changes [M2] is")
    assert any(p.startswith("V8") and "exactly one citation" in p for p in problems(double, summary))
    mid = GOOD.replace("Pull request size is 40 lines, based on only 4 samples [S1]", "[S1] Pull request size is 40 lines, based on only 4 samples")
    assert any(p.startswith("V8") and "exactly one citation" in p for p in problems(mid, summary))