from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from lsgtm.db import DatabaseTarget, database
from lsgtm.email_waterfall import CreditBudget, MXLookup, resolve_verified_email
from lsgtm.serp_provider import CandidateRecord, HttpJSON, normalize_domain

CONTACT_LEAD_COLUMNS = (
    "company",
    "website",
    "domain",
    "job_post_url",
    "contact_name",
    "title",
    "linkedin_url",
    "email",
    "email_status",
    "phone",
    "source",
    "evidence_url",
    "verified_by",
    "status",
    "reject_reason",
    "created_at",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_icp_config(config_path: str | Path) -> dict[str, Any]:
    path = Path(config_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("ICP config must be a JSON object.")
    return data


def evaluate_company_checks(candidate: CandidateRecord, config: dict[str, Any]) -> list[str]:
    """Run deterministic pre-enrichment filters (0 paid credits). Returns list of reject reasons."""
    reasons: list[str] = []
    haystack = " ".join(
        [
            candidate.company,
            candidate.industry_text,
            candidate.job_title,
        ]
    ).lower()

    # 1. Company exists / domain or website present
    if not candidate.company.strip() or (not candidate.domain.strip() and not candidate.website.strip()):
        reasons.append("company_missing_domain")

    # 2. Exclusions (hard stop)
    for kw in config.get("exclude_keywords") or []:
        term = str(kw).strip().lower()
        if term and term in haystack:
            reasons.append("excluded_industry")
            break

    # 3. Location check (when populated)
    target_location = str(config.get("location") or "").strip().lower()
    if target_location and candidate.location.strip():
        loc = candidate.location.lower()
        us_aliases = ("united states", "usa", "u.s.", "us", "remote - us", "austin", "new york", "san francisco", "boston", "chicago", "seattle", "texas", "california")
        if target_location == "united states":
            if not any(alias in loc for alias in us_aliases):
                reasons.append("wrong_location")
        elif target_location not in loc:
            reasons.append("wrong_location")

    # 4. Employee count range (when populated)
    emp_min = config.get("employees_min")
    emp_max = config.get("employees_max")
    if candidate.employee_count is not None:
        if emp_min is not None and candidate.employee_count < int(emp_min):
            reasons.append("headcount_out_of_range")
        elif emp_max is not None and candidate.employee_count > int(emp_max):
            reasons.append("headcount_out_of_range")

    # 5. Sales department size (when populated)
    sales_min = config.get("sales_employees_min")
    sales_max = config.get("sales_employees_max")
    if candidate.sales_count is not None:
        if sales_min is not None and candidate.sales_count < int(sales_min):
            reasons.append("sales_team_too_large")
        elif sales_max is not None and candidate.sales_count > int(sales_max):
            reasons.append("sales_team_too_large")

    # 6. Decision-maker title check (when title is populated)
    allowed_titles = [str(t).strip().lower() for t in (config.get("decision_maker_titles") or []) if str(t).strip()]
    if allowed_titles and candidate.title.strip():
        title_lower = candidate.title.lower()
        if not any(t in title_lower for t in allowed_titles):
            reasons.append("title_mismatch")

    return reasons


def evaluate_final_five_checks(row: dict[str, Any], config: dict[str, Any]) -> tuple[bool, str]:
    """Enforce the 5 honest validation checks before marking a lead 'valid'."""
    if not str(row.get("company") or "").strip():
        return False, "company_missing"
    if row.get("pre_reject_reason"):
        return False, str(row["pre_reject_reason"])
    if not str(row.get("evidence_url") or row.get("job_post_url") or "").strip():
        return False, "missing_evidence_url"

    require_verified = bool(config.get("require_verified_email", True))
    email = str(row.get("email") or "").strip()
    email_status = str(row.get("email_status") or "").strip().lower()
    if email_status == "credits_exhausted":
        return False, "credits_exhausted"
    if not email:
        return False, "missing_email"
    if require_verified and email_status != "verified":
        return False, "email_unverified"
    if not str(row.get("source") or "").strip():
        return False, "missing_source"
    return True, ""


def save_candidate_company(db_target: DatabaseTarget, candidate: CandidateRecord, status: str, reject_reason: str) -> None:
    domain = normalize_domain(candidate.domain or candidate.website)
    if not domain:
        return
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO candidate_companies (
                   company, domain, job_post_url, job_title, location, source,
                   posted_at, employee_count, sales_count, industry_text,
                   status, reject_reason, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(domain) DO UPDATE SET
                   status = excluded.status,
                   reject_reason = excluded.reject_reason""",
            (
                candidate.company.strip(),
                domain,
                candidate.job_post_url,
                candidate.job_title,
                candidate.location,
                candidate.source,
                candidate.posted_at or None,
                candidate.employee_count,
                candidate.sales_count,
                candidate.industry_text,
                status,
                reject_reason,
                _now_iso(),
            ),
        )


def save_contact_lead(db_target: DatabaseTarget, row: dict[str, Any]) -> None:
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO contact_leads (
                   company, website, domain, job_post_url, contact_name, title,
                   linkedin_url, email, email_status, phone, source, evidence_url,
                   verified_by, status, reject_reason, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                str(row.get("company") or ""),
                str(row.get("website") or ""),
                str(row.get("domain") or ""),
                str(row.get("job_post_url") or ""),
                str(row.get("contact_name") or ""),
                str(row.get("title") or ""),
                str(row.get("linkedin_url") or ""),
                str(row.get("email") or ""),
                str(row.get("email_status") or "unknown"),
                str(row.get("phone") or ""),
                str(row.get("source") or ""),
                str(row.get("evidence_url") or ""),
                str(row.get("verified_by") or ""),
                str(row.get("status") or "rejected"),
                str(row.get("reject_reason") or ""),
                str(row.get("created_at") or _now_iso()),
            ),
        )


def load_existing_contact_keys(db_target: DatabaseTarget) -> tuple[set[str], set[str], set[str]]:
    with database(db_target) as connection:
        rows = connection.execute("SELECT domain, email, phone FROM contact_leads").fetchall()
    domains = {str(r["domain"]).strip().lower() for r in rows if r["domain"]}
    emails = {str(r["email"]).strip().lower() for r in rows if r["email"]}
    phones = {str(r["phone"]).strip() for r in rows if r["phone"]}
    return domains, emails, phones


def run_contact_lead_batch(
    candidates: list[CandidateRecord],
    config: dict[str, Any],
    *,
    db_target: DatabaseTarget | None = None,
    requested_limit: int = 25,
    dry_run: bool = False,
    use_email_sleuth: bool = False,
    skip_mobile_enrichment: bool | None = None,
    max_credits: int | None = None,
    hunter_api_key: str | None = None,
    apollo_api_key: str | None = None,
    mx_lookup: MXLookup | None = None,
    transport: HttpJSON | None = None,
    sleuth_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run dedupe, local filters, email waterfall, and 5 honest checks. Never pads counts."""
    budget = CreditBudget(
        max_credits=int(max_credits if max_credits is not None else config.get("max_credits_per_run", 25))
    )
    skip_mobile = (
        bool(config.get("skip_mobile_enrichment", True))
        if skip_mobile_enrichment is None
        else skip_mobile_enrichment
    )
    seen_domains: set[str] = set()
    seen_emails: set[str] = set()
    seen_phones: set[str] = set()
    if db_target is not None:
        seen_domains, seen_emails, seen_phones = load_existing_contact_keys(db_target)

    valid_rows: list[dict[str, Any]] = []
    rejected_rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    drop_counts: Counter[str] = Counter()

    for candidate in candidates:
        domain = normalize_domain(candidate.domain or candidate.website)
        email_key = candidate.email.strip().lower()
        phone_key = candidate.phone.strip()

        # Dedupe by domain / email / phone
        if (email_key and email_key in seen_emails) or (phone_key and phone_key in seen_phones) or (domain and domain in seen_domains and not email_key):
            row = _build_row(candidate, domain=domain, status="rejected", reject_reason="duplicate")
            rejected_rows.append(row)
            drop_counts["duplicate"] += 1
            if db_target is not None and not dry_run:
                save_contact_lead(db_target, row)
            continue

        pre_reasons = evaluate_company_checks(candidate, config)
        if pre_reasons:
            primary_reason = pre_reasons[0]
            if db_target is not None and not dry_run:
                save_candidate_company(db_target, candidate, "rejected", primary_reason)
            row = _build_row(candidate, domain=domain, status="rejected", reject_reason=primary_reason)
            rejected_rows.append(row)
            drop_counts[primary_reason] += 1
            if db_target is not None and not dry_run:
                save_contact_lead(db_target, row)
            continue

        if db_target is not None and not dry_run:
            save_candidate_company(db_target, candidate, "shortlisted", "")

        # Skip live enrichment during dry_run if no email is already verified
        if dry_run:
            enriched = {
                "email": candidate.email,
                "email_status": candidate.email_status,
                "verified_by": candidate.verified_by,
                "source": candidate.source,
                "warnings": [],
            }
        else:
            kwargs: dict[str, Any] = {
                "full_name": candidate.contact_name,
                "domain": domain,
                "existing_email": candidate.email,
                "existing_status": candidate.email_status,
                "titles": [str(t) for t in (config.get("decision_maker_titles") or [])],
                "budget": budget,
                "use_email_sleuth": use_email_sleuth,
                "skip_mobile_enrichment": skip_mobile,
                "hunter_api_key": hunter_api_key,
                "apollo_api_key": apollo_api_key,
                "mx_lookup": mx_lookup,
                "transport": transport,
            }
            if sleuth_fn is not None:
                kwargs["sleuth_fn"] = sleuth_fn
            enriched = resolve_verified_email(**kwargs)
            warnings.extend(enriched.get("warnings") or [])

        merged = _build_row(
            candidate,
            domain=domain,
            email=str(enriched.get("email") or candidate.email),
            email_status=str(enriched.get("email_status") or candidate.email_status),
            verified_by=str(enriched.get("verified_by") or candidate.verified_by),
            source=str(enriched.get("source") or candidate.source),
            phone=str(enriched.get("phone") or candidate.phone),
            contact_name=str(enriched.get("contact_name") or candidate.contact_name),
            title=str(enriched.get("title") or candidate.title),
            linkedin_url=str(enriched.get("linkedin_url") or candidate.linkedin_url),
        )
        passed, reason = evaluate_final_five_checks(merged, config)
        merged["status"] = "valid" if passed else "rejected"
        merged["reject_reason"] = "" if passed else reason

        if domain:
            seen_domains.add(domain)
        if merged["email"]:
            seen_emails.add(str(merged["email"]).lower())
        if merged["phone"]:
            seen_phones.add(str(merged["phone"]))

        if db_target is not None and not dry_run:
            save_contact_lead(db_target, merged)

        if passed:
            valid_rows.append(merged)
            if len(valid_rows) >= requested_limit:
                break
        else:
            rejected_rows.append(merged)
            drop_counts[reason] += 1

    return {
        "requested": requested_limit,
        "processed": len(valid_rows) + len(rejected_rows),
        "valid_count": len(valid_rows),
        "rejected_count": len(rejected_rows),
        "drop_reasons": dict(drop_counts.most_common()),
        "credits_used": budget.used_credits,
        "credits_remaining": budget.remaining,
        "warnings": sorted(set(warnings)),
        "valid": valid_rows,
        "rejected": rejected_rows,
    }


def _build_row(
    candidate: CandidateRecord,
    *,
    domain: str = "",
    email: str | None = None,
    email_status: str | None = None,
    verified_by: str | None = None,
    source: str | None = None,
    phone: str | None = None,
    contact_name: str | None = None,
    title: str | None = None,
    linkedin_url: str | None = None,
    status: str = "rejected",
    reject_reason: str = "",
) -> dict[str, Any]:
    return {
        "company": candidate.company,
        "website": candidate.website or (f"https://{domain}" if domain else ""),
        "domain": domain or candidate.domain,
        "job_post_url": candidate.job_post_url,
        "contact_name": contact_name if contact_name is not None else candidate.contact_name,
        "title": title if title is not None else candidate.title,
        "linkedin_url": linkedin_url if linkedin_url is not None else candidate.linkedin_url,
        "email": email if email is not None else candidate.email,
        "email_status": email_status if email_status is not None else candidate.email_status,
        "phone": phone if phone is not None else candidate.phone,
        "source": source if source is not None else candidate.source,
        "evidence_url": candidate.evidence_url or candidate.job_post_url or candidate.website,
        "verified_by": verified_by if verified_by is not None else candidate.verified_by,
        "status": status,
        "reject_reason": reject_reason,
        "created_at": _now_iso(),
    }


def export_leads_csv(rows: list[dict[str, Any]], output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CONTACT_LEAD_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path
