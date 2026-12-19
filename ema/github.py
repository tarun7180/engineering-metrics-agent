"""Read-only GitHub REST client: pagination, retries, clear rate-limit stop.

Uses only the standard library. The network call is injectable (`fetch`) so tests
never touch the network.
"""
from __future__ import annotations

import http.client
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterator

from .errors import GitHubError, NotFoundError, RateLimitError

API = "https://api.github.com"
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
NEXT_RE = re.compile(r'<([^>]+)>;\s*rel="next"')

# fetch(url, headers) -> (status, lowercase-headers, body bytes)
Fetch = Callable[[str, dict], "tuple[int, dict, bytes]"]


def urllib_fetch(url: str, headers: dict) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def _iso_from_epoch(value: str) -> str:
    return datetime.fromtimestamp(int(value), tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def check_repo(repo: str) -> str:
    if not REPO_RE.match(repo or ""):
        raise GitHubError(f"'{repo}' is not a repository name. Use the form owner/name.")
    return repo


class GitHubClient:
    def __init__(
        self,
        token: str | None = None,
        fetch: Fetch = urllib_fetch,
        base_url: str = API,
        per_page: int = 100,
        sleep: Callable[[float], None] = time.sleep,
        retries: int = 2,
    ):
        self.token = token
        self._fetch = fetch
        self.base_url = base_url.rstrip("/")
        self.per_page = per_page
        self._sleep = sleep
        self.retries = retries
        self.requests_made = 0

    # ---- low level -------------------------------------------------------
    def _headers(self) -> dict:
        h = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "engineering-metrics-agent",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def _rate_limited(self, status: int, headers: dict, body: bytes) -> RateLimitError | None:
        if status not in (403, 429):
            return None
        remaining = headers.get("x-ratelimit-remaining")
        retry_after = headers.get("retry-after")
        text = body[:300].decode("utf-8", "replace").lower()
        if remaining == "0" or retry_after or status == 429 or "rate limit" in text:
            if headers.get("x-ratelimit-reset"):
                reset = _iso_from_epoch(headers["x-ratelimit-reset"])
            elif retry_after:
                when = datetime.now(timezone.utc) + timedelta(seconds=int(retry_after))
                reset = when.strftime("%Y-%m-%d %H:%M UTC")
            else:
                reset = None
            hint = "" if self.token else " Add a free GITHUB_TOKEN to .env for a much higher limit."
            when = f" It resets at {reset}." if reset else ""
            return RateLimitError(f"GitHub rate limit reached.{when}{hint}", reset)
        return None

    def get(self, url: str) -> tuple[object, dict]:
        """GET one URL and return (parsed JSON, headers)."""
        if url.startswith("/"):
            url = self.base_url + url
        last_error = ""
        for attempt in range(self.retries + 1):
            self.requests_made += 1
            try:
                status, headers, body = self._fetch(url, self._headers())
            except (OSError, http.client.HTTPException) as e:   # includes a download cut off half way
                last_error = f"network error: could not reach GitHub (check your internet connection, VPN or proxy): {e}"
                if attempt < self.retries:
                    self._sleep(2 ** attempt)
                    continue
                raise GitHubError(last_error) from e
            if status == 200:
                return json.loads(body), headers
            limited = self._rate_limited(status, headers, body)
            if limited:
                raise limited
            if status == 404:
                who = "" if self.token else " (or it is private and no GITHUB_TOKEN is set)"
                raise NotFoundError(f"Not found: {url}{who}")
            if status >= 500 and attempt < self.retries:
                self._sleep(2 ** attempt)
                continue
            raise GitHubError(f"GitHub returned HTTP {status} for {url}: {body[:200].decode('utf-8', 'replace')}")
        raise GitHubError(last_error or "request failed")

    def paginate(self, path: str, params: dict | None = None) -> Iterator[dict]:
        """Yield every item across pages, following the Link header."""
        query = {"per_page": self.per_page, **(params or {})}
        url = f"{self.base_url}{path}?" + "&".join(f"{k}={v}" for k, v in query.items())
        while url:
            data, headers = self.get(url)
            if not isinstance(data, list):
                raise GitHubError(f"Expected a list from {url}")
            yield from data
            match = NEXT_RE.search(headers.get("link", ""))
            url = match.group(1) if match else ""

    # ---- endpoints -------------------------------------------------------
    def rate_limit(self) -> dict:
        data, _ = self.get("/rate_limit")
        return data["resources"]["core"]  # type: ignore[index]

    def merged_pulls(self, repo: str, since: str) -> Iterator[dict]:
        """Merged pull requests with merged_at >= since (ISO UTC, e.g. 2026-08-01T00:00:00Z)."""
        check_repo(repo)
        params = {"state": "closed", "sort": "updated", "direction": "desc"}
        for pr in self.paginate(f"/repos/{repo}/pulls", params):
            if pr["updated_at"] < since:
                return  # sorted by update time, so everything after is older
            if pr.get("merged_at") and pr["merged_at"] >= since:
                yield pr

    def pull(self, repo: str, number: int) -> dict:
        data, _ = self.get(f"/repos/{check_repo(repo)}/pulls/{number}")
        return data  # type: ignore[return-value]

    def reviews(self, repo: str, number: int) -> list[dict]:
        return list(self.paginate(f"/repos/{check_repo(repo)}/pulls/{number}/reviews"))

    def pull_commits(self, repo: str, number: int) -> list[dict]:
        return list(self.paginate(f"/repos/{check_repo(repo)}/pulls/{number}/commits"))

    def releases(self, repo: str, since: str) -> Iterator[dict]:
        """Published (non-draft) releases with published_at >= since, newest first."""
        for rel in self.paginate(f"/repos/{check_repo(repo)}/releases"):
            published = rel.get("published_at")
            if not published:
                continue  # draft
            if published < since:
                return
            yield rel

    def issues(self, repo: str, labels: list[str], since: str) -> list[dict]:
        """Issues (not pull requests) carrying any of the labels, updated since `since`.

        GitHub treats a comma list as AND, so each label is queried on its own and merged.
        """
        check_repo(repo)
        found: dict[int, dict] = {}
        for label in labels:
            params = {"state": "all", "labels": label.replace(" ", "%20"), "since": since}
            for item in self.paginate(f"/repos/{repo}/issues", params):
                if "pull_request" in item:
                    continue
                found[item["number"]] = item
        return sorted(found.values(), key=lambda i: i["number"])