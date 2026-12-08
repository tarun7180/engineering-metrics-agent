"""A minimal client for any OpenAI-compatible chat endpoint (Gemini's compatible endpoint by default).

Standard library only. The network call is injectable so tests never go online.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable

from .errors import LLMError

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_MODEL = "gemini-flash-lite-latest"


def _http_post(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, str]:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise LLMError(f"could not reach the language model service ({e})") from e


@dataclass
class LLMClient:
    api_key: str
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_BASE_URL
    timeout: float = 90
    post: Callable[[str, dict, bytes, float], tuple[int, str]] = _http_post

    def complete(self, system: str, user: str) -> str:
        url = self.base_url.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
        body = json.dumps({
            "model": self.model,
            "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }).encode("utf-8")
        status, text = self.post(url, headers, body, self.timeout)
        if status in (401, 403):
            raise LLMError("the language model service rejected the API key (check LLM_API_KEY)")
        if status == 429:
            raise LLMError("the language model service is rate limiting requests; try again later")
        if status != 200:
            raise LLMError(f"the language model service returned HTTP {status}")
        try:
            content = json.loads(text)["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise LLMError("the language model service gave an answer in an unexpected format") from e
        if not isinstance(content, str) or not content.strip():
            raise LLMError("the language model service gave an empty answer")
        return content.strip()


def llm_from_env() -> LLMClient | None:
    """Build a client from LLM_* settings, or None when no API key is set."""
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not key:
        return None
    try:
        timeout = float(os.environ.get("LLM_TIMEOUT", "90"))
    except ValueError:
        timeout = 90
    return LLMClient(
        api_key=key,
        model=os.environ.get("LLM_MODEL", "").strip() or DEFAULT_MODEL,
        base_url=os.environ.get("LLM_BASE_URL", "").strip() or DEFAULT_BASE_URL,
        timeout=timeout,
    )