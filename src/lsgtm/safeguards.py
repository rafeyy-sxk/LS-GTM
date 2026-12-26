from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable

from lsgtm.controls import get_controls, log_alert, update_controls
from lsgtm.db import DatabaseTarget, database
from lsgtm.dnsutil import lookup_a, lookup_txt, reverse_ipv4
from lsgtm.repository import normalize_domain

REPLY_CLASSES = (
    "INTERESTED",
    "OBJECTION",
    "OUT_OF_OFFICE",
    "NOT_INTERESTED",
    "UNSUBSCRIBE",
    "BOUNCE",
)
SUPPRESSION_REASONS = ("UNSUBSCRIBE", "BOUNCE", "MANUAL")
DNSLookup = Callable[[str], list[str]]
BlacklistCheck = Callable[[str], dict[str, object]]

_UNSUBSCRIBE_RE = re.compile(
    r"\b(unsubscribe|remove me|opt[\s-]?out|stop emailing|do not contact|take me off)\b",
    re.IGNORECASE,
)
_BOUNCE_RE = re.compile(
    r"\b(mailer-daemon|undeliverable|delivery status notification|address not found|"
    r"user unknown|mailbox unavailable|hard bounce|550\s|5\.1\.1)\b",
    re.IGNORECASE,
)
_OOO_RE = re.compile(
    r"\b(out of office|ooo|automatic reply|auto-reply|on vacation|away from (?:the )?office|"
    r"currently away|limited access to email)\b",
    re.IGNORECASE,
)
_NOT_INTERESTED_RE = re.compile(
    r"\b(not interested|no thanks|no thank you|pass for now|don't need|do not need|"
    r"not a fit|not looking)\b",
    re.IGNORECASE,
)
_OBJECTION_RE = re.compile(
    r"\b(too expensive|budget|already have|already using|locked in|timing|bad time|"
    r"next quarter|not right now|send pricing|how much)\b",
    re.IGNORECASE,
)
_INTERESTED_RE = re.compile(
    r"\b(interested|let's talk|lets talk|book a call|schedule|demo|sounds good|"
    r"would love to|tell me more|yes please|happy to chat)\b",
    re.IGNORECASE,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now().isoformat()


def _normalize_email(value: str) -> str:
    return value.strip().lower()


def _extract_domain(email: str) -> str:
    clean = _normalize_email(email)
    if "@" not in clean:
        return ""
    return normalize_domain(clean.split("@", 1)[1])


# ---------------------------------------------------------------------------
# 1. Reply Triage & Global DNC Suppression (Agent 4 / webhook handler)
# ---------------------------------------------------------------------------


def classify_reply(
    subject: str = "",
    body: str = "",
    *,
    event_type: str = "reply",
    is_hard_bounce: bool = False,
) -> str:
    text = f"{subject}\n{body}".strip()
    kind = event_type.strip().lower()
    if kind in {"bounce", "hard_bounce", "soft_bounce"} or is_hard_bounce or _BOUNCE_RE.search(text):
        return "BOUNCE"
    if kind == "unsubscribe" or _UNSUBSCRIBE_RE.search(text):
        return "UNSUBSCRIBE"
    if _OOO_RE.search(text):
        return "OUT_OF_OFFICE"
    if _NOT_INTERESTED_RE.search(text):
        return "NOT_INTERESTED"
    if _INTERESTED_RE.search(text):
        return "INTERESTED"
    if _OBJECTION_RE.search(text):
        return "OBJECTION"
    return "OBJECTION"


def add_suppression(
    db_target: DatabaseTarget,
    *,
    email: str = "",
    domain: str = "",
    reason: str = "MANUAL",
    source_lead_id: int | None = None,
    detail: str = "",
) -> int:
    clean_reason = reason.strip().upper()
    if clean_reason not in SUPPRESSION_REASONS:
        raise ValueError(
            f"Suppression reason must be one of: {', '.join(SUPPRESSION_REASONS)}."
        )
    clean_email = _normalize_email(email)
    clean_domain = normalize_domain(domain) if domain.strip() else _extract_domain(clean_email)
    if not clean_email and not clean_domain:
        raise ValueError("Provide an email or domain to add to suppression_list.")

    with database(db_target) as connection:
        if clean_email:
            existing = connection.execute(
                "SELECT id FROM suppression_list WHERE email = ?", (clean_email,)
            ).fetchone()
            if existing is not None:
                return int(existing["id"])
        else:
            existing = connection.execute(
                "SELECT id FROM suppression_list WHERE email IS NULL AND domain = ?",
                (clean_domain,),
            ).fetchone()
            if existing is not None:
                return int(existing["id"])

        cursor = connection.execute(
            """INSERT INTO suppression_list
               (email, domain, reason, source_lead_id, detail, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                clean_email or None,
                clean_domain or None,
                clean_reason,
                source_lead_id,
                detail.strip(),
                _now_iso(),
            ),
        )
        return int(cursor.lastrowid)


def is_suppressed(
    db_target: DatabaseTarget, *, email: str = "", domain: str = ""
) -> bool:
    clean_email = _normalize_email(email)
    clean_domain = normalize_domain(domain) if domain.strip() else _extract_domain(clean_email)
    if not clean_email and not clean_domain:
        return False
    with database(db_target) as connection:
        if clean_email:
            row = connection.execute(
                """SELECT 1 FROM suppression_list
                   WHERE email = ? OR (email IS NULL AND domain = ?)
                   LIMIT 1""",
                (clean_email, clean_domain or "__none__"),
            ).fetchone()
            return row is not None
        row = connection.execute(
            "SELECT 1 FROM suppression_list WHERE email IS NULL AND domain = ? LIMIT 1",
            (clean_domain,),
        ).fetchone()
        return row is not None


def list_suppressions(
    db_target: DatabaseTarget, *, limit: int = 100
) -> list[dict[str, object]]:
    bounded_limit = min(max(limit, 1), 500)
    with database(db_target) as connection:
        rows = connection.execute(
            "SELECT * FROM suppression_list ORDER BY id DESC LIMIT ?", (bounded_limit,)
        ).fetchall()
    return [dict(row) for row in rows]


def pause_or_cancel_sequence(
    db_target: DatabaseTarget,
    lead_id: int,
    *,
    status: str = "paused",
    reason: str = "",
) -> int:
    if status not in {"paused", "cancelled"}:
        raise ValueError("Sequence stop status must be paused or cancelled.")
    timestamp = _now_iso()
    with database(db_target) as connection:
        updated = connection.execute(
            """UPDATE sequence_steps
               SET status = ?, pause_reason = ?, updated_at = ?
               WHERE lead_id = ? AND status = 'pending'""",
            (status, reason.strip(), timestamp, lead_id),
        )
        connection.execute(
            "UPDATE leads SET sequence_status = ?, updated_at = ? WHERE id = ?",
            (status, timestamp, lead_id),
        )
        return int(updated.rowcount)


def handle_reply_event(
    db_target: DatabaseTarget,
    *,
    sender_email: str,
    subject: str = "",
    body: str = "",
    lead_id: int | None = None,
    event_type: str = "reply",
    is_hard_bounce: bool = False,
) -> dict[str, object]:
    clean_email = _normalize_email(sender_email)
    if not clean_email:
        raise ValueError("sender_email is required.")
    sender_domain = _extract_domain(clean_email)
    classification = classify_reply(
        subject, body, event_type=event_type, is_hard_bounce=is_hard_bounce
    )
    hard_bounce = bool(
        is_hard_bounce
        or event_type.strip().lower() == "hard_bounce"
        or (classification == "BOUNCE" and event_type.strip().lower() != "soft_bounce")
    )

    timestamp = _now_iso()
    resolved_lead_id = lead_id
    with database(db_target) as connection:
        if resolved_lead_id is None:
            matched = connection.execute(
                "SELECT id FROM leads WHERE LOWER(email) = ? ORDER BY id DESC LIMIT 1",
                (clean_email,),
            ).fetchone()
            if matched is not None:
                resolved_lead_id = int(matched["id"])

    should_suppress = classification == "UNSUBSCRIBE" or hard_bounce
    step_target_status = "cancelled" if (should_suppress or classification == "NOT_INTERESTED") else "paused"
    steps_affected = 0
    action_parts: list[str] = []

    if resolved_lead_id is not None:
        steps_affected = pause_or_cancel_sequence(
            db_target,
            resolved_lead_id,
            status=step_target_status,
            reason=f"Reply triage: {classification}",
        )
        action_parts.append(f"sequence_{step_target_status} ({steps_affected} steps)")
        with database(db_target) as connection:
            connection.execute(
                """UPDATE leads
                   SET last_reply_class = ?, last_replied_at = ?, updated_at = ?
                   WHERE id = ?""",
                (classification, timestamp, timestamp, resolved_lead_id),
            )
            if should_suppress:
                connection.execute(
                    "UPDATE leads SET do_not_contact = ?, updated_at = ? WHERE id = ?",
                    (True, timestamp, resolved_lead_id),
                )
            connection.execute(
                """INSERT INTO activities (lead_id, activity_type, note, created_at)
                   VALUES (?, ?, ?, ?)""",
                (
                    resolved_lead_id,
                    "reply_triage",
                    f"{classification}: {', '.join(action_parts) or 'logged'}",
                    timestamp,
                ),
            )

    suppression_id: int | None = None
    if should_suppress:
        suppression_reason = "UNSUBSCRIBE" if classification == "UNSUBSCRIBE" else "BOUNCE"
        suppression_id = add_suppression(
            db_target,
            email=clean_email,
            domain=sender_domain,
            reason=suppression_reason,
            source_lead_id=resolved_lead_id,
            detail=f"Auto-added from {classification} reply event",
        )
        action_parts.append(f"added_to_suppression_list:{suppression_reason}")

    with database(db_target) as connection:
        cursor = connection.execute(
            """INSERT INTO reply_events (
                   lead_id, sender_email, sender_domain, classification,
                   subject, body, event_type, is_hard_bounce, action_taken, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                resolved_lead_id,
                clean_email,
                sender_domain,
                classification,
                subject.strip(),
                body.strip(),
                event_type.strip().lower(),
                hard_bounce,
                "; ".join(action_parts) or "logged",
                timestamp,
            ),
        )
        event_id = int(cursor.lastrowid)

    return {
        "event_id": event_id,
        "lead_id": resolved_lead_id,
        "sender_email": clean_email,
        "classification": classification,
        "is_hard_bounce": hard_bounce,
        "sequence_status": step_target_status if resolved_lead_id is not None else None,
        "steps_affected": steps_affected,
        "suppressed": suppression_id is not None,
        "suppression_id": suppression_id,
    }


# ---------------------------------------------------------------------------
# 2. Re-Audit Cooldown Window (Agent 1 / DB)
# ---------------------------------------------------------------------------


def apply_reaudit_cooldown(
    db_target: DatabaseTarget,
    *,
    company_id: int | None = None,
    lead_id: int | None = None,
    days: int | None = None,
    reason: str = "",
) -> str:
    if company_id is None and lead_id is None:
        raise ValueError("Provide company_id or lead_id to apply a cooldown.")
    controls = get_controls(db_target)
    cooldown_days = int(days if days is not None else controls["reaudit_cooldown_days"])
    if cooldown_days < 1:
        raise ValueError("Cooldown days must be at least 1.")
    next_eligible_at = (_now() + timedelta(days=cooldown_days)).isoformat()
    timestamp = _now_iso()

    with database(db_target) as connection:
        target_company_id = company_id
        if lead_id is not None:
            lead = connection.execute(
                "SELECT company_id FROM leads WHERE id = ?", (lead_id,)
            ).fetchone()
            if lead is None:
                raise ValueError(f"Lead {lead_id} was not found.")
            target_company_id = int(lead["company_id"])
            connection.execute(
                "UPDATE leads SET next_eligible_at = ?, updated_at = ? WHERE id = ?",
                (next_eligible_at, timestamp, lead_id),
            )
            if reason.strip():
                connection.execute(
                    """INSERT INTO activities (lead_id, activity_type, note, created_at)
                       VALUES (?, ?, ?, ?)""",
                    (
                        lead_id,
                        "cooldown_applied",
                        f"Locked out for {cooldown_days} days until {next_eligible_at}: {reason.strip()}",
                        timestamp,
                    ),
                )
        if target_company_id is not None:
            updated = connection.execute(
                "UPDATE companies SET next_eligible_at = ? WHERE id = ?",
                (next_eligible_at, target_company_id),
            )
            if updated.rowcount == 0:
                raise ValueError(f"Company {target_company_id} was not found.")
    return next_eligible_at


def check_discovery_eligibility(
    db_target: DatabaseTarget, *, domain: str = "", email: str = ""
) -> dict[str, object]:
    clean_email = _normalize_email(email)
    clean_domain = normalize_domain(domain) if domain.strip() else _extract_domain(clean_email)
    if is_suppressed(db_target, email=clean_email, domain=clean_domain):
        return {
            "eligible": False,
            "reason": "suppressed_dnc",
            "next_eligible_at": None,
        }

    current_time = _now()
    with database(db_target) as connection:
        if clean_domain:
            company = connection.execute(
                "SELECT next_eligible_at FROM companies WHERE domain = ?", (clean_domain,)
            ).fetchone()
            if company is not None and company["next_eligible_at"]:
                eligible_at = datetime.fromisoformat(str(company["next_eligible_at"]))
                if eligible_at > current_time:
                    return {
                        "eligible": False,
                        "reason": "cooldown_active",
                        "next_eligible_at": str(company["next_eligible_at"]),
                    }
        if clean_email:
            lead = connection.execute(
                """SELECT next_eligible_at FROM leads
                   WHERE LOWER(email) = ? AND next_eligible_at IS NOT NULL
                   ORDER BY next_eligible_at DESC LIMIT 1""",
                (clean_email,),
            ).fetchone()
            if lead is not None and lead["next_eligible_at"]:
                eligible_at = datetime.fromisoformat(str(lead["next_eligible_at"]))
                if eligible_at > current_time:
                    return {
                        "eligible": False,
                        "reason": "cooldown_active",
                        "next_eligible_at": str(lead["next_eligible_at"]),
                    }
    return {"eligible": True, "reason": "ok", "next_eligible_at": None}


def check_outreach_eligibility(db_target: DatabaseTarget, lead_id: int) -> dict[str, object]:
    controls = get_controls(db_target)
    if controls["outreach_mode"] == "PAUSED":
        return {"eligible": False, "reason": "outreach_paused"}
    with database(db_target) as connection:
        row = connection.execute(
            """SELECT leads.email, leads.do_not_contact, leads.sequence_status,
                      companies.domain AS company_domain
               FROM leads JOIN companies ON companies.id = leads.company_id
               WHERE leads.id = ?""",
            (lead_id,),
        ).fetchone()
    if row is None:
        raise ValueError(f"Lead {lead_id} was not found.")
    if row["do_not_contact"]:
        return {"eligible": False, "reason": "do_not_contact"}
    if is_suppressed(
        db_target,
        email=str(row["email"] or ""),
        domain=str(row["company_domain"] or ""),
    ):
        return {"eligible": False, "reason": "suppressed_dnc"}
    if str(row["sequence_status"]) in {"paused", "cancelled"}:
        return {"eligible": False, "reason": f"sequence_{row['sequence_status']}"}
    return {"eligible": True, "reason": "ok"}


# ---------------------------------------------------------------------------
# 3. Hard Daily API Cost Circuit Breaker (Worker + Agent 5)
# ---------------------------------------------------------------------------


def check_cost_circuit_breaker(
    db_target: DatabaseTarget, *, budget_usd: Decimal | None = None
) -> dict[str, object]:
    controls = get_controls(db_target)
    if budget_usd is not None:
        cap = Decimal(str(budget_usd))
    else:
        env_raw = os.environ.get("DAILY_API_BUDGET_USD", "").strip()
        cap = Decimal(env_raw) if env_raw else Decimal(str(controls["daily_api_budget_usd"]))

    utc_day = _now().date().isoformat()
    with database(db_target) as connection:
        row = connection.execute(
            "SELECT spent_usd, reserved_usd FROM ai_daily_spend WHERE utc_day = ?",
            (utc_day,),
        ).fetchone()
    spent = Decimal(str(row["spent_usd"])) if row is not None else Decimal(0)
    reserved = Decimal(str(row["reserved_usd"])) if row is not None else Decimal(0)
    total_spend = spent + reserved
    tripped = total_spend >= cap

    if tripped and controls["discovery_enabled"]:
        update_controls(db_target, {"discovery_enabled": False})
        log_alert(
            db_target,
            "cost_circuit_breaker",
            f"Daily API budget cap reached (${total_spend:.2f} / ${cap:.2f}); discovery_enabled set to false.",
            severity="critical",
            details={
                "utc_day": utc_day,
                "daily_spend_usd": float(spent),
                "reserved_usd": float(reserved),
                "budget_cap_usd": float(cap),
            },
        )
    return {
        "utc_day": utc_day,
        "daily_spend_usd": float(spent),
        "reserved_usd": float(reserved),
        "budget_cap_usd": float(cap),
        "tripped": tripped,
        "discovery_enabled": False if tripped else bool(controls["discovery_enabled"]),
    }


# ---------------------------------------------------------------------------
# 4. Domain Deliverability Check (Agent 5 daily cron)
# ---------------------------------------------------------------------------


def default_dns_txt_lookup(name: str) -> list[str]:
    return lookup_txt(name)


def _dnsbl_listed(records: list[str]) -> bool:
    for record in records:
        if record.startswith("127.0.0.") and record not in {"127.0.0.0", "127.0.0.1"}:
            return True
        if record.startswith("127.0.1."):
            return True
    return False


def default_blacklist_check(domain: str) -> dict[str, object]:
    listed_on: list[str] = []
    domain_lists = ("dbl.spamhaus.org", "multi.surbl.org")
    for bl in domain_lists:
        records = lookup_a(f"{domain}.{bl}")
        if _dnsbl_listed(records):
            listed_on.append(bl)
    for ip in lookup_a(domain):
        reversed_ip = reverse_ipv4(ip)
        if not reversed_ip:
            continue
        for bl in ("zen.spamhaus.org", "bl.spamcop.net"):
            records = lookup_a(f"{reversed_ip}.{bl}")
            if _dnsbl_listed(records):
                listed_on.append(f"{bl}:{ip}")
    status = "listed" if listed_on else "clean"
    return {
        "domain": domain,
        "listed": bool(listed_on),
        "status": status,
        "lists": listed_on,
    }


def upsert_sending_domain(
    db_target: DatabaseTarget,
    domain: str,
    *,
    dkim_selector: str = "default",
    sent_count: int = 0,
    bounce_count: int = 0,
) -> dict[str, object]:
    clean_domain = normalize_domain(domain)
    if not clean_domain:
        raise ValueError("A valid sending domain is required.")
    if sent_count < 0 or bounce_count < 0:
        raise ValueError("sent_count and bounce_count cannot be negative.")
    selector = dkim_selector.strip() or "default"
    bounce_rate = (
        Decimal(bounce_count) / Decimal(sent_count) if sent_count > 0 else Decimal(0)
    )
    timestamp = _now_iso()
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO sending_domains (
                   domain, dkim_selector, sent_count, bounce_count, bounce_rate,
                   created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(domain) DO UPDATE SET
                   dkim_selector = excluded.dkim_selector,
                   sent_count = excluded.sent_count,
                   bounce_count = excluded.bounce_count,
                   bounce_rate = excluded.bounce_rate,
                   updated_at = excluded.updated_at""",
            (
                clean_domain,
                selector,
                sent_count,
                bounce_count,
                str(bounce_rate.quantize(Decimal("0.0001"))),
                timestamp,
                timestamp,
            ),
        )
        row = connection.execute(
            "SELECT * FROM sending_domains WHERE domain = ?", (clean_domain,)
        ).fetchone()
    return dict(row)


def list_sending_domains(db_target: DatabaseTarget) -> list[dict[str, object]]:
    with database(db_target) as connection:
        rows = connection.execute(
            "SELECT * FROM sending_domains ORDER BY domain"
        ).fetchall()
    return [dict(row) for row in rows]


def run_domain_deliverability_checks(
    db_target: DatabaseTarget,
    *,
    dns_lookup: DNSLookup | None = None,
    blacklist_check: BlacklistCheck | None = None,
) -> dict[str, object]:
    lookup = dns_lookup or default_dns_txt_lookup
    bl_check = blacklist_check or default_blacklist_check
    controls = get_controls(db_target)
    max_bounce_rate = Decimal(str(controls["max_bounce_rate"]))
    domains = list_sending_domains(db_target)
    checked_at = _now_iso()

    results: list[dict[str, object]] = []
    failures: list[str] = []

    for entry in domains:
        domain = str(entry["domain"])
        selector = str(entry["dkim_selector"] or "default")
        spf_records = lookup(domain)
        dkim_records = lookup(f"{selector}._domainkey.{domain}")
        dmarc_records = lookup(f"_dmarc.{domain}")

        spf_valid = any("v=spf1" in rec.lower() for rec in spf_records)
        dkim_valid = any("v=dkim1" in rec.lower() for rec in dkim_records)
        dmarc_valid = any("v=dmarc1" in rec.lower() for rec in dmarc_records)

        bl_result = bl_check(domain)
        bl_listed = bool(bl_result.get("listed", False))
        bl_status = str(bl_result.get("status", "unknown"))

        sent_count = int(entry.get("sent_count") or 0)
        bounce_count = int(entry.get("bounce_count") or 0)
        bounce_rate = (
            Decimal(bounce_count) / Decimal(sent_count) if sent_count > 0 else Decimal(0)
        ).quantize(Decimal("0.0001"))
        bounce_exceeded = sent_count > 0 and bounce_rate > max_bounce_rate

        reasons: list[str] = []
        if not spf_valid:
            reasons.append("missing_or_invalid_spf")
        if not dkim_valid:
            reasons.append(f"missing_or_invalid_dkim({selector})")
        if not dmarc_valid:
            reasons.append("missing_or_invalid_dmarc")
        if bl_listed:
            reasons.append(f"blacklisted({bl_status})")
        if bounce_exceeded:
            reasons.append(
                f"bounce_rate_exceeded({bounce_rate:.4f}>{max_bounce_rate:.4f})"
            )

        passed = len(reasons) == 0
        failure_reason = "; ".join(reasons)
        status = "healthy" if passed else "failing"
        if not passed:
            failures.append(f"{domain}: {failure_reason}")

        with database(db_target) as connection:
            connection.execute(
                """UPDATE sending_domains
                   SET spf_valid = ?, dkim_valid = ?, dmarc_valid = ?,
                       blacklist_status = ?, bounce_rate = ?, last_checked_at = ?,
                       last_failure_reason = ?, status = ?, updated_at = ?
                   WHERE domain = ?""",
                (
                    spf_valid,
                    dkim_valid,
                    dmarc_valid,
                    bl_status,
                    str(bounce_rate),
                    checked_at,
                    failure_reason,
                    status,
                    checked_at,
                    domain,
                ),
            )
            connection.execute(
                """INSERT INTO domain_health_checks (
                       domain, spf_valid, dkim_valid, dmarc_valid, blacklist_status,
                       bounce_rate, passed, failure_reason, checked_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    domain,
                    spf_valid,
                    dkim_valid,
                    dmarc_valid,
                    bl_status,
                    str(bounce_rate),
                    passed,
                    failure_reason,
                    checked_at,
                ),
            )

        results.append(
            {
                "domain": domain,
                "spf_valid": spf_valid,
                "dkim_valid": dkim_valid,
                "dmarc_valid": dmarc_valid,
                "blacklist_status": bl_status,
                "bounce_rate": float(bounce_rate),
                "passed": passed,
                "failure_reason": failure_reason,
            }
        )

    paused = False
    if failures:
        pause_reason = f"Domain deliverability check failed: {' | '.join(failures)}"
        update_controls(
            db_target,
            {"outreach_mode": "PAUSED", "pause_reason": pause_reason},
        )
        log_alert(
            db_target,
            "domain_health",
            pause_reason,
            severity="critical",
            details={"failures": failures, "checked_at": checked_at},
        )
        paused = True

    return {
        "checked_at": checked_at,
        "domains_checked": len(results),
        "all_passed": not failures,
        "outreach_paused": paused,
        "results": results,
    }
