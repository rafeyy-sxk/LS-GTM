from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from typing import Callable
from urllib.parse import urlsplit

from lsgtm.db import DatabaseTarget, database
from lsgtm.dnsutil import lookup_mx
from lsgtm.http_guard import UnsafeURLError, fetch_public_text
from lsgtm.repository import get_lead, normalize_domain, update_company_domain, update_lead_contact
from lsgtm.safeguards import check_cost_circuit_breaker

EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
MXLookup = Callable[[str], list[str]]
Verifier = Callable[[str], dict[str, object]]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def verify_email_mx(email: str, *, mx_lookup: MXLookup | None = None) -> dict[str, object]:
    clean = email.strip().lower()
    if "@" not in clean:
        return {"email": clean, "mx_valid": False, "status": "invalid_format", "mx_hosts": []}
    domain = clean.split("@", 1)[1]
    hosts = (mx_lookup or lookup_mx)(domain)
    return {
        "email": clean,
        "mx_valid": bool(hosts),
        "status": "mx_ok" if hosts else "mx_missing",
        "mx_hosts": hosts,
    }


def default_verifier(email: str) -> dict[str, object]:
    endpoint = os.environ.get("EMAIL_VERIFIER_URL", "").strip()
    api_key = os.environ.get("EMAIL_VERIFIER_API_KEY", "").strip()
    mx = verify_email_mx(email)
    if not endpoint:
        mx["verifier"] = "mx_only"
        return mx
    try:
        from urllib.request import Request, urlopen

        request = Request(
            endpoint,
            data=json.dumps({"email": email}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}" if api_key else "",
                "Accept": "application/json",
            },
            method="POST",
        )
        with urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if isinstance(payload, dict):
            mx["verifier"] = str(payload.get("status") or payload.get("result") or "checked")
            if "valid" in payload:
                mx["mx_valid"] = bool(payload.get("valid")) and bool(mx["mx_valid"])
    except Exception:
        mx["verifier"] = "verifier_unavailable"
    return mx


def discover_domain_from_url(url: str) -> str:
    try:
        host = urlsplit(url).hostname or ""
        return normalize_domain(host)
    except ValueError:
        return ""


def discover_contacts_from_website(domain: str) -> dict[str, object]:
    clean = normalize_domain(domain)
    if not clean:
        return {"domain": "", "emails": [], "pages_checked": []}
    pages = [f"https://{clean}/", f"https://{clean}/contact", f"https://{clean}/about"]
    emails: list[str] = []
    checked: list[str] = []
    for page in pages:
        try:
            html = fetch_public_text(page)
        except (UnsafeURLError, OSError, TimeoutError, ValueError):
            continue
        checked.append(page)
        for match in EMAIL_RE.findall(html):
            candidate = match.lower()
            if candidate.endswith(("@example.com", "@sentry.io")):
                continue
            if candidate not in emails:
                emails.append(candidate)
    return {"domain": clean, "emails": emails[:10], "pages_checked": checked}


def enrich_lead(
    db_target: DatabaseTarget,
    lead_id: int,
    *,
    owner_id: str = "local",
    mx_lookup: MXLookup | None = None,
    verifier: Verifier | None = None,
    fetch_website: bool = True,
) -> dict[str, object]:
    budget = check_cost_circuit_breaker(db_target)
    lead = get_lead(db_target, lead_id, owner_id=owner_id)
    domain = str(lead.get("company_domain") or "")
    if not domain:
        for item in lead.get("evidence") or []:
            domain = discover_domain_from_url(str(item.get("source_url") or ""))
            if domain and domain not in {"news.ycombinator.com", "reddit.com", "www.reddit.com"}:
                break
            domain = ""
    website = {"emails": [], "pages_checked": []}
    if fetch_website and domain and not budget.get("tripped"):
        website = discover_contacts_from_website(domain)
        if domain:
            update_company_domain(db_target, int(lead["company_id"]), domain)
    email = str(lead.get("email") or "")
    if not email and website.get("emails"):
        email = str(website["emails"][0])
        update_lead_contact(db_target, lead_id, email=email)
    verification = (verifier or default_verifier)(email) if email else {
        "email": "",
        "mx_valid": False,
        "status": "no_email",
        "mx_hosts": [],
    }
    if mx_lookup and email:
        verification = verify_email_mx(email, mx_lookup=mx_lookup)
    details = {
        "website": website,
        "verification": verification,
        "budget_tripped": bool(budget.get("tripped")),
    }
    timestamp = _now_iso()
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO enrichment_results (
                   lead_id, company_domain, contact_email, mx_valid, verifier_status,
                   details_json, owner_id, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                lead_id,
                domain,
                email,
                bool(verification.get("mx_valid")),
                str(verification.get("status") or verification.get("verifier") or ""),
                json.dumps(details, ensure_ascii=True),
                owner_id,
                timestamp,
            ),
        )
        connection.execute(
            """INSERT INTO activities (lead_id, activity_type, note, owner_id, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (
                lead_id,
                "enrichment",
                f"Domain {domain or 'unknown'}; email {email or 'none'}; {verification.get('status')}",
                owner_id,
                timestamp,
            ),
        )
    return {
        "lead_id": lead_id,
        "company_domain": domain,
        "contact_email": email,
        "mx_valid": bool(verification.get("mx_valid")),
        "verifier_status": str(verification.get("status") or ""),
        "details": details,
    }
