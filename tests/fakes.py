"""A scripted stand-in for the network, so tests never go online."""
from __future__ import annotations

import json


class FakeFetch:
    """Maps a URL to a list of responses served in order. Records every call."""

    def __init__(self, routes: dict):
        self.routes = {k: list(v) for k, v in routes.items()}
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url: str, headers: dict):
        self.calls.append((url, headers))
        for key, responses in self.routes.items():
            if url == key or url.startswith(key):
                if not responses:
                    raise AssertionError(f"no more responses for {key}")
                r = responses.pop(0) if len(responses) > 1 else responses[0]
                if isinstance(r, Exception):
                    raise r
                return r
        raise AssertionError(f"unexpected URL {url}")


def ok(data, link: str | None = None, **headers):
    h = {k.lower(): v for k, v in headers.items()}
    if link:
        h["link"] = f'<{link}>; rel="next"'
    return 200, h, json.dumps(data).encode()


def status(code: int, body: str = "", **headers):
    return code, {k.lower(): v for k, v in headers.items()}, body.encode()