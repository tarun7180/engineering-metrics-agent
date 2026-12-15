import json

import pytest

from ema.errors import LLMError
from ema.llm import LLMClient, llm_from_env
from ema.metrics import compute_all, window_facts
from ema.narrative import generate_narrative
from ema.report import write_report
from ema.summary import build_summary

from tests.test_metrics import NOW, store  # noqa: F401
from tests.test_verify import GOOD

NAMES = frozenset({"alice", "bob", "carol", "dave", "dependabot"})


class FakeLLM:
    model = "fake-model"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []

    def complete(self, system, user):
        self.prompts.append((system, user))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


@pytest.fixture
def summary(store):
    return build_summary(compute_all(store, 30, NOW, min_n=3), window_facts(store, 30, NOW), 30)


def test_first_good_answer_is_used(summary):
    llm = FakeLLM(GOOD)
    r = generate_narrative(summary, llm, NAMES)
    assert r.text == GOOD and r.attempts == 1 and len(llm.prompts) == 1


def test_model_sees_only_the_summary(summary):
    llm = FakeLLM(GOOD)
    generate_narrative(summary, llm, NAMES)
    system, user = llm.prompts[0]
    blob = (system + user).lower()
    for word in ("alice", "bob", "carol", "dave", "dependabot", "hotfix: crash", "pr 1"):
        assert word not in blob


def test_retry_after_failed_check_includes_the_problems(summary):
    llm = FakeLLM(GOOD.replace("36.0", "99.0"), GOOD)
    r = generate_narrative(summary, llm, NAMES)
    assert r.text == GOOD and r.attempts == 2
    assert "99" in llm.prompts[1][1] and "failed these checks" in llm.prompts[1][1]


def test_withheld_after_two_failures(summary):
    bad = GOOD.replace("36.0", "99.0")
    r = generate_narrative(summary, FakeLLM(bad, bad), NAMES)
    assert r.text is None and r.attempts == 2 and r.problems


def test_llm_error_is_reported_not_raised(summary):
    r = generate_narrative(summary, FakeLLM(LLMError("could not reach the service")), NAMES)
    assert r.text is None and "could not reach" in r.error


# ---- report integration ----------------------------------------------------
def make(store, tmp_path, llm, narrative=True):
    return write_report("o/r", 30, store, min_n=3, now=NOW, out_dir=tmp_path, llm=llm, narrative=narrative)


def test_report_with_verified_narrative(store, tmp_path):
    md, js, outcome = make(store, tmp_path, FakeLLM(GOOD))
    text = md.read_text(encoding="utf-8")
    assert outcome.status == "written" and GOOD in text and "Written by fake-model" in text
    assert json.loads(js.read_text(encoding="utf-8"))["narrative"]["status"] == "written"


def test_report_shows_withheld_reason(store, tmp_path):
    bad = GOOD.replace("36.0", "99.0")
    md, js, outcome = make(store, tmp_path, FakeLLM(bad, bad))
    text = md.read_text(encoding="utf-8")
    assert outcome.status == "withheld" and "Withheld" in text and "V1" in text and bad not in text
    saved = json.loads(js.read_text(encoding="utf-8"))["narrative"]
    assert saved["problems"] and saved["rejected_draft"] == bad
    assert bad not in text

def test_report_without_llm_or_when_disabled(store, tmp_path):
    _, _, none = make(store, tmp_path, None)
    assert none.status == "off" and "LLM_API_KEY" in none.short
    _, _, off = make(store, tmp_path, FakeLLM(GOOD), narrative=False)
    assert off.status == "off" and "off" in off.short


def test_report_when_model_unreachable_still_writes_numbers(store, tmp_path):
    md, _, outcome = make(store, tmp_path, FakeLLM(LLMError("could not reach the service")))
    text = md.read_text(encoding="utf-8")
    assert outcome.status == "unavailable" and "| M2 |" in text and "Not generated" in text


# ---- LLM client ------------------------------------------------------------
def client(status, body):
    calls = []

    def post(url, headers, data, timeout):
        calls.append((url, headers, json.loads(data)))
        return status, body

    return LLMClient(api_key="k", model="m", base_url="https://x/v1/", post=post, sleep=lambda s: None), calls

def test_llm_success_and_request_shape():
    c, calls = client(200, json.dumps({"choices": [{"message": {"content": " hello "}}]}))
    assert c.complete("sys", "usr") == "hello"
    url, headers, body = calls[0]
    assert url == "https://x/v1/chat/completions" and headers["Authorization"] == "Bearer k"
    assert body["model"] == "m" and body["temperature"] == 0 and body["messages"][1]["content"] == "usr"


@pytest.mark.parametrize("code,text", [(401, "API key"), (429, "rate limiting"), (500, "HTTP 500")])
def test_llm_http_errors(code, text):
    c, _ = client(code, "")
    with pytest.raises(LLMError, match=text):
        c.complete("s", "u")


def test_llm_bad_format_and_empty():
    for body in ("not json", json.dumps({"choices": []}),
                 json.dumps({"choices": [{"message": {"content": "  "}}]})):
        c, _ = client(200, body)
        with pytest.raises(LLMError):
            c.complete("s", "u")


def test_llm_from_env(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert llm_from_env() is None
    monkeypatch.setenv("LLM_API_KEY", "abc")
    monkeypatch.setenv("LLM_MODEL", "")
    monkeypatch.setenv("LLM_TIMEOUT", "oops")
    c = llm_from_env()
    assert c.api_key == "abc" and c.model and c.timeout == 120


# ---- retries ----------------------------------------------------------------
OK_BODY = json.dumps({"choices": [{"message": {"content": "fine"}}]})


def flaky(results):
    """A post() that returns or raises the given items in order, and a list of recorded sleeps."""
    items, sleeps = list(results), []

    def post(url, headers, data, timeout):
        r = items.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    return LLMClient(api_key="k", post=post, sleep=sleeps.append), sleeps


def test_llm_retries_timeouts_then_succeeds():
    c, sleeps = flaky([LLMError("timed out"), (503, ""), (200, OK_BODY)])
    assert c.complete("s", "u") == "fine"
    assert sleeps == [2, 6]


def test_llm_gives_up_after_three_tries():
    c, sleeps = flaky([LLMError("timed out")] * 3)
    with pytest.raises(LLMError, match="gave up after 3 tries"):
        c.complete("s", "u")
    assert sleeps == [2, 6]


def test_llm_does_not_retry_a_rejected_key():
    c, sleeps = flaky([(401, "")])
    with pytest.raises(LLMError, match="API key"):
        c.complete("s", "u")
    assert sleeps == []