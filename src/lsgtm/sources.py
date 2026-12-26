from __future__ import annotations

import csv
import io
import json
import os
import time
from typing import Callable
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lsgtm.db import DatabaseTarget
from lsgtm.signals import record_buying_signal
from lsgtm.upwork import list_upwork_jobs

JSONTransport = Callable[[str, int], tuple[int, dict[str, object]]]
REDDIT_SEARCH_URL = "https://www.reddit.com/search.json"
_LAST_REDDIT_CALL = 0.0


def _reddit_user_agent() -> str:
    return os.environ.get(
        "REDDIT_USER_AGENT",
        "LS-GTM/0.2 by u/lsgtm (read-only buying-signal research)",
    )


def _default_json_transport(url: str, timeout: int) -> tuple[int, dict[str, object]]:
    request = Request(
        url,
        headers={"Accept": "application/json", "User-Agent": _reddit_user_agent()},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            parsed = json.loads(raw) if raw else {}
            return int(response.status), parsed if isinstance(parsed, dict) else {}
    except (URLError, TimeoutError, OSError, json.JSONDecodeError):
        return 503, {}


def _respect_reddit_rate_limit() -> None:
    global _LAST_REDDIT_CALL
    min_interval = float(os.environ.get("REDDIT_MIN_INTERVAL_SECONDS", "2"))
    elapsed = time.monotonic() - _LAST_REDDIT_CALL
    if _LAST_REDDIT_CALL and elapsed < min_interval:
        time.sleep(min_interval - elapsed)
    _LAST_REDDIT_CALL = time.monotonic()


def fetch_reddit_signals(
    db_target: DatabaseTarget,
    query: str,
    *,
    limit: int = 15,
    subreddit: str = "",
    transport: JSONTransport | None = None,
    owner_id: str = "local",
) -> dict[str, object]:
    """Read public Reddit search JSON. No login bypass, no HTML scraping."""
    clean_query = query.strip()
    if not clean_query:
        raise ValueError("Search query is required.")
    bounded_limit = min(max(limit, 1), 25)
    params = {
        "q": clean_query,
        "limit": str(bounded_limit),
        "sort": "new",
        "t": "month",
        "type": "link",
        "restrict_sr": "1" if subreddit.strip() else "0",
    }
    if subreddit.strip():
        url = f"https://www.reddit.com/r/{subreddit.strip()}/search.json?{urlencode(params)}"
    else:
        url = f"{REDDIT_SEARCH_URL}?{urlencode(params)}"
    if transport is None:
        _respect_reddit_rate_limit()
    tx = transport or _default_json_transport
    status, payload = tx(url, 12)
    if status < 200 or status >= 300:
        return {
            "source": "reddit",
            "query": clean_query,
            "fetched": 0,
            "stored": 0,
            "qualified": 0,
            "error": f"http_{status}",
        }
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    children = data.get("children") if isinstance(data.get("children"), list) else []
    stored = 0
    qualified = 0
    seen: set[str] = set()
    for child in children:
        node = child.get("data") if isinstance(child, dict) else None
        if not isinstance(node, dict):
            continue
        post_id = str(node.get("id") or "").strip()
        title = str(node.get("title") or "").strip()
        if not post_id or not title or post_id in seen:
            continue
        seen.add(post_id)
        permalink = str(node.get("permalink") or "")
        source_url = (
            f"https://www.reddit.com{permalink}"
            if permalink.startswith("/")
            else str(node.get("url") or f"https://www.reddit.com/comments/{post_id}")
        )
        created = node.get("created_utc")
        published_at = ""
        if isinstance(created, (int, float)):
            published_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(created))
        record = record_buying_signal(
            db_target,
            source="reddit",
            external_id=post_id,
            title=title,
            body=str(node.get("selftext") or ""),
            source_url=source_url,
            author=str(node.get("author") or ""),
            published_at=published_at,
            owner_id=owner_id,
        )
        stored += 1
        if record["audit_passed"]:
            qualified += 1
    return {
        "source": "reddit",
        "query": clean_query,
        "fetched": len(children),
        "stored": stored,
        "qualified": qualified,
    }


def import_signals_csv(
    db_target: DatabaseTarget,
    csv_text: str,
    *,
    owner_id: str = "local",
) -> dict[str, object]:
    if not csv_text.strip():
        raise ValueError("CSV content is required.")
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        raise ValueError("CSV must include a header row.")
    stored = 0
    qualified = 0
    errors: list[str] = []
    for index, row in enumerate(reader, start=2):
        title = (row.get("title") or row.get("claim") or "").strip()
        source_url = (row.get("source_url") or row.get("url") or "").strip()
        external_id = (row.get("external_id") or row.get("id") or f"csv-{index}").strip()
        if not title or not source_url:
            errors.append(f"Row {index}: title and source_url are required.")
            continue
        try:
            record = record_buying_signal(
                db_target,
                source="csv",
                external_id=external_id,
                title=title,
                body=(row.get("body") or row.get("notes") or "").strip(),
                source_url=source_url,
                author=(row.get("author") or row.get("contact_name") or "").strip(),
                company_name=(row.get("company_name") or row.get("company") or "").strip(),
                company_domain=(row.get("company_domain") or row.get("domain") or "").strip(),
                contact_email=(row.get("contact_email") or row.get("email") or "").strip(),
                published_at=(row.get("published_at") or row.get("observed_at") or "").strip(),
                owner_id=owner_id,
            )
        except ValueError as error:
            errors.append(f"Row {index}: {error}")
            continue
        stored += 1
        if record["audit_passed"]:
            qualified += 1
    return {"source": "csv", "stored": stored, "qualified": qualified, "errors": errors}


def import_upwork_jobs_as_signals(
    db_target: DatabaseTarget, owner_id: str
) -> dict[str, object]:
    jobs = list_upwork_jobs(db_target, owner_id, status="new")
    stored = 0
    qualified = 0
    for job in jobs:
        record = record_buying_signal(
            db_target,
            source="upwork",
            external_id=str(job["upwork_job_id"]),
            title=str(job["title"]),
            body=str(job.get("description") or ""),
            source_url=str(job.get("job_url") or "https://www.upwork.com"),
            company_name=str(job.get("client_country") or "Upwork client"),
            published_at=str(job.get("published_at") or ""),
            owner_id=owner_id,
        )
        stored += 1
        if record["audit_passed"]:
            qualified += 1
    return {"source": "upwork", "stored": stored, "qualified": qualified}
