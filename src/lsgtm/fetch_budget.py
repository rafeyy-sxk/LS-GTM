from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Callable
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from lsgtm.db import DatabaseTarget, database
from lsgtm.http_guard import UnsafeURLError, assert_public_http_url

FetchFn = Callable[[str, int], tuple[int, str]]

DEFAULT_TTL_HOURS = 24
HOST_GAP_SECONDS = 0.4


class FetchBudget:
    """Per-lead fetch cap with cache and a light per-host pause."""

    def __init__(
        self,
        db_target: DatabaseTarget,
        *,
        limit: int = 10,
        fetch: FetchFn | None = None,
        ttl_hours: int = DEFAULT_TTL_HOURS,
    ) -> None:
        self.db_target = db_target
        self.limit = limit
        self.used = 0
        self.fetch = fetch or default_fetch
        self.ttl_hours = ttl_hours
        self._last_host: dict[str, float] = {}

    def get(self, url: str, *, timeout: int = 8) -> tuple[int, str]:
        cached = self._cached(url)
        if cached is not None:
            return cached
        if self.used >= self.limit:
            return 429, ""
        host = (urlsplit(url).hostname or "").lower()
        last = self._last_host.get(host, 0.0)
        wait = HOST_GAP_SECONDS - (time.monotonic() - last)
        if wait > 0 and self.fetch is default_fetch:
            time.sleep(wait)
        try:
            status, body = self.fetch(url, timeout)
        except (UnsafeURLError, OSError, TimeoutError, ValueError):
            status, body = 599, ""
        self.used += 1
        self._last_host[host] = time.monotonic()
        self._store(url, status, body)
        return status, body

    def _cached(self, url: str) -> tuple[int, str] | None:
        with database(self.db_target) as connection:
            row = connection.execute(
                "SELECT status, body, fetched_at FROM fetch_cache WHERE url = ?",
                (url,),
            ).fetchone()
        if row is None:
            return None
        try:
            stamp = datetime.fromisoformat(str(row["fetched_at"]).replace("Z", "+00:00"))
        except ValueError:
            return None
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - stamp > timedelta(hours=self.ttl_hours):
            return None
        return int(row["status"]), str(row["body"])

    def _store(self, url: str, status: int, body: str) -> None:
        with database(self.db_target) as connection:
            connection.execute(
                """INSERT INTO fetch_cache (url, status, body, fetched_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(url) DO UPDATE SET
                     status = excluded.status,
                     body = excluded.body,
                     fetched_at = excluded.fetched_at""",
                (url, status, body[:200_000], datetime.now(timezone.utc).isoformat()),
            )


def default_fetch(url: str, timeout: int) -> tuple[int, str]:
    safe = assert_public_http_url(url)
    request = Request(
        safe,
        headers={
            "User-Agent": "LS-GTM/0.4 (public research; +https://github.com/rafeyy-sxk/LS-GTM)",
            "Accept": "application/json,text/html,application/rss+xml,text/xml;q=0.9,*/*;q=0.8",
        },
    )
    with urlopen(request, timeout=timeout) as response:
        return int(response.status), response.read(200_000).decode("utf-8", errors="replace")


def parse_json(body: str) -> object:
    try:
        return json.loads(body or "null")
    except json.JSONDecodeError:
        return None
