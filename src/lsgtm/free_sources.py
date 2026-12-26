from __future__ import annotations

import json
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Callable
from urllib.request import Request, urlopen

from lsgtm.db import DatabaseTarget
from lsgtm.service_profile import ensure_service_profile, score_against_services
from lsgtm.signals import record_buying_signal
from lsgtm.sources import fetch_reddit_signals

JSONTransport = Callable[[str, int], tuple[int, dict[str, object] | list[object]]]
TEXTTransport = Callable[[str, int], tuple[int, str]]

REDDIT_HIRING_SUBS = (
    "forhire",
    "slavelabour",
    "smallbusiness",
    "startups",
    "SaaS",
    "entrepreneur",
    "webdev",
)
REMOTEOK_URL = "https://remoteok.com/api"
WWR_RSS_URL = "https://weworkremotely.com/remote-jobs.rss"
HN_SEARCH = "https://hn.algolia.com/api/v1/search_by_date"


def _default_json(url: str, timeout: int) -> tuple[int, dict[str, object] | list[object]]:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "LS-GTM/0.3 (free discovery)"})
    try:
        with urlopen(request, timeout=timeout) as response:
            parsed = json.loads(response.read().decode("utf-8") or "null")
            return int(response.status), parsed if isinstance(parsed, (dict, list)) else {}
    except Exception:
        return 503, {}


def _default_text(url: str, timeout: int) -> tuple[int, str]:
    request = Request(url, headers={"Accept": "application/rss+xml,text/xml", "User-Agent": "LS-GTM/0.3 (free discovery)"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read().decode("utf-8", errors="replace")
    except Exception:
        return 503, ""


def _fresh(published: str, max_age_days: int = 45) -> bool:
    if not published:
        return True
    try:
        stamp = datetime.fromisoformat(published.replace("Z", "+00:00"))
    except ValueError:
        return True
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - stamp).days <= max_age_days


def fetch_hn_hiring_threads(db_target: DatabaseTarget, *, transport: JSONTransport | None = None) -> dict[str, object]:
    tx = transport or _default_json
    stored = 0
    for query in ("Who is hiring", "Ask HN freelancer", "Ask HN looking for"):
        url = f"{HN_SEARCH}?query={query.replace(' ', '+')}&tags=story&hitsPerPage=10"
        status, payload = tx(url, 10)
        hits = payload.get("hits") if isinstance(payload, dict) else []
        if status >= 300 or not isinstance(hits, list):
            continue
        for hit in hits:
            if not isinstance(hit, dict):
                continue
            title = str(hit.get("title") or "")
            object_id = str(hit.get("objectID") or "")
            if not title or not object_id:
                continue
            record_buying_signal(
                db_target,
                source="hackernews",
                external_id=f"hiring-{object_id}",
                title=title,
                body=str(hit.get("story_text") or ""),
                source_url=f"https://news.ycombinator.com/item?id={object_id}",
                author=str(hit.get("author") or ""),
                published_at=str(hit.get("created_at") or ""),
            )
            stored += 1
    return {"source": "hackernews", "stored": stored}


def fetch_reddit_hiring(db_target: DatabaseTarget, *, transport=None) -> dict[str, object]:
    stored = 0
    for sub in REDDIT_HIRING_SUBS:
        result = fetch_reddit_signals(db_target, "hiring OR looking for OR need", limit=5, subreddit=sub, transport=transport)
        stored += int(result.get("stored") or 0)
        if transport is None:
            time.sleep(1)
    return {"source": "reddit", "stored": stored}


def fetch_remoteok(db_target: DatabaseTarget, *, transport: JSONTransport | None = None) -> dict[str, object]:
    tx = transport or _default_json
    status, payload = tx(REMOTEOK_URL, 12)
    rows = payload if isinstance(payload, list) else []
    stored = 0
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict) or not row.get("id") or not row.get("position"):
            continue
        job_id = str(row["id"])
        if job_id in seen:
            continue
        seen.add(job_id)
        published = str(row.get("date") or "")
        if not _fresh(published):
            continue
        record_buying_signal(
            db_target,
            source="remoteok",
            external_id=job_id,
            title=str(row.get("position")),
            body=str(row.get("description") or ""),
            source_url=str(row.get("url") or f"https://remoteok.com/remote-jobs/{job_id}"),
            company_name=str(row.get("company") or ""),
            published_at=published,
        )
        stored += 1
    return {"source": "remoteok", "stored": stored, "status": status}


def fetch_wwr(db_target: DatabaseTarget, *, transport: TEXTTransport | None = None) -> dict[str, object]:
    tx = transport or _default_text
    status, xml_text = tx(WWR_RSS_URL, 12)
    if status >= 300 or not xml_text.strip():
        return {"source": "wwr", "stored": 0, "status": status}
    stored = 0
    root = ET.fromstring(xml_text)
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        guid = (item.findtext("guid") or link).strip()
        if not title or not link:
            continue
        record_buying_signal(
            db_target,
            source="wwr",
            external_id=guid,
            title=title,
            body=(item.findtext("description") or "")[:2000],
            source_url=link,
            published_at=(item.findtext("pubDate") or ""),
        )
        stored += 1
    return {"source": "wwr", "stored": stored}


def rank_demand(signals: list[dict[str, object]], services: list[dict[str, object]] | None = None) -> list[dict[str, object]]:
    ranked = []
    now = datetime.now(timezone.utc)
    for signal in signals:
        match = score_against_services(str(signal.get("title") or ""), str(signal.get("body") or ""), services)
        intent = 1.2 if signal.get("intent_label") == "buyer" else 0.6
        recency = 1.0
        published = str(signal.get("published_at") or signal.get("created_at") or "")
        try:
            stamp = datetime.fromisoformat(published.replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            recency = max(0.2, 1.0 - ((now - stamp).days / 45))
        except ValueError:
            recency = 0.7
        budget = 1.2 if match.get("budget_hits") else 0.8
        demand = round(float(match["fit_score"]) * intent * recency * budget, 2)
        item = dict(signal)
        item["service_match"] = match
        item["demand_score"] = demand
        ranked.append(item)
    ranked.sort(key=lambda row: float(row["demand_score"]), reverse=True)
    return ranked


def run_free_discovery(db_target: DatabaseTarget) -> dict[str, object]:
    ensure_service_profile(db_target)
    return {
        "hn": fetch_hn_hiring_threads(db_target),
        "reddit": fetch_reddit_hiring(db_target),
        "remoteok": fetch_remoteok(db_target),
        "wwr": fetch_wwr(db_target),
    }
