from __future__ import annotations

import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from lsgtm.db import database


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_domain(value: str) -> str:
    candidate = value.strip()
    if not candidate:
        return ""
    parsed = urlsplit(candidate if "://" in candidate else f"https://{candidate}")
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("Company domain must not contain an invalid port.") from error
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or port is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Company domain must be a hostname without path, port, or credentials.")
    try:
        return parsed.hostname.encode("idna").decode("ascii").lower()
    except UnicodeError as error:
        raise ValueError("Company domain is invalid.") from error


def validate_source_url(value: str) -> str:
    source_url = value.strip()
    parsed = urlsplit(source_url)
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("Evidence source URL contains an invalid port.") from error
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or any(character.isspace() for character in source_url)
    ):
        raise ValueError("Evidence source must be a valid public HTTP or HTTPS URL.")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Evidence source URL contains an invalid port.")
    return source_url


def add_company(db_path: str | Path, name: str, domain: str = "") -> int:
    clean_name = name.strip()
    clean_domain = normalize_domain(domain)
    if not clean_name:
        raise ValueError("Company name is required.")

    with database(db_path) as connection:
        if clean_domain:
            existing = connection.execute(
                "SELECT id FROM companies WHERE domain = ?", (clean_domain,)
            ).fetchone()
            if existing:
                return int(existing["id"])
        cursor = connection.execute(
            "INSERT INTO companies (name, domain, created_at) VALUES (?, ?, ?)",
            (clean_name, clean_domain or None, now()),
        )
        return int(cursor.lastrowid)


def add_lead(
    db_path: str | Path,
    company_id: int,
    contact_name: str,
    role: str,
    service_interest: str,
    email: str = "",
) -> int:
    if not contact_name.strip():
        raise ValueError("Contact name is required.")
    if not service_interest.strip():
        raise ValueError("Service interest is required.")
    timestamp = now()
    with database(db_path) as connection:
        company = connection.execute(
            "SELECT id FROM companies WHERE id = ?", (company_id,)
        ).fetchone()
        if company is None:
            raise ValueError(f"Company {company_id} was not found.")
        cursor = connection.execute(
            """INSERT INTO leads
               (company_id, contact_name, role, service_interest, email, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                company_id,
                contact_name.strip(),
                role.strip(),
                service_interest.strip(),
                email.strip(),
                timestamp,
                timestamp,
            ),
        )
        return int(cursor.lastrowid)


def add_lead_with_company(
    db_path: str | Path,
    company_name: str,
    company_domain: str,
    contact_name: str,
    role: str,
    service_interest: str,
    email: str = "",
) -> tuple[int, int]:
    clean_company_name = company_name.strip()
    clean_contact_name = contact_name.strip()
    clean_service_interest = service_interest.strip()
    clean_domain = normalize_domain(company_domain)
    if not clean_company_name:
        raise ValueError("Company name is required.")
    if not clean_contact_name:
        raise ValueError("Contact name is required.")
    if not clean_service_interest:
        raise ValueError("Service interest is required.")

    timestamp = now()
    with database(db_path) as connection:
        company = None
        if clean_domain:
            company = connection.execute(
                "SELECT id FROM companies WHERE domain = ?", (clean_domain,)
            ).fetchone()
        if company is None:
            cursor = connection.execute(
                "INSERT INTO companies (name, domain, created_at) VALUES (?, ?, ?)",
                (clean_company_name, clean_domain or None, timestamp),
            )
            company_id = int(cursor.lastrowid)
        else:
            company_id = int(company["id"])
        lead_cursor = connection.execute(
            """INSERT INTO leads
               (company_id, contact_name, role, service_interest, email, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                company_id,
                clean_contact_name,
                role.strip(),
                clean_service_interest,
                email.strip(),
                timestamp,
                timestamp,
            ),
        )
        return company_id, int(lead_cursor.lastrowid)


def add_evidence(
    db_path: str | Path,
    lead_id: int,
    claim: str,
    source_url: str,
    observed_at: str,
    verified: bool = False,
) -> int:
    if not claim.strip() or not source_url.strip() or not observed_at.strip():
        raise ValueError("Evidence claim, source URL, and observed date are required.")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", observed_at.strip()):
        raise ValueError("Evidence date must use YYYY-MM-DD format.")
    try:
        date.fromisoformat(observed_at.strip())
    except ValueError as error:
        raise ValueError("Evidence date must be a real calendar date.") from error
    clean_source_url = validate_source_url(source_url)
    with database(db_path) as connection:
        if connection.execute("SELECT id FROM leads WHERE id = ?", (lead_id,)).fetchone() is None:
            raise ValueError(f"Lead {lead_id} was not found.")
        cursor = connection.execute(
            """INSERT INTO evidence
               (lead_id, claim, source_url, observed_at, verified, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (lead_id, claim.strip(), clean_source_url, observed_at.strip(), verified, now()),
        )
        return int(cursor.lastrowid)


def get_lead(db_path: str | Path, lead_id: int) -> dict[str, object]:
    with database(db_path) as connection:
        row = connection.execute(
            """SELECT leads.*, companies.name AS company_name, companies.domain AS company_domain
               FROM leads JOIN companies ON companies.id = leads.company_id
               WHERE leads.id = ?""",
            (lead_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Lead {lead_id} was not found.")
        lead = dict(row)
        lead["evidence"] = [
            dict(evidence)
            for evidence in connection.execute(
                "SELECT * FROM evidence WHERE lead_id = ? ORDER BY id", (lead_id,)
            )
        ]
        lead["activities"] = [
            dict(activity)
            for activity in connection.execute(
                "SELECT * FROM activities WHERE lead_id = ? ORDER BY id", (lead_id,)
            )
        ]
        lead["drafts"] = [
            dict(draft)
            for draft in connection.execute(
                "SELECT * FROM drafts WHERE lead_id = ? ORDER BY id DESC", (lead_id,)
            )
        ]
        return lead


def list_leads(db_path: str | Path) -> list[dict[str, object]]:
    with database(db_path) as connection:
        rows = connection.execute(
            """SELECT leads.*, companies.name AS company_name
               FROM leads JOIN companies ON companies.id = leads.company_id
               ORDER BY leads.updated_at DESC, leads.id DESC"""
        ).fetchall()
        return [dict(row) for row in rows]


def list_companies(db_path: str | Path) -> list[dict[str, object]]:
    with database(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM companies ORDER BY LOWER(name), name"
        ).fetchall()
        return [dict(row) for row in rows]


def search_leads(
    db_path: str | Path,
    stage: str = "",
    qualification: str = "",
    query: str = "",
    page: int = 1,
    page_size: int = 25,
) -> dict[str, object]:
    if page < 1:
        raise ValueError("Page must be at least 1.")
    bounded_page_size = min(max(page_size, 1), 100)
    conditions: list[str] = []
    parameters: list[object] = []
    if stage:
        conditions.append("leads.stage = ?")
        parameters.append(stage)
    if qualification:
        conditions.append("leads.qualification = ?")
        parameters.append(qualification)
    if query.strip():
        conditions.append(
            """(LOWER(companies.name) LIKE LOWER(?) OR LOWER(leads.contact_name) LIKE LOWER(?)
               OR LOWER(leads.role) LIKE LOWER(?) OR LOWER(leads.email) LIKE LOWER(?))"""
        )
        search_pattern = f"%{query.strip()}%"
        parameters.extend([search_pattern] * 4)
    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    with database(db_path) as connection:
        total = connection.execute(
            f"""SELECT COUNT(*) FROM leads
                JOIN companies ON companies.id = leads.company_id {where_clause}""",
            parameters,
        ).fetchone()[0]
        if page > max(1, (total + bounded_page_size - 1) // bounded_page_size):
            return {
                "leads": [],
                "total": total,
                "page": page,
                "page_size": bounded_page_size,
            }
        rows = connection.execute(
            f"""SELECT leads.*, companies.name AS company_name
                FROM leads JOIN companies ON companies.id = leads.company_id
                {where_clause}
                ORDER BY leads.updated_at DESC, leads.id DESC
                LIMIT ? OFFSET ?""",
            [*parameters, bounded_page_size, (page - 1) * bounded_page_size],
        ).fetchall()
    return {
        "leads": [dict(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": bounded_page_size,
    }


def dashboard_summary(db_path: str | Path) -> dict[str, object]:
    with database(db_path) as connection:
        lead_count = connection.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
        company_count = connection.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
        stage_counts = {
            row["stage"]: row["count"]
            for row in connection.execute(
                "SELECT stage, COUNT(*) AS count FROM leads GROUP BY stage"
            )
        }
        pending_drafts = connection.execute(
            "SELECT COUNT(*) FROM drafts WHERE status = 'pending_review'"
        ).fetchone()[0]
        suppressed_count = connection.execute(
            "SELECT COUNT(*) FROM suppression_list"
        ).fetchone()[0]
        active_alerts = connection.execute(
            "SELECT COUNT(*) FROM system_alerts WHERE acknowledged = 0"
        ).fetchone()[0]
    return {
        "lead_count": lead_count,
        "company_count": company_count,
        "stage_counts": stage_counts,
        "pending_drafts": pending_drafts,
        "suppressed_count": suppressed_count,
        "active_alerts": active_alerts,
    }


def set_do_not_contact(db_path: str | Path, lead_id: int, suppressed: bool) -> None:
    with database(db_path) as connection:
        cursor = connection.execute(
            "UPDATE leads SET do_not_contact = ?, updated_at = ? WHERE id = ?",
            (suppressed, now(), lead_id),
        )
        if cursor.rowcount == 0:
            raise ValueError(f"Lead {lead_id} was not found.")


def add_activity(db_path: str | Path, lead_id: int, activity_type: str, note: str) -> int:
    if not activity_type.strip() or not note.strip():
        raise ValueError("Activity type and note are required.")
    with database(db_path) as connection:
        if connection.execute("SELECT id FROM leads WHERE id = ?", (lead_id,)).fetchone() is None:
            raise ValueError(f"Lead {lead_id} was not found.")
        cursor = connection.execute(
            "INSERT INTO activities (lead_id, activity_type, note, created_at) VALUES (?, ?, ?, ?)",
            (lead_id, activity_type.strip(), note.strip(), now()),
        )
        return int(cursor.lastrowid)


def list_drafts(
    db_path: str | Path, status: str = "", limit: int = 100
) -> list[dict[str, object]]:
    bounded_limit = min(max(limit, 1), 200)
    with database(db_path) as connection:
        if status:
            return [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM drafts WHERE status = ? ORDER BY id DESC LIMIT ?",
                    (status, bounded_limit),
                ).fetchall()
            ]
        return [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM drafts ORDER BY id DESC LIMIT ?", (bounded_limit,)
            ).fetchall()
        ]
