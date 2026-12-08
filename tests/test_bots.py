from ema.metrics import compute_all, window_facts

from tests.test_metrics import NOW, add_review, store  # noqa: F401


def test_bot_reviewers_do_not_count_as_outside_review(store):
    before = {m.id: (m.value, m.n) for m in compute_all(store, 30, NOW, min_n=1)}
    facts_before = window_facts(store, 30, NOW)["human_prs_without_outside_review"]
    add_review(store, 90, 3, "2026-11-10T01:00:00Z", "review-bot[bot]")   # p3 had only a self-review
    add_review(store, 91, 1, "2026-11-03T01:00:00Z", "review-bot[bot]")   # earlier than bob on p1
    after = {m.id: (m.value, m.n) for m in compute_all(store, 30, NOW, min_n=1)}
    assert after["S2"] == before["S2"] and after["S4"] == before["S4"]
    assert window_facts(store, 30, NOW)["human_prs_without_outside_review"] == facts_before == 1