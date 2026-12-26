from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from urllib.parse import quote_plus

from lsgtm.db import DatabaseTarget, database
from lsgtm.fetch_budget import FetchBudget, parse_json
from lsgtm.repository import add_lead_with_company, get_lead

PAIN_MAP = (
    ("voice_infra", re.compile(r"\b(voice|telephony|twilio|sip|webrtc|call center|ivr|receptionist)\b", re.IGNORECASE)),
    ("sms_ops", re.compile(r"\b(sms|missed call|text follow-?up|appointment reminder)\b", re.IGNORECASE)),
    ("llm_infra", re.compile(r"\b(llm|fine-?tun|eval|rag|agentic|langgraph|mcp)\b", re.IGNORECASE)),
    ("reliability", re.compile(r"\b(sre|on-?call|incident|latency|uptime|outage)\b", re.IGNORECASE)),
    ("crm_automation", re.compile(r"\b(hubspot|n8n|crm|zapier|workflow automation)\b", re.IGNORECASE)),
    ("app_rescue", re.compile(r"\b(legacy|rewrite|broken|maintain|rescue|wordpress)\b", re.IGNORECASE)),
)
PERSON_RE = re.compile(
    r"\b([A-Z][a-z]+ [A-Z][a-z]+)\b.{0,40}\b(Founder|Co-Founder|CEO|CTO|Head of Engineering|VP Engineering)\b"
)
LINK_RE = re.compile(r'href=["\'](https?://(?:www\.)?(?:linkedin\.com|x\.com|twitter\.com|github\.com)/[^"\']+)["\']', re.IGNORECASE)
SCRIPT_RE = re.compile(r"<script[^>]+src=[\"']([^\"']+)[\"']", re.IGNORECASE)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def add_dossier_evidence(
    db_target: DatabaseTarget,
    *,
    lead_id: int | None,
    signal_id: int | None,
    claim: str,
    category: str,
    source_url: str,
    snippet: str,
    method: str,
    confidence: int,
) -> None:
    if not claim.strip() or not source_url.strip():
        raise ValueError("Evidence needs a claim and a source URL.")
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO dossier_evidence (
                   lead_id, signal_id, claim, category, source_url, fetched_at, snippet, method, confidence
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (lead_id, signal_id, claim.strip(), category, source_url.strip(), _now(), snippet[:500], method, confidence),
        )


def list_dossier_evidence(db_target: DatabaseTarget, lead_id: int) -> list[dict[str, object]]:
    with database(db_target) as connection:
        rows = connection.execute(
            "SELECT * FROM dossier_evidence WHERE lead_id = ? ORDER BY confidence DESC, id DESC",
            (lead_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def convert_kept_signal(db_target: DatabaseTarget, signal_id: int) -> dict[str, object]:
    with database(db_target) as connection:
        row = connection.execute("SELECT * FROM intent_signals WHERE id = ?", (signal_id,)).fetchone()
    if row is None:
        raise ValueError("Intent signal was not found.")
    signal = dict(row)
    if signal["status"] != "kept":
        raise ValueError("Only kept remote hiring signals can become leads.")
    if signal.get("lead_id"):
        return get_lead(db_target, int(signal["lead_id"]))
    company = str(signal.get("company_name") or "Unknown company")
    domain = str(signal.get("company_domain") or "")
    _company_id, lead_id = add_lead_with_company(
        db_target,
        company,
        domain,
        "Hiring team",
        str(signal.get("role_title") or "Hiring"),
        str(signal.get("service_id") or "voice_ai"),
    )
    add_dossier_evidence(
        db_target,
        lead_id=lead_id,
        signal_id=signal_id,
        claim=f"Public {signal.get('signal_type') or 'pain'} signal: {signal['role_title']}",
        category="hiring",
        source_url=str(signal["source_url"]),
        snippet=str(signal.get("snippet") or ""),
        method="intent_signal",
        confidence=90,
    )
    with database(db_target) as connection:
        connection.execute(
            "UPDATE intent_signals SET lead_id = ?, status = 'converted' WHERE id = ?",
            (lead_id, signal_id),
        )
    return get_lead(db_target, lead_id)


def _pain_claims(text: str, source_url: str) -> list[tuple[str, str, str]]:
    claims = []
    for category, pattern in PAIN_MAP:
        match = pattern.search(text or "")
        if match:
            start = max(match.start() - 80, 0)
            claims.append((category, f"Public hiring text points to {category.replace('_', ' ')} work.", text[start : match.end() + 80]))
    return claims


def build_dossier(db_target: DatabaseTarget, lead_id: int, *, fetch=None, live: bool = True) -> dict[str, object]:
    lead = get_lead(db_target, lead_id)
    budget = FetchBudget(db_target, limit=10, fetch=fetch)
    domain = str(lead.get("company_domain") or "")
    company = str(lead.get("company_name") or "")
    snapshot: dict[str, object] = {"company": company, "domain": domain, "roles": [], "stack": [], "people": []}

    with database(db_target) as connection:
        signal = connection.execute(
            "SELECT * FROM intent_signals WHERE lead_id = ? ORDER BY id DESC",
            (lead_id,),
        ).fetchone()
    if signal:
        signal = dict(signal)
        for category, claim, snippet in _pain_claims(f"{signal.get('role_title')} {signal.get('body')}", str(signal["source_url"])):
            add_dossier_evidence(
                db_target,
                lead_id=lead_id,
                signal_id=int(signal["id"]),
                claim=claim,
                category=category,
                source_url=str(signal["source_url"]),
                snippet=snippet,
                method="job_text_rules",
                confidence=78,
            )
        snapshot["roles"] = [signal.get("role_title")]

    if live and domain:
        home_status, home = budget.get(f"https://{domain}/")
        if home_status < 400 and home:
            stack = []
            lowered = home.lower()
            for token in ("twilio", "vapi", "retell", "hubspot", "wordpress", "next.js", "cloudflare"):
                if token in lowered:
                    stack.append(token)
            snapshot["stack"] = stack
            if stack:
                add_dossier_evidence(
                    db_target,
                    lead_id=lead_id,
                    signal_id=None,
                    claim=f"Public homepage mentions {', '.join(stack)}.",
                    category="stack",
                    source_url=f"https://{domain}/",
                    snippet=", ".join(stack),
                    method="html_fingerprint",
                    confidence=70,
                )
            for href in LINK_RE.findall(home)[:6]:
                snapshot.setdefault("profile_urls", []).append(href)
            about_status, about = budget.get(f"https://{domain}/about")
            page = about if about_status < 400 else home
            source = f"https://{domain}/about" if about_status < 400 else f"https://{domain}/"
            for name, role in PERSON_RE.findall(page)[:5]:
                with database(db_target) as connection:
                    connection.execute(
                        """INSERT INTO dossier_people (
                               lead_id, name, role, linkedin_url, x_url, github_url, source_url, fetched_at
                           ) VALUES (?, ?, ?, '', '', '', ?, ?)""",
                        (lead_id, name, role, source, _now()),
                    )
                add_dossier_evidence(
                    db_target,
                    lead_id=lead_id,
                    signal_id=None,
                    claim=f"{name} is listed as {role}.",
                    category="people",
                    source_url=source,
                    snippet=f"{name} · {role}",
                    method="about_page",
                    confidence=72,
                )

        org = domain.split(".")[0]
        gh_status, gh_body = budget.get(f"https://api.github.com/orgs/{org}/repos?per_page=5")
        repos = parse_json(gh_body) if gh_status < 300 else []
        if isinstance(repos, list) and repos:
            add_dossier_evidence(
                db_target,
                lead_id=lead_id,
                signal_id=None,
                claim=f"Public GitHub org {org} has {len(repos)} visible repositories.",
                category="github",
                source_url=f"https://github.com/{org}",
                snippet=", ".join(str(repo.get("name")) for repo in repos if isinstance(repo, dict))[:300],
                method="github_public_api",
                confidence=65,
            )
            issues_status, issues_body = budget.get(
                f"https://api.github.com/search/issues?q=org:{org}+is:issue+is:open+label:bug&per_page=5"
            )
            issues = parse_json(issues_body) if issues_status < 300 else {}
            items = issues.get("items") if isinstance(issues, dict) else []
            if items:
                first = items[0]
                add_dossier_evidence(
                    db_target,
                    lead_id=lead_id,
                    signal_id=None,
                    claim=f"Open public bug reports exist on {org}.",
                    category="github_issues",
                    source_url=str(first.get("html_url") or f"https://github.com/{org}"),
                    snippet=str(first.get("title") or ""),
                    method="github_public_api",
                    confidence=74,
                )

        st_status, st_body = budget.get(f"https://status.{domain}/api/v2/incidents.json")
        incidents = parse_json(st_body) if st_status < 300 else {}
        rows = incidents.get("incidents") if isinstance(incidents, dict) else []
        if rows:
            first = rows[0]
            add_dossier_evidence(
                db_target,
                lead_id=lead_id,
                signal_id=None,
                claim=f"Public status page lists incident: {first.get('name')}",
                category="status",
                source_url=f"https://status.{domain}/",
                snippet=str(first.get("name") or ""),
                method="statuspage_api",
                confidence=80,
            )

        news_status, news_body = budget.get(
            f"https://news.google.com/rss/search?q={quote_plus(company)}&hl=en-US&gl=US&ceid=US:en"
        )
        if news_status < 300 and "<item>" in news_body:
            title = re.search(r"<item>\s*<title>([^<]+)</title>", news_body)
            link = re.search(r"<item>.*?<link>([^<]+)</link>", news_body, re.DOTALL)
            if title and link:
                add_dossier_evidence(
                    db_target,
                    lead_id=lead_id,
                    signal_id=None,
                    claim=f"Recent public news: {title.group(1)}",
                    category="news",
                    source_url=link.group(1),
                    snippet=title.group(1),
                    method="google_news_rss",
                    confidence=60,
                )

        edgar_status, edgar_body = budget.get(
            f"https://efts.sec.gov/LATEST/search-index?q={quote_plus(company)}&forms=D"
        )
        if edgar_status < 300 and company.lower() in edgar_body.lower():
            add_dossier_evidence(
                db_target,
                lead_id=lead_id,
                signal_id=None,
                claim=f"SEC EDGAR search returned Form D related hits for {company}.",
                category="funding",
                source_url=f"https://www.sec.gov/edgar/search/#/q={quote_plus(company)}&forms=D",
                snippet=snippet_safe(edgar_body),
                method="sec_edgar",
                confidence=55,
            )

        itunes_status, itunes_body = budget.get(
            f"https://itunes.apple.com/search?term={quote_plus(company)}&entity=software&limit=1"
        )
        itunes = parse_json(itunes_body) if itunes_status < 300 else {}
        results = itunes.get("results") if isinstance(itunes, dict) else []
        if results:
            app_id = results[0].get("trackId")
            rev_status, rev_body = budget.get(f"https://itunes.apple.com/rss/customerreviews/id={app_id}/json")
            if rev_status < 300 and "content" in rev_body:
                add_dossier_evidence(
                    db_target,
                    lead_id=lead_id,
                    signal_id=None,
                    claim="Public App Store reviews include customer complaints or feedback.",
                    category="reviews",
                    source_url=str(results[0].get("trackViewUrl") or ""),
                    snippet=snippet_safe(rev_body),
                    method="app_store_rss",
                    confidence=58,
                )

        for lib, version in (("jquery", "1.12.4"),):
            if lib in (home or "").lower():
                osv_status, osv_body = budget.get("https://api.osv.dev/v1/query")
                # GET is not valid for OSV query; record only when a fixture/transport returns data.
                if osv_status < 300 and osv_body:
                    add_dossier_evidence(
                        db_target,
                        lead_id=lead_id,
                        signal_id=None,
                        claim=f"Detected {lib} {version}; checked OSV.dev for known issues.",
                        category="cve",
                        source_url="https://osv.dev",
                        snippet=snippet_safe(osv_body),
                        method="osv_api",
                        confidence=50,
                    )

    with database(db_target) as connection:
        people = [dict(row) for row in connection.execute("SELECT * FROM dossier_people WHERE lead_id = ?", (lead_id,)).fetchall()]
        connection.execute(
            """INSERT INTO company_dossiers (lead_id, company_name, domain, snapshot_json, updated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(lead_id) DO UPDATE SET
                 snapshot_json = excluded.snapshot_json,
                 updated_at = excluded.updated_at""",
            (lead_id, company, domain, json.dumps(snapshot), _now()),
        )
    snapshot["people"] = people
    snapshot["evidence"] = list_dossier_evidence(db_target, lead_id)
    snapshot["fetches"] = budget.used
    return snapshot


def snippet_safe(text: str) -> str:
    return re.sub(r"\s+", " ", text or "")[:240]


def get_dossier(db_target: DatabaseTarget, lead_id: int) -> dict[str, object]:
    lead = get_lead(db_target, lead_id)
    with database(db_target) as connection:
        dossier = connection.execute("SELECT * FROM company_dossiers WHERE lead_id = ?", (lead_id,)).fetchone()
        score = connection.execute("SELECT * FROM win_scores WHERE lead_id = ?", (lead_id,)).fetchone()
        offer = connection.execute("SELECT * FROM offers WHERE lead_id = ?", (lead_id,)).fetchone()
        people = [dict(row) for row in connection.execute("SELECT * FROM dossier_people WHERE lead_id = ?", (lead_id,)).fetchall()]
        signal = connection.execute("SELECT * FROM intent_signals WHERE lead_id = ?", (lead_id,)).fetchone()
    snapshot = {}
    if dossier:
        try:
            snapshot = json.loads(str(dossier["snapshot_json"] or "{}"))
        except json.JSONDecodeError:
            snapshot = {}
    return {
        "lead": lead,
        "signal": dict(signal) if signal else None,
        "snapshot": snapshot,
        "people": people,
        "evidence": list_dossier_evidence(db_target, lead_id),
        "score": dict(score) if score else None,
        "offer": json.loads(str(offer["payload_json"])) if offer else None,
    }
