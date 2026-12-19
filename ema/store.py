"""SQLite cache. One file per repository. Raw data only; metrics are computed elsewhere.

Reviewer and author logins are stored only so review concentration can be computed.
They are never printed or sent to a model.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS pull_requests (
    number INTEGER PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    first_commit_at TEXT,
    merged_at TEXT NOT NULL,
    additions INTEGER NOT NULL DEFAULT 0,
    deletions INTEGER NOT NULL DEFAULT 0,
    is_bot INTEGER NOT NULL DEFAULT 0,
    author TEXT NOT NULL DEFAULT '',
    base_branch TEXT NOT NULL DEFAULT '',
    labels TEXT NOT NULL DEFAULT '[]',
    details_fetched INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_pr_merged ON pull_requests(merged_at);

CREATE TABLE IF NOT EXISTS reviews (
    review_id INTEGER PRIMARY KEY,
    pr_number INTEGER NOT NULL,
    submitted_at TEXT,
    reviewer TEXT NOT NULL DEFAULT '',
    author_is_reviewer INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_review_pr ON reviews(pr_number);

CREATE TABLE IF NOT EXISTS releases (
    release_id INTEGER PRIMARY KEY,
    tag TEXT NOT NULL,
    published_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS issues (
    number INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    closed_at TEXT,
    labels TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS fetch_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    endpoint TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    status TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
"""


def cache_path(repo: str, root: str | Path = ".cache") -> Path:
    return Path(root) / (repo.replace("/", "__") + ".sqlite")


class Store:
    def __init__(self, path: str | Path = ":memory:"):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ---- writes (all idempotent: INSERT OR REPLACE) ----------------------
    def upsert_pull(self, row: dict) -> None:
        self.db.execute(
            """INSERT OR REPLACE INTO pull_requests
               (number, title, created_at, first_commit_at, merged_at, additions, deletions,
                is_bot, author, base_branch, labels, details_fetched)
               VALUES (:number, :title, :created_at, :first_commit_at, :merged_at, :additions,
                       :deletions, :is_bot, :author, :base_branch, :labels, :details_fetched)""",
            {
                "title": "", "first_commit_at": None, "additions": 0, "deletions": 0,
                "is_bot": 0, "author": "", "base_branch": "", "details_fetched": 0,
                **row,
                "labels": json.dumps(row.get("labels", [])),
            },
        )
        self.db.commit()

    def upsert_review(self, row: dict) -> None:
        self.db.execute(
            """INSERT OR REPLACE INTO reviews
               (review_id, pr_number, submitted_at, reviewer, author_is_reviewer)
               VALUES (:review_id, :pr_number, :submitted_at, :reviewer, :author_is_reviewer)""",
            {"submitted_at": None, "reviewer": "", "author_is_reviewer": 0, **row},
        )
        self.db.commit()

    def upsert_release(self, row: dict) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO releases (release_id, tag, published_at) "
            "VALUES (:release_id, :tag, :published_at)",
            row,
        )
        self.db.commit()

    def upsert_issue(self, row: dict) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO issues (number, created_at, closed_at, labels) "
            "VALUES (:number, :created_at, :closed_at, :labels)",
            {"closed_at": None, **row, "labels": json.dumps(row.get("labels", []))},
        )
        self.db.commit()

    def log_fetch(self, endpoint: str, status: str, note: str = "") -> None:
        self.db.execute(
            "INSERT INTO fetch_log (endpoint, fetched_at, status, note) VALUES (?, ?, ?, ?)",
            (endpoint, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), status, note),
        )
        self.db.commit()

    def last_fetch(self) -> str | None:
        """When the last complete fetch finished (the issues step is the last one), or None."""
        row = self.db.execute(
            "SELECT MAX(fetched_at) FROM fetch_log WHERE endpoint = 'issues' AND status = 'ok'"
        ).fetchone()
        return row[0] if row and row[0] else None
    
    # ---- reads -----------------------------------------------------------

    def all_logins(self) -> set[str]:
        """Every author and reviewer account name in the cache (used only to block names in text)."""
        rows = self.db.execute(
            "SELECT author AS n FROM pull_requests UNION SELECT reviewer FROM reviews"
        ).fetchall()
        names = set()
        for (n,) in rows:
            if n and len(n) >= 3:
                names.add(n.lower())
                if n.lower().endswith("[bot]"):
                    names.add(n.lower()[:-5])
        return {n for n in names if len(n) >= 3}

    def get_pull(self, number: int) -> dict | None:
        row = self.db.execute("SELECT * FROM pull_requests WHERE number = ?", (number,)).fetchone()
        return self._pull(row) if row else None
    
    def has_pull_details(self, number: int) -> bool:
        row = self.db.execute(
            "SELECT details_fetched FROM pull_requests WHERE number = ?", (number,)
        ).fetchone()
        return bool(row and row["details_fetched"])

    def pulls_merged_between(self, start: str, end: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT * FROM pull_requests WHERE merged_at >= ? AND merged_at < ? ORDER BY merged_at",
            (start, end),
        ).fetchall()
        return [self._pull(r) for r in rows]

    def reviews_for(self, pr_number: int) -> list[dict]:
        rows = self.db.execute(
            "SELECT * FROM reviews WHERE pr_number = ? ORDER BY submitted_at", (pr_number,)
        ).fetchall()
        return [dict(r) for r in rows]

    def releases_between(self, start: str, end: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT * FROM releases WHERE published_at >= ? AND published_at < ? ORDER BY published_at",
            (start, end),
        ).fetchall()
        return [dict(r) for r in rows]

    def issues_created_between(self, start: str, end: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT * FROM issues WHERE created_at >= ? AND created_at < ? ORDER BY number",
            (start, end),
        ).fetchall()
        return [{**dict(r), "labels": json.loads(r["labels"])} for r in rows]

    def counts(self) -> dict:
        return {
            t: self.db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("pull_requests", "reviews", "releases", "issues", "fetch_log")
        }

    @staticmethod
    def _pull(row: sqlite3.Row) -> dict:
        d = dict(row)
        d["labels"] = json.loads(d["labels"])
        d["is_bot"] = bool(d["is_bot"])
        return d