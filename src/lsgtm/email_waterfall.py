from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Callable

from lsgtm.adapters.email_sleuth_adapter import verify_batch_with_email_sleuth
from lsgtm.dnsutil import lookup_mx
from lsgtm.serp_provider import HttpJSON, _default_http_json

MXLookup = Callable[[str], list[str]]


@dataclass
class CreditBudget:
    max_credits: int = 25
    used_credits: int = 0

    @property
    def remaining(self) -> int:
        return max(self.max_credits - self.used_credits, 0)

    def can_spend(self, amount: int = 1) -> bool:
        return self.used_credits + amount <= self.max_credits

    def spend(self, amount: int = 1) -> bool:
        if not self.can_spend(amount):
            return False
        self.used_credits += amount
        return True


def _split_name(full_name: str) -> tuple[str, str]:
    clean = re.sub(r"[^a-zA-Z\s'-]", " ", full_name or "").strip()
    parts = [p for p in clean.split() if p]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0].lower(), ""
    return parts[0].lower(), parts[-1].lower()


def generate_email_patterns(full_name: str, domain: str) -> list[str]:
    first, last = _split_name(full_name)
    clean_domain = (domain or "").strip().lower().lstrip("@")
    if not first or not clean_domain:
        return []
    if not last:
        return [f"{first}@{clean_domain}"]
    return [
        f"{first}@{clean_domain}",
        f"{first}.{last}@{clean_domain}",
        f"{first[0]}{last}@{clean_domain}",
        f"{first}{last}@{clean_domain}",
    ]


def tier_a_mx_and_pattern(
    full_name: str,
    domain: str,
    *,
    mx_lookup: MXLookup | None = None,
) -> dict[str, Any]:
    """Tier A: Pattern generator + DNS MX check (0 credits)."""
    patterns = generate_email_patterns(full_name, domain)
    if not patterns:
        return {"email": "", "email_status": "missing", "verified_by": "", "source": ""}
    hosts = (mx_lookup or lookup_mx)(domain)
    if not hosts:
        return {"email": "", "email_status": "mx_missing", "verified_by": "dns_mx", "source": "pattern_mx"}
    # MX check alone proves the domain receives mail, NOT that the specific mailbox exists.
    return {
        "email": patterns[0],
        "email_status": "mx_only",
        "verified_by": "dns_mx",
        "source": "pattern_mx",
        "mx_hosts": hosts,
    }


def tier_b_hunter_find(
    full_name: str,
    domain: str,
    *,
    api_key: str,
    budget: CreditBudget,
    transport: HttpJSON | None = None,
    timeout: int = 15,
) -> dict[str, Any]:
    """Tier B: Hunter email-finder API (1 credit per lookup)."""
    if not api_key.strip():
        return {"email": "", "email_status": "provider_unconfigured", "verified_by": "", "source": ""}
    if not budget.can_spend(1):
        return {"email": "", "email_status": "credits_exhausted", "verified_by": "", "source": ""}
    first, last = _split_name(full_name)
    if not first or not domain.strip():
        return {"email": "", "email_status": "missing", "verified_by": "", "source": ""}

    tx = transport or _default_http_json
    from urllib.parse import urlencode

    query = urlencode(
        {
            "domain": domain.strip().lower(),
            "first_name": first,
            "last_name": last,
            "api_key": api_key.strip(),
        }
    )
    budget.spend(1)
    status, payload = tx("GET", f"https://api.hunter.io/v2/email-finder?{query}", {}, None, timeout)
    if status < 200 or status >= 300:
        return {"email": "", "email_status": f"hunter_http_{status}", "verified_by": "hunter", "source": "hunter"}
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    email = str(data.get("email") or "").strip().lower()
    verification = data.get("verification") if isinstance(data.get("verification"), dict) else {}
    v_status = str(verification.get("status") or "").strip().lower()
    score = int(data.get("score") or 0)
    if email and (v_status == "valid" or score >= 85):
        return {"email": email, "email_status": "verified", "verified_by": "hunter", "source": "hunter"}
    if email:
        return {"email": email, "email_status": v_status or "unverified", "verified_by": "hunter", "source": "hunter"}
    return {"email": "", "email_status": "not_found", "verified_by": "hunter", "source": "hunter"}


def apollo_people_search(
    *,
    api_key: str,
    domain: str,
    titles: list[str],
    limit: int = 5,
    transport: HttpJSON | None = None,
    timeout: int = 15,
) -> list[dict[str, Any]]:
    """Apollo Step 1: Discovery via /api/v1/mixed_people/api_search (no email returned)."""
    if not api_key.strip() or not domain.strip():
        return []
    tx = transport or _default_http_json
    body = json.dumps(
        {
            "q_organization_domains_list": [domain.strip().lower()],
            "person_titles": titles,
            "per_page": min(max(limit, 1), 25),
            "page": 1,
        }
    ).encode("utf-8")
    status, payload = tx(
        "POST",
        "https://api.apollo.io/api/v1/mixed_people/api_search",
        {"X-Api-Key": api_key.strip(), "Content-Type": "application/json"},
        body,
        timeout,
    )
    if status < 200 or status >= 300:
        return []
    people = payload.get("people") if isinstance(payload.get("people"), list) else []
    return [p for p in people if isinstance(p, dict)]


def tier_c_apollo_enrich(
    full_name: str,
    domain: str,
    *,
    titles: list[str],
    api_key: str,
    budget: CreditBudget,
    skip_mobile_enrichment: bool = True,
    transport: HttpJSON | None = None,
    timeout: int = 15,
) -> dict[str, Any]:
    """Tier C: Apollo 2-step flow (search then /people/match only for shortlisted survivors)."""
    if not api_key.strip():
        return {"email": "", "email_status": "provider_unconfigured", "verified_by": "", "source": ""}
    if not budget.can_spend(1):
        return {"email": "", "email_status": "credits_exhausted", "verified_by": "", "source": ""}
    tx = transport or _default_http_json
    people = apollo_people_search(
        api_key=api_key,
        domain=domain,
        titles=titles,
        limit=3,
        transport=tx,
        timeout=timeout,
    )
    person_id = str(people[0].get("id") or "").strip() if people else ""
    first, last = _split_name(full_name)
    match_payload: dict[str, Any] = {
        "domain": domain.strip().lower(),
        "reveal_personal_emails": False,
        "reveal_phone_number": not skip_mobile_enrichment,
    }
    if person_id:
        match_payload["id"] = person_id
    else:
        match_payload["first_name"] = first
        match_payload["last_name"] = last

    budget.spend(1)
    status, payload = tx(
        "POST",
        "https://api.apollo.io/api/v1/people/match",
        {"X-Api-Key": api_key.strip(), "Content-Type": "application/json"},
        json.dumps(match_payload).encode("utf-8"),
        timeout,
    )
    if status < 200 or status >= 300:
        return {"email": "", "email_status": f"apollo_http_{status}", "verified_by": "apollo", "source": "apollo"}
    person = payload.get("person") if isinstance(payload.get("person"), dict) else {}
    email = str(person.get("email") or "").strip().lower()
    raw_status = str(person.get("email_status") or "").strip().lower()
    verified = raw_status in ("verified", "valid", "deliverable")
    phone = ""
    if not skip_mobile_enrichment:
        numbers = person.get("phone_numbers") if isinstance(person.get("phone_numbers"), list) else []
        if numbers and isinstance(numbers[0], dict):
            phone = str(numbers[0].get("sanitized_number") or numbers[0].get("raw_number") or "")
    return {
        "email": email,
        "email_status": "verified" if (email and verified) else (raw_status or "unverified"),
        "verified_by": "apollo",
        "source": "apollo",
        "phone": phone,
        "contact_name": str(person.get("name") or full_name).strip(),
        "title": str(person.get("title") or "").strip(),
        "linkedin_url": str(person.get("linkedin_url") or "").strip(),
    }


def resolve_verified_email(
    *,
    full_name: str,
    domain: str,
    existing_email: str = "",
    existing_status: str = "unknown",
    titles: list[str] | None = None,
    budget: CreditBudget | None = None,
    use_email_sleuth: bool = False,
    skip_mobile_enrichment: bool = True,
    hunter_api_key: str | None = None,
    apollo_api_key: str | None = None,
    mx_lookup: MXLookup | None = None,
    transport: HttpJSON | None = None,
    sleuth_fn: Callable[..., dict[str, Any]] = verify_batch_with_email_sleuth,
) -> dict[str, Any]:
    """Run strict waterfall A -> B -> C; stop on first verified hit."""
    if existing_email and existing_status.strip().lower() == "verified":
        return {
            "email": existing_email.strip().lower(),
            "email_status": "verified",
            "verified_by": "input",
            "source": "input",
            "warnings": [],
        }

    warnings: list[str] = []
    active_budget = budget if budget is not None else CreditBudget(max_credits=25)
    hunter_key = hunter_api_key if hunter_api_key is not None else os.environ.get("HUNTER_API_KEY", "")
    apollo_key = apollo_api_key if apollo_api_key is not None else os.environ.get("APOLLO_API_KEY", "")

    # Tier A1: Optional Email Sleuth SMTP verification (0 paid credits)
    if use_email_sleuth:
        first, last = _split_name(full_name)
        if first and domain:
            es_resp = sleuth_fn([{"first_name": first, "last_name": last, "domain": domain}])
            if es_resp.get("warning"):
                warnings.append(str(es_resp["warning"]))
            for row in es_resp.get("results") or []:
                if row.get("email") and row.get("email_status") == "verified":
                    return {**row, "warnings": warnings}

    # Tier A2: Pattern + DNS MX check (0 credits — only flags mx_only, does not falsely verify)
    mx_result = tier_a_mx_and_pattern(full_name, domain, mx_lookup=mx_lookup)
    if mx_result.get("email_status") == "mx_missing":
        return {**mx_result, "warnings": warnings}

    # Tier B: Hunter API (only for Tier A misses)
    if hunter_key.strip():
        hunter_res = tier_b_hunter_find(
            full_name, domain, api_key=hunter_key, budget=active_budget, transport=transport
        )
        if hunter_res.get("email_status") == "verified":
            return {**hunter_res, "warnings": warnings}
        if hunter_res.get("email_status") == "credits_exhausted":
            return {**hunter_res, "warnings": warnings}

    # Tier C: Apollo 2-step enrichment (only for survivors after Tier A + B misses)
    if apollo_key.strip():
        apollo_res = tier_c_apollo_enrich(
            full_name,
            domain,
            titles=titles or ["founder", "co-founder", "ceo", "head of sales", "vp sales"],
            api_key=apollo_key,
            budget=active_budget,
            skip_mobile_enrichment=skip_mobile_enrichment,
            transport=transport,
        )
        if apollo_res.get("email_status") in ("verified", "credits_exhausted"):
            return {**apollo_res, "warnings": warnings}
        if apollo_res.get("email"):
            return {**apollo_res, "warnings": warnings}

    # Honest fallback: return mx_only / unverified rather than faking verified status
    return {
        "email": existing_email or str(mx_result.get("email") or ""),
        "email_status": existing_status if existing_email else str(mx_result.get("email_status") or "unverified"),
        "verified_by": str(mx_result.get("verified_by") or ""),
        "source": str(mx_result.get("source") or ""),
        "warnings": warnings,
    }
