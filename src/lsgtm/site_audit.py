from __future__ import annotations

import json
import re
import socket
import ssl
import time
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

from lsgtm.db import DatabaseTarget, database
from lsgtm.dnsutil import lookup_txt
from lsgtm.http_guard import UnsafeURLError, fetch_public_text
from lsgtm.repository import get_lead, normalize_domain

GENERATOR_RE = re.compile(r'<meta[^>]+name=["\']generator["\'][^>]+content=["\']([^"\']+)', re.IGNORECASE)
JQUERY_RE = re.compile(r"jquery[.-]?(\d+\.\d+(?:\.\d+)?)", re.IGNORECASE)
HREF_RE = re.compile(r'href=["\']([^"\']+)["\']', re.IGNORECASE)
PHONE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")


def _ssl_expiry(host: str) -> str:
    try:
        context = ssl.create_default_context()
        with (
            socket.create_connection((host, 443), timeout=5) as sock,
            context.wrap_socket(sock, server_hostname=host) as wrapped,
        ):
            cert = wrapped.getpeercert()
        return str(cert.get("notAfter") or "")
    except Exception:
        return ""


def audit_website(url: str, *, fetch=None, dns_lookup=None) -> dict[str, object]:
    started = time.monotonic()
    findings: list[str] = []
    html = ""
    status = 0
    try:
        html = (fetch or fetch_public_text)(url)
        status = 200
    except (UnsafeURLError, OSError, TimeoutError, ValueError) as error:
        findings.append(f"Homepage could not be fetched: {error}")
    elapsed_ms = int((time.monotonic() - started) * 1000)
    host = urlsplit(url).hostname or ""
    https = url.startswith("https://")
    if not https:
        findings.append("Site is not served over HTTPS.")
    expiry = _ssl_expiry(host) if https and host else ""
    if https and not expiry:
        findings.append("SSL certificate expiry could not be read.")
    if "viewport" not in html.lower():
        findings.append("Missing mobile viewport tag.")
    if "application/ld+json" not in html.lower():
        findings.append("No schema.org JSON-LD found.")
    if "<meta" not in html.lower() or "description" not in html.lower():
        findings.append("Missing meta description.")
    if "<form" not in html.lower():
        findings.append("No contact form found on the homepage.")
    if not any(token in html.lower() for token in ("chat", "intercom", "calendly", "book", "tel:")):
        findings.append("No chat, booking, or phone-capture widget detected.")
    generator = GENERATOR_RE.search(html)
    if generator:
        findings.append(f"Generator tag leaks stack: {generator.group(1)}")
    jquery = JQUERY_RE.search(html)
    if jquery and jquery.group(1).startswith(("1.", "2.")):
        findings.append(f"Outdated jQuery {jquery.group(1)} detected.")
    links = []
    for href in HREF_RE.findall(html)[:8]:
        if href.startswith(("mailto:", "tel:", "#", "javascript:")):
            continue
        links.append(urljoin(url, href))
    txt = dns_lookup or lookup_txt
    spf = any("v=spf1" in item.lower() for item in txt(host)) if host else False
    dmarc = any("v=dmarc1" in item.lower() for item in txt(f"_dmarc.{host}")) if host else False
    if host and not spf:
        findings.append("No SPF record found.")
    if host and not dmarc:
        findings.append("No DMARC record found.")
    weight = len(html.encode("utf-8"))
    if weight > 1_500_000:
        findings.append("Homepage HTML is very large.")
    if elapsed_ms > 4000:
        findings.append("Homepage took more than 4 seconds to fetch.")
    score = max(0, 100 - len(findings) * 8)
    phones = PHONE_RE.findall(html)[:3]
    return {
        "url": url,
        "status": status,
        "https": https,
        "ssl_expiry": expiry,
        "load_ms": elapsed_ms,
        "page_weight": weight,
        "sampled_links": links,
        "phones": phones,
        "spf": spf,
        "dmarc": dmarc,
        "score": score,
        "missing": findings,
        "summary": "; ".join(findings) if findings else "No major public issues found.",
    }


def audit_lead_website(db_target: DatabaseTarget, lead_id: int, **kwargs) -> dict[str, object]:
    lead = get_lead(db_target, lead_id)
    domain = str(lead.get("company_domain") or "")
    if not domain:
        raise ValueError("Lead has no company domain to audit.")
    result = audit_website(f"https://{normalize_domain(domain)}/", **kwargs)
    timestamp = datetime.now(timezone.utc).isoformat()
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO site_audits (lead_id, url, score, result_json, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (lead_id, result["url"], result["score"], json.dumps(result), timestamp),
        )
    result["lead_id"] = lead_id
    return result
