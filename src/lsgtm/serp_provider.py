from __future__ import annotations

import csv
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

ATS_HOSTS = ("boards.greenhouse.io", "jobs.lever.co", "jobs.ashbyhq.com")
DEFAULT_USER_AGENT = "LS-GTM/0.1 (+https://github.com/rafeyy-sxk/LS-GTM)"

EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_RE = re.compile(r"(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b")
LINKEDIN_PERSON_RE = re.compile(r"https?://(?:www\.)?linkedin\.com/in/[A-Za-z0-9\-_%]+/?", re.IGNORECASE)
LINKEDIN_COMPANY_RE = re.compile(r"https?://(?:www\.)?linkedin\.com/company/[A-Za-z0-9\-_%]+/?", re.IGNORECASE)

HttpJSON = Callable[[str, str, dict[str, str], Optional[bytes], int], tuple[int, dict[str, Any]]]


@dataclass(frozen=True)
class SerpResult:
    title: str
    url: str
    snippet: str = ""
    source: str = ""


@dataclass(frozen=True)
class CandidateRecord:
    company: str
    domain: str
    website: str = ""
    job_post_url: str = ""
    job_title: str = ""
    location: str = ""
    posted_at: str = ""
    employee_count: int | None = None
    sales_count: int | None = None
    industry_text: str = ""
    contact_name: str = ""
    title: str = ""
    linkedin_url: str = ""
    email: str = ""
    email_status: str = "unknown"
    phone: str = ""
    source: str = ""
    evidence_url: str = ""
    verified_by: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class SerpProvider(Protocol):
    name: str

    def search(self, query: str, *, num_results: int = 10) -> list[SerpResult]:
        ...


def normalize_domain(raw: str) -> str:
    value = (raw or "").strip().lower()
    if not value:
        return ""
    if "://" not in value:
        value = f"https://{value}"
    host = (urlsplit(value).hostname or "").strip().lower()
    if host.startswith("www."):
        host = host[4:]
    return host.rstrip(".")


def extract_contacts_from_text(text: str) -> dict[str, list[str]]:
    raw = text or ""
    emails: list[str] = []
    for match in EMAIL_RE.findall(raw):
        clean = match.lower()
        if clean.endswith(("@example.com", "@sentry.io", "@wixpress.com")):
            continue
        if clean not in emails:
            emails.append(clean)
    phones: list[str] = []
    for match in PHONE_RE.findall(raw):
        clean = match.strip()
        if clean not in phones:
            phones.append(clean)
    linkedin_urls: list[str] = []
    for match in LINKEDIN_PERSON_RE.findall(raw):
        clean = match.rstrip("/")
        if clean not in linkedin_urls:
            linkedin_urls.append(clean)
    company_linkedin: list[str] = []
    for match in LINKEDIN_COMPANY_RE.findall(raw):
        clean = match.rstrip("/")
        if clean not in company_linkedin:
            company_linkedin.append(clean)
    return {
        "emails": emails,
        "phones": phones,
        "linkedin_urls": linkedin_urls,
        "company_linkedin_urls": company_linkedin,
    }


def _default_http_json(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
    timeout: int,
) -> tuple[int, dict[str, Any]]:
    req_headers = {"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json", **headers}
    request = Request(url, data=body, headers=req_headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw) if raw else {}
            return int(response.status), parsed if isinstance(parsed, dict) else {"data": parsed}
    except HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {"error": f"http_{error.code}"}
        return int(error.code), parsed if isinstance(parsed, dict) else {"error": f"http_{error.code}"}
    except (URLError, TimeoutError, OSError, json.JSONDecodeError):
        return 503, {"error": "network_unavailable"}


class SerperProvider:
    name = "serper"

    def __init__(self, api_key: str, *, transport: HttpJSON | None = None, timeout: int = 15):
        self.api_key = api_key.strip()
        self._transport = transport or _default_http_json
        self._timeout = timeout

    def search(self, query: str, *, num_results: int = 10) -> list[SerpResult]:
        if not self.api_key:
            return []
        body = json.dumps({"q": query, "num": min(max(num_results, 1), 100)}).encode("utf-8")
        status, payload = self._transport(
            "POST",
            "https://google.serper.dev/search",
            {"X-API-KEY": self.api_key, "Content-Type": "application/json"},
            body,
            self._timeout,
        )
        if status < 200 or status >= 300:
            return []
        items = payload.get("organic") if isinstance(payload.get("organic"), list) else []
        results: list[SerpResult] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            url = str(item.get("link") or "").strip()
            if not url:
                continue
            results.append(
                SerpResult(
                    title=str(item.get("title") or "").strip(),
                    url=url,
                    snippet=str(item.get("snippet") or "").strip(),
                    source="serper",
                )
            )
        return results


class TavilyProvider:
    name = "tavily"

    def __init__(self, api_key: str, *, transport: HttpJSON | None = None, timeout: int = 15):
        self.api_key = api_key.strip()
        self._transport = transport or _default_http_json
        self._timeout = timeout

    def search(self, query: str, *, num_results: int = 10) -> list[SerpResult]:
        if not self.api_key:
            return []
        body = json.dumps(
            {
                "api_key": self.api_key,
                "query": query,
                "max_results": min(max(num_results, 1), 20),
            }
        ).encode("utf-8")
        status, payload = self._transport(
            "POST",
            "https://api.tavily.com/search",
            {"Content-Type": "application/json"},
            body,
            self._timeout,
        )
        if status < 200 or status >= 300:
            return []
        items = payload.get("results") if isinstance(payload.get("results"), list) else []
        return [
            SerpResult(
                title=str(item.get("title") or "").strip(),
                url=str(item.get("url") or "").strip(),
                snippet=str(item.get("content") or "").strip(),
                source="tavily",
            )
            for item in items
            if isinstance(item, dict) and str(item.get("url") or "").strip()
        ]


class ExaProvider:
    name = "exa"

    def __init__(self, api_key: str, *, transport: HttpJSON | None = None, timeout: int = 15):
        self.api_key = api_key.strip()
        self._transport = transport or _default_http_json
        self._timeout = timeout

    def search(self, query: str, *, num_results: int = 10) -> list[SerpResult]:
        if not self.api_key:
            return []
        body = json.dumps(
            {"query": query, "numResults": min(max(num_results, 1), 25)}
        ).encode("utf-8")
        status, payload = self._transport(
            "POST",
            "https://api.exa.ai/search",
            {"x-api-key": self.api_key, "Content-Type": "application/json"},
            body,
            self._timeout,
        )
        if status < 200 or status >= 300:
            return []
        items = payload.get("results") if isinstance(payload.get("results"), list) else []
        return [
            SerpResult(
                title=str(item.get("title") or "").strip(),
                url=str(item.get("url") or "").strip(),
                snippet=str(item.get("text") or "").strip()[:400],
                source="exa",
            )
            for item in items
            if isinstance(item, dict) and str(item.get("url") or "").strip()
        ]


class BrightDataProvider:
    name = "brightdata"

    def __init__(
        self,
        api_key: str,
        zone: str = "serp_api1",
        *,
        transport: HttpJSON | None = None,
        timeout: int = 20,
    ):
        self.api_key = api_key.strip()
        self.zone = zone.strip() or "serp_api1"
        self._transport = transport or _default_http_json
        self._timeout = timeout

    def search(self, query: str, *, num_results: int = 10) -> list[SerpResult]:
        if not self.api_key:
            return []
        search_url = f"https://www.google.com/search?{urlencode({'q': query, 'num': num_results, 'brd_json': 1})}"
        body = json.dumps({"zone": self.zone, "url": search_url, "format": "json"}).encode("utf-8")
        status, payload = self._transport(
            "POST",
            "https://api.brightdata.com/request",
            {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            body,
            self._timeout,
        )
        if status < 200 or status >= 300:
            return []
        nested = payload.get("body")
        if isinstance(nested, str):
            try:
                payload = json.loads(nested)
            except json.JSONDecodeError:
                return []
        items = payload.get("organic") if isinstance(payload.get("organic"), list) else []
        return [
            SerpResult(
                title=str(item.get("title") or "").strip(),
                url=str(item.get("link") or "").strip(),
                snippet=str(item.get("description") or item.get("snippet") or "").strip(),
                source="brightdata",
            )
            for item in items
            if isinstance(item, dict) and str(item.get("link") or "").strip()
        ]


class ZenserpProvider:
    name = "zenserp"

    def __init__(self, api_key: str, *, transport: HttpJSON | None = None, timeout: int = 15):
        self.api_key = api_key.strip()
        self._transport = transport or _default_http_json
        self._timeout = timeout

    def search(self, query: str, *, num_results: int = 10) -> list[SerpResult]:
        if not self.api_key:
            return []
        params = urlencode({"q": query, "num": min(max(num_results, 1), 100)})
        status, payload = self._transport(
            "GET",
            f"https://app.zenserp.com/api/v2/search?{params}",
            {"apikey": self.api_key},
            None,
            self._timeout,
        )
        if status < 200 or status >= 300:
            return []
        items = payload.get("organic") if isinstance(payload.get("organic"), list) else []
        return [
            SerpResult(
                title=str(item.get("title") or "").strip(),
                url=str(item.get("url") or item.get("link") or "").strip(),
                snippet=str(item.get("description") or item.get("snippet") or "").strip(),
                source="zenserp",
            )
            for item in items
            if isinstance(item, dict) and str(item.get("url") or item.get("link") or "").strip()
        ]


def resolve_serp_provider(
    preferred: str | None = None,
    *,
    env: dict[str, str] | None = None,
    transport: HttpJSON | None = None,
) -> SerpProvider | None:
    environ = env if env is not None else dict(os.environ)
    choice = (preferred or environ.get("SERP_PROVIDER", "")).strip().lower()

    def _build(name: str) -> SerpProvider | None:
        if name == "serper" and environ.get("SERPER_API_KEY", "").strip():
            return SerperProvider(environ["SERPER_API_KEY"], transport=transport)
        if name == "zenserp" and environ.get("ZENSERP_API_KEY", "").strip():
            return ZenserpProvider(environ["ZENSERP_API_KEY"], transport=transport)
        if name == "tavily" and environ.get("TAVILY_API_KEY", "").strip():
            return TavilyProvider(environ["TAVILY_API_KEY"], transport=transport)
        if name == "exa" and environ.get("EXA_API_KEY", "").strip():
            return ExaProvider(environ["EXA_API_KEY"], transport=transport)
        if name == "brightdata" and environ.get("BRIGHTDATA_API_KEY", "").strip():
            return BrightDataProvider(
                environ["BRIGHTDATA_API_KEY"],
                environ.get("BRIGHTDATA_ZONE", "serp_api1"),
                transport=transport,
            )
        return None

    if choice:
        return _build(choice)
    for name in ("serper", "zenserp", "tavily", "exa", "brightdata"):
        provider = _build(name)
        if provider is not None:
            return provider
    return None


def parse_ats_company_from_url(url: str) -> tuple[str, str]:
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    parts = [p for p in parsed.path.split("/") if p]
    if not parts:
        return "", ""
    if "greenhouse.io" in host:
        slug = parts[0]
        return slug.replace("-", " ").title(), ""
    if "lever.co" in host:
        slug = parts[0]
        return slug.replace("-", " ").title(), ""
    if "ashbyhq.com" in host:
        slug = parts[0]
        return slug.replace("-", " ").title(), ""
    return "", normalize_domain(url)


def discover_ats_candidates(
    serp: SerpProvider,
    *,
    hiring_roles: list[str],
    location: str = "United States",
    ats_hosts: tuple[str, ...] = ATS_HOSTS,
    limit: int = 25,
) -> list[CandidateRecord]:
    if not hiring_roles:
        return []
    role_clause = " OR ".join(f'"{role}"' for role in hiring_roles)
    site_clause = " OR ".join(f"site:{host}" for host in ats_hosts)
    query = f'({site_clause}) ({role_clause}) "{location}"'
    results = serp.search(query, num_results=min(max(limit, 1), 100))
    candidates: list[CandidateRecord] = []
    seen: set[str] = set()
    for item in results:
        company, domain = parse_ats_company_from_url(item.url)
        key = domain or f"{item.url}"
        if key in seen:
            continue
        seen.add(key)
        candidates.append(
            CandidateRecord(
                company=company or item.title.split(" - ")[0].strip() or "Unknown",
                domain=domain,
                website=f"https://{domain}" if domain else "",
                job_post_url=item.url,
                job_title=item.title,
                location=location,
                industry_text=item.snippet,
                source=f"ats_serp:{serp.name}",
                evidence_url=item.url,
            )
        )
        if len(candidates) >= limit:
            break
    return candidates


def _pick_field(row: dict[str, str], *names: str) -> str:
    lowered = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
    for name in names:
        val = lowered.get(name.lower())
        if val:
            return val
    return ""


def _parse_optional_int(raw: str) -> int | None:
    text = (raw or "").strip().replace(",", "")
    if not text:
        return None
    match = re.search(r"\d+", text)
    return int(match.group(0)) if match else None


class CsvImportProvider:
    name = "csv"

    def load_file(self, csv_path: str | Path) -> list[CandidateRecord]:
        path = Path(csv_path)
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return self.load_rows(list(csv.DictReader(handle)))

    def load_rows(self, rows: list[dict[str, str]]) -> list[CandidateRecord]:
        candidates: list[CandidateRecord] = []
        for row in rows:
            company = _pick_field(row, "company", "company name", "organization", "account name")
            website = _pick_field(row, "website", "company website", "url")
            domain = normalize_domain(_pick_field(row, "domain", "company domain") or website)
            first = _pick_field(row, "first name", "first_name")
            last = _pick_field(row, "last name", "last_name")
            contact_name = _pick_field(row, "contact_name", "name", "full name") or f"{first} {last}".strip()
            email = _pick_field(row, "email", "work email", "email address").lower()
            if not domain and "@" in email:
                domain = normalize_domain(email.split("@", 1)[1])
            linkedin_url = _pick_field(row, "linkedin_url", "person linkedin url", "linkedin")
            job_post_url = _pick_field(row, "job_post_url", "evidence_url", "job url")
            candidates.append(
                CandidateRecord(
                    company=company or domain or "Unknown",
                    domain=domain,
                    website=website or (f"https://{domain}" if domain else ""),
                    job_post_url=job_post_url,
                    job_title=_pick_field(row, "job_title", "hiring_role", "open role"),
                    location=_pick_field(row, "location", "country", "company country", "state"),
                    posted_at=_pick_field(row, "posted_at", "job_posted_at"),
                    employee_count=_parse_optional_int(
                        _pick_field(row, "employee_count", "# employees", "employees", "company size")
                    ),
                    sales_count=_parse_optional_int(
                        _pick_field(row, "sales_count", "sales_employees", "sales team size")
                    ),
                    industry_text=_pick_field(row, "industry", "industry_text", "keywords", "description"),
                    contact_name=contact_name,
                    title=_pick_field(row, "title", "job title", "role"),
                    linkedin_url=linkedin_url,
                    email=email,
                    email_status=_pick_field(row, "email_status", "email status") or ("unknown" if email else "missing"),
                    phone=_pick_field(row, "phone", "work direct phone", "mobile phone"),
                    source=_pick_field(row, "source") or "csv_import",
                    evidence_url=_pick_field(row, "evidence_url", "job_post_url", "source_url") or linkedin_url or website,
                )
            )
        return candidates
