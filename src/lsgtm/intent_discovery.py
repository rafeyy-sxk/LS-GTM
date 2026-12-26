from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Callable
from urllib.parse import quote_plus

from lsgtm.db import DatabaseTarget, database
from lsgtm.fetch_budget import FetchBudget, parse_json
from lsgtm.service_profile import ensure_service_profile, list_service_profiles, score_against_services

JSONTransport = Callable[[str, int], tuple[int, object]]

REMOTE_RE = re.compile(
    r"\b(remote|worldwide|anywhere|distributed|work from home|wfh|remote-friendly|remote friendly)\b",
    re.IGNORECASE,
)
ONSITE_RE = re.compile(r"\b(on-?site only|in office only|must be located in|no remote)\b", re.IGNORECASE)
HIRING_RE = re.compile(
    r"\b(hiring|we're hiring|we are hiring|job opening|open role)\b",
    re.IGNORECASE,
)
HELP_RE = re.compile(
    r"\b(looking for|seeking|need (?:a|an|someone|help)|who knows|recommend|anyone (?:built|using|recommend))\b",
    re.IGNORECASE,
)
PAIN_RE = re.compile(
    r"\b(outage|down|latency|failing|broken|keeps failing|timeout|scaling|tech debt|migration|"
    r"missed calls|our (?:twilio|vapi|retell|chatbot)|reliability|incident)\b",
    re.IGNORECASE,
)
RFP_RE = re.compile(r"\b(rfp|tender|request for proposal|solicitation)\b", re.IGNORECASE)
FREELANCE_RE = re.compile(r"\b(freelance|contractor|contract role|upwork)\b", re.IGNORECASE)
TRIGGER_RE = re.compile(r"\b(raised|funding|seed round|series [abc]|launched|launch)\b", re.IGNORECASE)
HYBRID_RE = re.compile(r"\bhybrid\b", re.IGNORECASE)
RELOCATE_RE = re.compile(r"\b(relocat|travel|on the road)\b", re.IGNORECASE)
COMP_RE = re.compile(r"(\$\s?\d[\d,]*(?:\s?[-–]\s?\$?\s?\d[\d,]*)?(?:\s?[kK])?)", re.IGNORECASE)

DEFAULT_GREENHOUSE = ("twilio", "cloudflare", "gitlab")
DEFAULT_LEVER = ("palantir",)
DEFAULT_ASHBY = ("openai",)
DEFAULT_WORKABLE = ()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def remote_status(location: str, text: str = "") -> str:
    return work_mode(location, text)


def work_mode(location: str, text: str = "") -> str:
    blob = f"{location}\n{text}"
    if HYBRID_RE.search(blob):
        return "hybrid"
    if RELOCATE_RE.search(blob):
        return "relocation"
    if REMOTE_RE.search(blob):
        return "remote"
    if ONSITE_RE.search(blob) or re.search(r"\bon-?site\b", blob, re.IGNORECASE):
        return "onsite"
    return "unknown"


def classify_signal_type(title: str, body: str = "") -> str:
    text = f"{title}\n{body}"
    if RFP_RE.search(text):
        return "rfp"
    if HIRING_RE.search(text):
        return "hiring"
    if FREELANCE_RE.search(text):
        return "freelance"
    if HELP_RE.search(text):
        return "help_request"
    if PAIN_RE.search(text):
        return "pain"
    if TRIGGER_RE.search(text):
        return "funding_launch"
    return "pain" if text.strip() else "unknown"


def compensation_from(text: str) -> str:
    match = COMP_RE.search(text or "")
    return match.group(1) if match else ""


def snippet_of(text: str, limit: int = 280) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    return clean[:limit]


def qualify_intent(title: str, body: str, location: str, services: list[dict[str, object]]) -> dict[str, object]:
    text = f"{title}\n{body}"
    match = score_against_services(title, body, services)
    mode = work_mode(location, text)
    signal_type = classify_signal_type(title, body)
    reasons = []
    if int(match["fit_score"]) < 18:
        reasons.append("service fit below threshold")
    if signal_type == "unknown":
        reasons.append("no hiring, help, pain, RFP, freelance, or launch signal")
    lowered = text.lower()
    if lowered.startswith(("show hn", "launch hn")) or "welcome to the" in lowered:
        reasons.append("vendor or announcement post")
    return {
        "keep": not reasons,
        "remote_status": mode,
        "work_mode": mode,
        "signal_type": signal_type,
        "fit_score": int(match["fit_score"]),
        "service_id": str(match.get("service_id") or ""),
        "reject_reason": "; ".join(reasons),
        "match": match,
    }


def record_intent_signal(db_target: DatabaseTarget, item: dict[str, object], services: list[dict[str, object]] | None = None) -> dict[str, object]:
    catalog = services or list_service_profiles(db_target) or ensure_service_profile(db_target)
    title = str(item.get("role_title") or item.get("title") or "")
    body = str(item.get("body") or "")
    location = str(item.get("location") or "")
    decision = qualify_intent(title, body, location, catalog)
    status = "kept" if decision["keep"] else "rejected"
    timestamp = _now()
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO intent_signals (
                   source, external_id, company_name, company_domain, role_title, location,
                   remote_status, work_mode, signal_type, community_id, compensation, posted_at, source_url, snippet, body,
                   service_id, fit_score, status, reject_reason, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source, external_id) DO UPDATE SET
                   role_title = excluded.role_title,
                   snippet = excluded.snippet,
                   fit_score = excluded.fit_score,
                   status = excluded.status,
                   reject_reason = excluded.reject_reason""",
            (
                str(item["source"]),
                str(item["external_id"]),
                str(item.get("company_name") or ""),
                str(item.get("company_domain") or ""),
                title,
                location,
                decision["remote_status"],
                decision["work_mode"],
                str(item.get("signal_type") or decision["signal_type"]),
                str(item.get("community_id") or item.get("source") or ""),
                str(item.get("compensation") or compensation_from(f"{title} {body}")),
                str(item.get("posted_at") or ""),
                str(item["source_url"]),
                str(item.get("snippet") or snippet_of(body or title)),
                body[:8000],
                decision["service_id"],
                decision["fit_score"],
                status,
                decision["reject_reason"],
                timestamp,
            ),
        )
        row = connection.execute(
            "SELECT * FROM intent_signals WHERE source = ? AND external_id = ?",
            (str(item["source"]), str(item["external_id"])),
        ).fetchone()
    result = dict(row)
    result["decision"] = decision
    return result


def list_intent_signals(db_target: DatabaseTarget, *, kept_only: bool = False) -> list[dict[str, object]]:
    sql = "SELECT * FROM intent_signals"
    params: tuple[object, ...] = ()
    if kept_only:
        sql += " WHERE status = ?"
        params = ("kept",)
    sql += " ORDER BY fit_score DESC, id DESC"
    with database(db_target) as connection:
        rows = connection.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def _budget_fetch(budget: FetchBudget, url: str) -> tuple[int, str]:
    return budget.get(url)


def ingest_greenhouse(db_target: DatabaseTarget, board: str, budget: FetchBudget, services: list[dict[str, object]]) -> int:
    status, body = _budget_fetch(budget, f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true")
    payload = parse_json(body) if status < 300 else {}
    jobs = payload.get("jobs") if isinstance(payload, dict) else []
    stored = 0
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        location = ""
        if isinstance(job.get("location"), dict):
            location = str(job["location"].get("name") or "")
        content = re.sub("<[^>]+>", " ", str(job.get("content") or ""))
        record_intent_signal(
            db_target,
            {
                "source": "greenhouse",
                "external_id": f"{board}-{job.get('id')}",
                "company_name": board,
                "role_title": str(job.get("title") or ""),
                "location": location,
                "posted_at": str(job.get("updated_at") or ""),
                "source_url": str(job.get("absolute_url") or f"https://boards.greenhouse.io/{board}"),
                "body": content,
                "snippet": snippet_of(content or str(job.get("title") or "")),
            },
            services,
        )
        stored += 1
    return stored


def ingest_lever(db_target: DatabaseTarget, company: str, budget: FetchBudget, services: list[dict[str, object]]) -> int:
    status, body = _budget_fetch(budget, f"https://api.lever.co/v0/postings/{company}?mode=json")
    payload = parse_json(body) if status < 300 else []
    stored = 0
    for job in payload if isinstance(payload, list) else []:
        if not isinstance(job, dict):
            continue
        cats = job.get("categories") if isinstance(job.get("categories"), dict) else {}
        location = str(cats.get("location") or job.get("workplaceType") or "")
        text = str(job.get("descriptionPlain") or job.get("description") or "")
        record_intent_signal(
            db_target,
            {
                "source": "lever",
                "external_id": str(job.get("id") or job.get("text")),
                "company_name": company,
                "role_title": str(job.get("text") or ""),
                "location": location,
                "posted_at": str(job.get("createdAt") or ""),
                "source_url": str(job.get("hostedUrl") or job.get("applyUrl") or ""),
                "body": text,
            },
            services,
        )
        stored += 1
    return stored


def ingest_ashby(db_target: DatabaseTarget, board: str, budget: FetchBudget, services: list[dict[str, object]]) -> int:
    status, body = _budget_fetch(budget, f"https://api.ashbyhq.com/posting-api/job-board/{board}")
    payload = parse_json(body) if status < 300 else {}
    jobs = payload.get("jobs") if isinstance(payload, dict) else []
    stored = 0
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        location = str(job.get("location") or "")
        if job.get("isRemote"):
            location = f"{location} remote".strip()
        text = str(job.get("descriptionPlain") or job.get("descriptionHtml") or "")
        record_intent_signal(
            db_target,
            {
                "source": "ashby",
                "external_id": str(job.get("id") or job.get("jobUrl")),
                "company_name": board,
                "role_title": str(job.get("title") or ""),
                "location": location,
                "posted_at": str(job.get("publishedAt") or ""),
                "source_url": str(job.get("jobUrl") or ""),
                "body": re.sub("<[^>]+>", " ", text),
            },
            services,
        )
        stored += 1
    return stored


def ingest_workable(db_target: DatabaseTarget, account: str, budget: FetchBudget, services: list[dict[str, object]]) -> int:
    status, body = _budget_fetch(budget, f"https://apply.workable.com/api/v1/widget/accounts/{account}")
    payload = parse_json(body) if status < 300 else {}
    jobs = payload.get("jobs") if isinstance(payload, dict) else []
    stored = 0
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        location = str(job.get("city") or job.get("country") or "")
        if job.get("telecommuting") or str(job.get("workplace") or "").lower() == "remote":
            location = f"{location} remote".strip()
        record_intent_signal(
            db_target,
            {
                "source": "workable",
                "external_id": str(job.get("shortcode") or job.get("title")),
                "company_name": account,
                "role_title": str(job.get("title") or ""),
                "location": location,
                "posted_at": str(job.get("published_on") or ""),
                "source_url": str(job.get("url") or job.get("application_url") or ""),
                "body": str(job.get("description") or ""),
            },
            services,
        )
        stored += 1
    return stored


def ingest_hn_hiring(db_target: DatabaseTarget, budget: FetchBudget, services: list[dict[str, object]]) -> int:
    status, body = _budget_fetch(
        budget,
        "https://hn.algolia.com/api/v1/search_by_date?query=Who%20is%20hiring&tags=story&hitsPerPage=5",
    )
    payload = parse_json(body) if status < 300 else {}
    hits = payload.get("hits") if isinstance(payload, dict) else []
    stored = 0
    for hit in hits or []:
        if not isinstance(hit, dict):
            continue
        title = str(hit.get("title") or "")
        if "who is hiring" not in title.lower():
            continue
        story_id = str(hit.get("objectID") or "")
        c_status, c_body = _budget_fetch(
            budget,
            f"https://hn.algolia.com/api/v1/search?tags=comment,story_{story_id}&hitsPerPage=40",
        )
        comments = parse_json(c_body) if c_status < 300 else {}
        for comment in (comments.get("hits") if isinstance(comments, dict) else []) or []:
            if not isinstance(comment, dict):
                continue
            text = re.sub("<[^>]+>", " ", str(comment.get("comment_text") or ""))
            record_intent_signal(
                db_target,
                {
                    "source": "hn_hiring",
                    "external_id": str(comment.get("objectID") or ""),
                    "company_name": text.split("|")[0].strip()[:80],
                    "role_title": snippet_of(text, 120),
                    "location": text,
                    "posted_at": str(comment.get("created_at") or ""),
                    "source_url": f"https://news.ycombinator.com/item?id={comment.get('objectID')}",
                    "body": text,
                },
                services,
            )
            stored += 1
    return stored


def ingest_remoteok(db_target: DatabaseTarget, budget: FetchBudget, services: list[dict[str, object]]) -> int:
    status, body = _budget_fetch(budget, "https://remoteok.com/api")
    payload = parse_json(body) if status < 300 else []
    stored = 0
    for row in payload if isinstance(payload, list) else []:
        if not isinstance(row, dict) or not row.get("id") or not row.get("position"):
            continue
        text = str(row.get("description") or "")
        record_intent_signal(
            db_target,
            {
                "source": "remoteok",
                "external_id": str(row["id"]),
                "company_name": str(row.get("company") or ""),
                "role_title": str(row.get("position") or ""),
                "location": "remote",
                "compensation": str(row.get("salary") or ""),
                "posted_at": str(row.get("date") or ""),
                "source_url": str(row.get("url") or f"https://remoteok.com/remote-jobs/{row['id']}"),
                "body": text,
            },
            services,
        )
        stored += 1
    return stored


def ingest_wwr(db_target: DatabaseTarget, budget: FetchBudget, services: list[dict[str, object]]) -> int:
    status, body = _budget_fetch(budget, "https://weworkremotely.com/remote-jobs.rss")
    if status >= 300 or not body.strip():
        return 0
    stored = 0
    root = ET.fromstring(body)
    for item in root.findall("./channel/item")[:40]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        guid = (item.findtext("guid") or link).strip()
        description = item.findtext("description") or ""
        record_intent_signal(
            db_target,
            {
                "source": "wwr",
                "external_id": guid,
                "company_name": title.split(":")[0][:80],
                "role_title": title,
                "location": "remote",
                "posted_at": item.findtext("pubDate") or "",
                "source_url": link,
                "body": description,
            },
            services,
        )
        stored += 1
    return stored


def ingest_reddit(db_target: DatabaseTarget, budget: FetchBudget, services: list[dict[str, object]]) -> int:
    stored = 0
    queries = (
        ("forhire", "https://www.reddit.com/r/forhire/search.json?q=flair%3AHiring&restrict_sr=1&sort=new&limit=15"),
        ("startups", "https://www.reddit.com/r/startups/search.json?q=hiring%20OR%20looking%20for&restrict_sr=1&sort=new&limit=10"),
        ("SaaS", "https://www.reddit.com/r/SaaS/search.json?q=hiring%20OR%20looking%20for&restrict_sr=1&sort=new&limit=10"),
        ("smallbusiness", "https://www.reddit.com/r/smallbusiness/search.json?q=hiring%20OR%20looking%20for&restrict_sr=1&sort=new&limit=10"),
        ("webdev", "https://www.reddit.com/r/webdev/search.json?q=flair%3AHiring%20OR%20hiring&restrict_sr=1&sort=new&limit=10"),
    )
    for _sub, url in queries:
        status, body = _budget_fetch(budget, url)
        payload = parse_json(body) if status < 300 else {}
        children = (((payload.get("data") or {}).get("children")) if isinstance(payload, dict) else []) or []
        for child in children:
            data = child.get("data") if isinstance(child, dict) else None
            if not isinstance(data, dict):
                continue
            title = str(data.get("title") or "")
            text = str(data.get("selftext") or "")
            record_intent_signal(
                db_target,
                {
                    "source": "reddit",
                    "external_id": str(data.get("id") or ""),
                    "company_name": str(data.get("author") or ""),
                    "role_title": title,
                    "location": f"{title} {text}",
                    "posted_at": datetime.fromtimestamp(int(data.get("created_utc") or 0), timezone.utc).isoformat()
                    if data.get("created_utc")
                    else "",
                    "source_url": f"https://www.reddit.com{data.get('permalink') or ''}",
                    "body": text,
                },
                services,
            )
            stored += 1
    return stored


def ingest_upwork_rss(db_target: DatabaseTarget, budget: FetchBudget, services: list[dict[str, object]], query: str = "voice ai OR twilio OR n8n") -> int:
    url = f"https://www.upwork.com/ab/feed/jobs/rss?q={quote_plus(query)}&sort=recency"
    status, body = _budget_fetch(budget, url)
    if status >= 300 or "<rss" not in body.lower():
        return 0
    stored = 0
    root = ET.fromstring(body)
    for item in root.findall("./channel/item")[:20]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        description = item.findtext("description") or ""
        record_intent_signal(
            db_target,
            {
                "source": "upwork",
                "external_id": link or title,
                "role_title": title,
                "location": "remote",
                "posted_at": item.findtext("pubDate") or "",
                "source_url": link,
                "body": description,
            },
            services,
        )
        stored += 1
    return stored


def ingest_yc_jobs(db_target: DatabaseTarget, budget: FetchBudget, services: list[dict[str, object]]) -> int:
    status, body = _budget_fetch(budget, "https://www.workatastartup.com/jobs")
    if status >= 300:
        return 0
    stored = 0
    for match in re.finditer(r'href="(/jobs/[^"]+)"[^>]*>([^<]{8,120})', body):
        path, title = match.group(1), match.group(2).strip()
        record_intent_signal(
            db_target,
            {
                "source": "yc",
                "external_id": path,
                "role_title": title,
                "location": "remote" if "remote" in body.lower() else "",
                "source_url": f"https://www.workatastartup.com{path}",
                "body": title,
            },
            services,
        )
        stored += 1
        if stored >= 20:
            break
    return stored


def run_intent_discovery(db_target: DatabaseTarget, *, fetch=None, live: bool = True) -> dict[str, object]:
    services = ensure_service_profile(db_target)
    budget = FetchBudget(db_target, limit=40, fetch=fetch)
    counts = {
        "greenhouse": sum(ingest_greenhouse(db_target, board, budget, services) for board in DEFAULT_GREENHOUSE) if live else 0,
        "lever": sum(ingest_lever(db_target, board, budget, services) for board in DEFAULT_LEVER) if live else 0,
        "ashby": sum(ingest_ashby(db_target, board, budget, services) for board in DEFAULT_ASHBY) if live else 0,
        "hn_hiring": ingest_hn_hiring(db_target, budget, services) if live else 0,
        "remoteok": ingest_remoteok(db_target, budget, services) if live else 0,
        "wwr": ingest_wwr(db_target, budget, services) if live else 0,
        "reddit": ingest_reddit(db_target, budget, services) if live else 0,
        "upwork": ingest_upwork_rss(db_target, budget, services) if live else 0,
        "yc": ingest_yc_jobs(db_target, budget, services) if live else 0,
    }
    kept = list_intent_signals(db_target, kept_only=True)
    return {"counts": counts, "kept": len(kept), "fetches": budget.used}
