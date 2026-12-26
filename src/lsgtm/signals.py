from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Callable
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lsgtm.db import DatabaseTarget, database
from lsgtm.repository import add_evidence, add_lead_with_company, validate_source_url
from lsgtm.safeguards import check_discovery_eligibility

SIGNAL_SOURCES = ("hackernews", "reddit", "x", "upwork", "linkedin", "web", "csv", "remoteok", "wwr")
HN_ALGOLIA_URL = "https://hn.algolia.com/api/v1/search_by_date"
DEFAULT_MIN_AUDIT_CONFIDENCE = 75
DEFAULT_SIGNAL_MAX_AGE_DAYS = 45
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
    r"hire|hiring|agency|consultant|freelancer|contractor|quote|pricing|\$\s?\d[\d,]*)\b",
    re.IGNORECASE,
)
_PAIN_RE = re.compile(
    r"\b(can't find|cannot find|looking for|need help|need a|need an|struggling|"
    r"broken|losing leads|missed calls|manual|bottleneck|pain|frustrated|"
    r"recommendations?|who do you use|anyone (?:built|using|recommend)|urgent|asap|"
    r"in search of|seeking)\b",
    re.IGNORECASE,
)
_BUYER_RE = re.compile(
    r"\b(looking for|in search of|seeking|need (?:a|an|help)|who (?:do you use|can build)|"
    r"recommendations?|anyone (?:built|using|recommend)|hiring|budget|willing to pay|"
    r"rfp|request for proposal|we need|our team needs)\b",
    re.IGNORECASE,
)
_VENDOR_RE = re.compile(
    r"\b(launch hn|show hn|we (?:built|launched|shipped)|introducing|our (?:product|startup|saas)|"
    r"sign up|try (?:our|it) free|now available|product hunt|check out (?:our|my)|"
    r"i (?:built|made|launched)|open[- ]source(?:d)?|we're hiring engineers to build)\b",
    re.IGNORECASE,
)
_COMPETITOR_RE = re.compile(
    r"\b(voice ai receptionist|ai receptionist platform|sms ai platform).{0,40}"
    r"\b(launch|launched|introducing|available)\b",
    re.IGNORECASE,
)

JSONTransport = Callable[[str, int], tuple[int, dict[str, object]]]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now().isoformat()


def get_min_audit_confidence() -> int:
    raw = os.environ.get("MIN_AUDIT_CONFIDENCE", "").strip()
    if not raw:
        return DEFAULT_MIN_AUDIT_CONFIDENCE
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MIN_AUDIT_CONFIDENCE
    return min(max(value, 50), 95)


def get_signal_max_age_days() -> int:
    raw = os.environ.get("SIGNAL_MAX_AGE_DAYS", "").strip()
    if not raw:
        return DEFAULT_SIGNAL_MAX_AGE_DAYS
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_SIGNAL_MAX_AGE_DAYS
    return min(max(value, 1), 365)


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
                   active = ?""",
            (clean, bounded_weight, True, timestamp, True),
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
                "SELECT * FROM niche_keywords WHERE active = ? ORDER BY weight DESC, keyword",
                (True,),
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


def classify_intent(title: str, body: str = "") -> str:
    text = f"{title}\n{body}".strip()
    buyer = bool(_BUYER_RE.search(text) or _PAIN_RE.search(text))
    vendor = bool(_VENDOR_RE.search(text) or _COMPETITOR_RE.search(text))
    lowered_title = title.strip().lower()
    if lowered_title.startswith(("launch hn", "show hn")):
        vendor = True
    if vendor and not buyer:
        return "vendor"
    if buyer and not vendor:
        return "buyer"
    if buyer and vendor:
        # Buyer language wins when the author is asking for help, even if they mention a product.
        if _BUYER_RE.search(text):
            return "buyer"
        return "vendor"
    return "unknown"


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
    published_at: str = "",
) -> dict[str, object]:
    text = f"{title}\n{body}".strip()
    active_keywords = [k.strip().lower() for k in (keywords or list(DEFAULT_NICHE_KEYWORDS)) if k.strip()]
    threshold = min_confidence if min_confidence is not None else get_min_audit_confidence()
    intent = classify_intent(title, body)

    matched_keywords = [kw for kw in active_keywords if kw in text.lower()]
    budget_hits = sorted({m.group(0).lower() for m in _BUDGET_RE.finditer(text)})
    pain_hits = sorted({m.group(0).lower() for m in _PAIN_RE.finditer(text)})

    score = 0
    if intent == "buyer":
        score += 28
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

    reject_reason = ""
    if intent == "vendor":
        score = min(score, 40)
        reject_reason = "vendor_or_launch_post"
    if published_at:
        try:
            published = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
            if published < _now() - timedelta(days=get_signal_max_age_days()):
                score = min(score, 40)
                reject_reason = reject_reason or "stale_signal"
        except ValueError:
            pass

    bounded_score = min(max(score, 0), 100)
    audit_passed = bounded_score >= threshold and intent != "vendor" and reject_reason != "stale_signal"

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
        "intent_label": intent,
        "reject_reason": reject_reason,
    }


def maybe_llm_audit(
    db_target: DatabaseTarget,
    title: str,
    body: str,
    scored: dict[str, object],
) -> dict[str, object]:
    """Optional LLM audit. Falls back to heuristic scoring when no provider is configured."""
    if os.environ.get("LSGTM_DISABLE_LLM_AUDIT", "").lower() in {"1", "true", "yes"}:
        return scored
    try:
        from lsgtm.ai_router import AIRouter, AIRouterConfig, TaskDeferred
        from lsgtm.ai_telemetry import AiTelemetryStore
        from lsgtm.safeguards import check_cost_circuit_breaker
    except ImportError:
        return scored
    budget = check_cost_circuit_breaker(db_target)
    if budget.get("tripped"):
        return scored
    try:
        config = AIRouterConfig.from_env()
    except Exception:
        return scored
    if not config.local_provider.model and not config.cloud_providers:
        return scored
    router = AIRouter(config, AiTelemetryStore(db_target))
    prompt = (
        "Classify this post as buyer or vendor. Reply with JSON only: "
        '{"intent":"buyer"|"vendor"|"unknown","confidence":0-100,"reason":"..."}.\n'
        f"Title: {title}\nBody: {body[:2000]}"
    )
    try:
        result = router.run(
            "service_fit",
            [{"role": "user", "content": prompt}],
            run_id=f"signal-audit-{abs(hash(title)) % 10_000_000}",
            max_tokens=200,
        )
    except (TaskDeferred, ValueError, RuntimeError, OSError, TimeoutError):
        return scored
    try:
        parsed = json.loads(result.content)
    except json.JSONDecodeError:
        return scored
    if not isinstance(parsed, dict):
        return scored
    intent = str(parsed.get("intent") or scored["intent_label"])
    updated = dict(scored)
    if intent == "vendor":
        updated["intent_label"] = "vendor"
        updated["confidence_score"] = min(int(updated["confidence_score"]), 40)
        updated["audit_passed"] = False
        updated["reject_reason"] = "llm_vendor"
    elif intent == "buyer" and int(updated["confidence_score"]) >= int(updated["threshold"]) - 10:
        updated["intent_label"] = "buyer"
        updated["confidence_score"] = min(100, int(updated["confidence_score"]) + 8)
        updated["audit_passed"] = int(updated["confidence_score"]) >= int(updated["threshold"])
    return updated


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
    published_at: str = "",
    owner_id: str = "local",
    use_llm_audit: bool = False,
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
        published_at=published_at,
    )
    if use_llm_audit:
        scored = maybe_llm_audit(db_target, title, body, scored)
    if scored["audit_passed"]:
        status = "qualified"
    elif scored.get("reject_reason"):
        status = "rejected"
    else:
        status = "new"
    timestamp = _now_iso()

    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO buying_signals (
                   source, external_id, title, body, source_url, author,
                   company_name, company_domain, contact_email,
                   matched_keywords_json, budget_signal, gap_summary, recommended_fix,
                   confidence_score, audit_passed, intent_label, reject_reason,
                   published_at, owner_id, status, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source, external_id) DO UPDATE SET
                   title = excluded.title,
                   body = excluded.body,
                   confidence_score = excluded.confidence_score,
                   audit_passed = excluded.audit_passed,
                   matched_keywords_json = excluded.matched_keywords_json,
                   budget_signal = excluded.budget_signal,
                   gap_summary = excluded.gap_summary,
                   recommended_fix = excluded.recommended_fix,
                   intent_label = excluded.intent_label,
                   reject_reason = excluded.reject_reason,
                   published_at = excluded.published_at,
                   status = CASE
                       WHEN buying_signals.status = 'converted' THEN buying_signals.status
                       ELSE excluded.status
                   END""",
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
                str(scored.get("intent_label") or "unknown"),
                str(scored.get("reject_reason") or ""),
                published_at or None,
                owner_id.strip() or "local",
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


def get_buying_signal(db_target: DatabaseTarget, signal_id: int) -> dict[str, object]:
    with database(db_target) as connection:
        row = connection.execute(
            "SELECT * FROM buying_signals WHERE id = ?", (signal_id,)
        ).fetchone()
    if row is None:
        raise ValueError(f"Signal {signal_id} was not found.")
    return _deserialize_signal(row)


def list_buying_signals(
    db_target: DatabaseTarget,
    *,
    source: str = "",
    min_score: int = 0,
    qualified_only: bool = False,
    limit: int = 100,
    owner_id: str = "",
) -> list[dict[str, object]]:
    bounded_limit = min(max(limit, 1), 200)
    clauses: list[str] = ["confidence_score >= ?"]
    params: list[object] = [max(min_score, 0)]
    if source.strip():
        clauses.append("source = ?")
        params.append(source.strip().lower())
    if qualified_only:
        clauses.append("audit_passed = ?")
        params.append(True)
    if owner_id.strip():
        clauses.append("(owner_id = ? OR owner_id IS NULL OR owner_id = 'local')")
        params.append(owner_id.strip())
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


def convert_signal_to_lead(
    db_target: DatabaseTarget,
    signal_id: int,
    *,
    owner_id: str = "local",
    contact_name: str = "",
    service_interest: str = "",
) -> dict[str, object]:
    signal = get_buying_signal(db_target, signal_id)
    if signal.get("status") == "converted" and signal.get("converted_lead_id"):
        return {
            "signal_id": signal_id,
            "lead_id": int(signal["converted_lead_id"]),
            "already_converted": True,
        }
    email = str(signal.get("contact_email") or "")
    domain = str(signal.get("company_domain") or "")
    eligibility = check_discovery_eligibility(db_target, domain=domain, email=email)
    if not eligibility["eligible"]:
        raise ValueError(
            f"Signal cannot be converted ({eligibility['reason']})."
        )
    company_name = str(signal.get("company_name") or "").strip() or (
        domain or str(signal.get("author") or "Unknown company")
    )
    name = contact_name.strip() or str(signal.get("author") or "Unknown contact")
    service = service_interest.strip() or (
        str((signal.get("matched_keywords") or ["Voice AI"])[0]).title()
        if signal.get("matched_keywords")
        else "Voice AI"
    )
    company_id, lead_id = add_lead_with_company(
        db_target,
        company_name,
        domain,
        name,
        "",
        service,
        email,
        owner_id=owner_id,
    )
    observed = str(signal.get("published_at") or signal.get("created_at") or _now_iso())[:10]
    add_evidence(
        db_target,
        lead_id,
        str(signal.get("title") or "Buying signal"),
        str(signal.get("source_url")),
        observed,
        verified=bool(signal.get("audit_passed")),
        owner_id=owner_id,
    )
    with database(db_target) as connection:
        connection.execute(
            """UPDATE buying_signals
               SET status = 'converted', converted_lead_id = ?
               WHERE id = ?""",
            (lead_id, signal_id),
        )
    return {
        "signal_id": signal_id,
        "company_id": company_id,
        "lead_id": lead_id,
        "already_converted": False,
    }


def _default_json_transport(url: str, timeout: int) -> tuple[int, dict[str, object]]:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "LS-GTM/0.2"})
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            parsed = json.loads(raw) if raw else {}
            return int(response.status), parsed if isinstance(parsed, dict) else {}
    except (URLError, TimeoutError, OSError, json.JSONDecodeError):
        return 503, {}


def _hn_query_url(query: str, limit: int) -> str:
    cutoff = int((_now() - timedelta(days=get_signal_max_age_days())).timestamp())
    phrase = query.strip()
    params = {
        "query": f'"{phrase}"' if " " in phrase else phrase,
        "hitsPerPage": limit,
        "tags": "(story,comment,ask_hn)",
        "numericFilters": f"created_at_i>{cutoff}",
        "restrictSearchableAttributes": "title,comment_text,story_text",
    }
    return f"{HN_ALGOLIA_URL}?{urlencode(params)}"


def fetch_hn_algolia_signals(
    db_target: DatabaseTarget,
    query: str,
    *,
    limit: int = 20,
    transport: JSONTransport | None = None,
    owner_id: str = "local",
    use_llm_audit: bool = False,
) -> dict[str, object]:
    """Pull buying signals from Hacker News's official public Algolia API (no scraping)."""
    clean_query = query.strip()
    if not clean_query:
        raise ValueError("Search query is required.")
    bounded_limit = min(max(limit, 1), 50)
    url = _hn_query_url(clean_query, bounded_limit)
    tx = transport or _default_json_transport
    status, payload = tx(url, 10)
    if status < 200 or status >= 300:
        return {"source": "hackernews", "query": clean_query, "fetched": 0, "stored": 0, "qualified": 0, "error": f"http_{status}"}
    hits = payload.get("hits") if isinstance(payload.get("hits"), list) else []
    stored = 0
    qualified = 0
    skipped = 0
    seen_ids: set[str] = set()
    seen_titles: set[str] = set()
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        object_id = str(hit.get("objectID") or "").strip()
        title = str(hit.get("title") or hit.get("story_title") or "").strip()
        body = str(hit.get("story_text") or hit.get("comment_text") or "").strip()
        if not object_id or not (title or body):
            skipped += 1
            continue
        title_key = " ".join((title or body[:80]).lower().split())
        if object_id in seen_ids or title_key in seen_titles:
            skipped += 1
            continue
        seen_ids.add(object_id)
        seen_titles.add(title_key)
        source_url = str(hit.get("url") or f"https://news.ycombinator.com/item?id={object_id}")
        if not source_url.startswith(("http://", "https://")):
            source_url = f"https://news.ycombinator.com/item?id={object_id}"
        author = str(hit.get("author") or "")
        published_at = str(hit.get("created_at") or "")
        record = record_buying_signal(
            db_target,
            source="hackernews",
            external_id=object_id,
            title=title or body[:120],
            body=body,
            source_url=source_url,
            author=author,
            published_at=published_at,
            owner_id=owner_id,
            use_llm_audit=use_llm_audit,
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
        "skipped_duplicates": skipped,
    }
