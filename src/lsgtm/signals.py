from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from typing import Callable, Optional
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lsgtm.db import DatabaseTarget, database
from lsgtm.repository import validate_source_url


SIGNAL_SOURCES = ("hackernews", "reddit", "x", "upwork", "linkedin", "web")
HN_ALGOLIA_URL = "https://hn.algolia.com/api/v1/search_by_date"
DEFAULT_MIN_AUDIT_CONFIDENCE = 75
DEFAULT_NICHE_KEYWORDS = (
    "voice ai",
    "sms ai",
    "ai receptionist",
    "crm automation",
    "missed calls",
    "ai agent",
    "lead automation",
)

_BUDGET_RE = re.compile(
    r"\b(budget|funded|series [abc]|seed round|revenue|arr|mrr|paying|willing to pay|"
    r"hire|hiring|agency|consultant|freelancer|contractor|quote|pricing|\$\d+)\b",
    re.IGNORECASE,
)
_PAIN_RE = re.compile(
    r"\b(can't find|cannot find|looking for|need help|struggling|broken|losing leads|"
    r"missed calls|manual|bottleneck|pain|frustrated|recommendations|who do you use|"
    r"anyone built|urgent|asap)\b",
    re.IGNORECASE,
)

JSONTransport = Callable[[str, int], tuple[int, dict[str, object]]]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_min_audit_confidence() -> int:
    raw = os.environ.get("MIN_AUDIT_CONFIDENCE", "").strip()
    if not raw:
        return DEFAULT_MIN_AUDIT_CONFIDENCE
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MIN_AUDIT_CONFIDENCE
    return min(max(value, 50), 95)


def add_niche_keyword(
    db_target: DatabaseTarget, keyword: str, *, weight: int = 10
) -> dict[str, object]:
    clean = " ".join(keyword.strip().lower().split())
    if not clean:
        raise ValueError("Keyword is required.")
    if len(clean) > 80:
        raise ValueError("Keyword must be 80 characters or fewer.")
    bounded_weight = min(max(int(weight), 1), 25)
    timestamp = _now_iso()
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO niche_keywords (keyword, weight, active, created_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(keyword) DO UPDATE SET
                   weight = excluded.weight,
                   active = 1""",
            (clean, bounded_weight, True, timestamp),
        )
        row = connection.execute(
            "SELECT * FROM niche_keywords WHERE keyword = ?", (clean,)
        ).fetchone()
    item = dict(row)
    item["active"] = bool(item["active"])
    return item


def list_niche_keywords(db_target: DatabaseTarget, *, active_only: bool = False) -> list[dict[str, object]]:
    with database(db_target) as connection:
        if active_only:
            rows = connection.execute(
                "SELECT * FROM niche_keywords WHERE active = 1 ORDER BY weight DESC, keyword"
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM niche_keywords ORDER BY active DESC, weight DESC, keyword"
            ).fetchall()
    results: list[dict[str, object]] = []
    for row in rows:
        item = dict(row)
        item["active"] = bool(item["active"])
        results.append(item)
    return results


def delete_niche_keyword(db_target: DatabaseTarget, keyword_id: int) -> None:
    with database(db_target) as connection:
        cursor = connection.execute("DELETE FROM niche_keywords WHERE id = ?", (keyword_id,))
        if cursor.rowcount == 0:
            raise ValueError(f"Keyword {keyword_id} was not found.")


def score_buying_signal(
    title: str,
    body: str = "",
    *,
    keywords: list[str] | None = None,
    source_url: str = "",
    contact_email: str = "",
    author: str = "",
    company_name: str = "",
    min_confidence: int | None = None,
) -> dict[str, object]:
    text = f"{title}\n{body}".strip()
    active_keywords = [k.strip().lower() for k in (keywords or list(DEFAULT_NICHE_KEYWORDS)) if k.strip()]
    threshold = min_confidence if min_confidence is not None else get_min_audit_confidence()

    matched_keywords = [kw for kw in active_keywords if kw in text.lower()]
    budget_hits = sorted({m.group(0).lower() for m in _BUDGET_RE.finditer(text)})
    pain_hits = sorted({m.group(0).lower() for m in _PAIN_RE.finditer(text)})

    score = 0
    if budget_hits:
        score += min(25, 15 + len(budget_hits) * 5)
    if pain_hits:
        score += min(30, 18 + len(pain_hits) * 4)
    if matched_keywords:
        score += min(25, 15 + len(matched_keywords) * 5)
    if contact_email.strip() and "@" in contact_email:
        score += 10
    if source_url.strip():
        score += 5
    if author.strip() or company_name.strip():
        score += 5

    bounded_score = min(score, 100)
    audit_passed = bounded_score >= threshold

    budget_signal = ", ".join(budget_hits[:3]) if budget_hits else "unconfirmed"
    gap_summary = (
        f"Active gap detected ({', '.join(pain_hits[:3])})"
        if pain_hits
        else "No explicit pain signal detected yet"
    )
    recommended_fix = (
        f"Tailored {matched_keywords[0]} automation pitch"
        if matched_keywords
        else "Audit company workflow before pitching"
    )
    return {
        "confidence_score": bounded_score,
        "audit_passed": audit_passed,
        "threshold": threshold,
        "matched_keywords": matched_keywords,
        "budget_signal": budget_signal,
        "gap_summary": gap_summary,
        "recommended_fix": recommended_fix,
    }


def record_buying_signal(
    db_target: DatabaseTarget,
    *,
    source: str,
    external_id: str,
    title: str,
    source_url: str,
    body: str = "",
    author: str = "",
    company_name: str = "",
    company_domain: str = "",
    contact_email: str = "",
    min_confidence: int | None = None,
) -> dict[str, object]:
    clean_source = source.strip().lower()
    if clean_source not in SIGNAL_SOURCES:
        raise ValueError(f"Unsupported signal source: {clean_source}.")
    if not external_id.strip() or not title.strip():
        raise ValueError("external_id and title are required.")
    clean_url = validate_source_url(source_url)

    configured = [str(k["keyword"]) for k in list_niche_keywords(db_target, active_only=True)]
    scored = score_buying_signal(
        title,
        body,
        keywords=configured or list(DEFAULT_NICHE_KEYWORDS),
        source_url=clean_url,
        contact_email=contact_email,
        author=author,
        company_name=company_name,
        min_confidence=min_confidence,
    )
    status = "qualified" if scored["audit_passed"] else "new"
    timestamp = _now_iso()

    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO buying_signals (
                   source, external_id, title, body, source_url, author,
                   company_name, company_domain, contact_email,
                   matched_keywords_json, budget_signal, gap_summary, recommended_fix,
                   confidence_score, audit_passed, status, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source, external_id) DO UPDATE SET
                   confidence_score = excluded.confidence_score,
                   audit_passed = excluded.audit_passed,
                   matched_keywords_json = excluded.matched_keywords_json,
                   budget_signal = excluded.budget_signal,
                   gap_summary = excluded.gap_summary,
                   recommended_fix = excluded.recommended_fix""",
            (
                clean_source,
                external_id.strip(),
                title.strip(),
                body.strip(),
                clean_url,
                author.strip(),
                company_name.strip(),
                company_domain.strip().lower(),
                contact_email.strip().lower(),
                json.dumps(scored["matched_keywords"]),
                scored["budget_signal"],
                scored["gap_summary"],
                scored["recommended_fix"],
                int(scored["confidence_score"]),
                bool(scored["audit_passed"]),
                status,
                timestamp,
            ),
        )
        row = connection.execute(
            "SELECT * FROM buying_signals WHERE source = ? AND external_id = ?",
            (clean_source, external_id.strip()),
        ).fetchone()
    return _deserialize_signal(row)


def _deserialize_signal(row: object) -> dict[str, object]:
    item = dict(row)  # type: ignore[arg-type]
    item["audit_passed"] = bool(item.get("audit_passed"))
    try:
        item["matched_keywords"] = json.loads(
            str(item.pop("matched_keywords_json", "[]") or "[]")
        )
    except json.JSONDecodeError:
        item["matched_keywords"] = []
    return item


def list_buying_signals(
    db_target: DatabaseTarget,
    *,
    source: str = "",
    min_score: int = 0,
    qualified_only: bool = False,
    limit: int = 100,
) -> list[dict[str, object]]:
    bounded_limit = min(max(limit, 1), 200)
    clauses: list[str] = ["confidence_score >= ?"]
    params: list[object] = [max(min_score, 0)]
    if source.strip():
        clauses.append("source = ?")
        params.append(source.strip().lower())
    if qualified_only:
        clauses.append("audit_passed = 1")
    where = f"WHERE {' AND '.join(clauses)}"
    with database(db_target) as connection:
        rows = connection.execute(
            f"""SELECT * FROM buying_signals
                {where}
                ORDER BY confidence_score DESC, id DESC
                LIMIT ?""",
            [*params, bounded_limit],
        ).fetchall()
    return [_deserialize_signal(row) for row in rows]


def _default_json_transport(url: str, timeout: int) -> tuple[int, dict[str, object]]:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "LS-GTM/0.1"})
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            parsed = json.loads(raw) if raw else {}
            return int(response.status), parsed if isinstance(parsed, dict) else {}
    except (URLError, TimeoutError, OSError, json.JSONDecodeError):
        return 503, {}


def fetch_hn_algolia_signals(
    db_target: DatabaseTarget,
    query: str,
    *,
    limit: int = 20,
    transport: Optional[JSONTransport] = None,
) -> dict[str, object]:
    """Pull buying signals from Hacker News's official public Algolia API (no scraping)."""
    clean_query = query.strip()
    if not clean_query:
        raise ValueError("Search query is required.")
    bounded_limit = min(max(limit, 1), 50)
    url = f"{HN_ALGOLIA_URL}?{urlencode({'query': clean_query, 'hitsPerPage': bounded_limit})}"
    tx = transport or _default_json_transport
    status, payload = tx(url, 10)
    if status < 200 or status >= 300:
        return {"source": "hackernews", "query": clean_query, "fetched": 0, "stored": 0, "qualified": 0, "error": f"http_{status}"}
    hits = payload.get("hits") if isinstance(payload.get("hits"), list) else []
    stored = 0
    qualified = 0
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        object_id = str(hit.get("objectID") or "").strip()
        title = str(hit.get("title") or hit.get("story_title") or "").strip()
        body = str(hit.get("story_text") or hit.get("comment_text") or "").strip()
        if not object_id or not (title or body):
            continue
        source_url = str(hit.get("url") or f"https://news.ycombinator.com/item?id={object_id}")
        author = str(hit.get("author") or "")
        record = record_buying_signal(
            db_target,
            source="hackernews",
            external_id=object_id,
            title=title or body[:120],
            body=body,
            source_url=source_url,
            author=author,
        )
        stored += 1
        if record["audit_passed"]:
            qualified += 1
    return {
        "source": "hackernews",
        "query": clean_query,
        "fetched": len(hits),
        "stored": stored,
        "qualified": qualified,
    }
