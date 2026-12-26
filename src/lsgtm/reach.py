from __future__ import annotations

from datetime import datetime, timezone

from lsgtm.db import DatabaseTarget, database
from lsgtm.repository import get_lead, search_leads
from lsgtm.site_audit import audit_lead_website
from lsgtm.templates import call_script, linkedin_note, render_template


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _vars(lead: dict[str, object], missing: str = "") -> dict[str, str]:
    name = str(lead.get("contact_name") or "there")
    return {
        "first_name": name.split()[0],
        "company": str(lead.get("company_name") or "your team"),
        "service": str(lead.get("service_interest") or "automation"),
        "missing": missing or "a few public gaps on the website",
    }


def create_linkedin_task(db_target: DatabaseTarget, lead_id: int, profile_url: str = "") -> dict[str, object]:
    lead = get_lead(db_target, lead_id)
    notes = linkedin_note(_vars(lead))
    timestamp = _now()
    with database(db_target) as connection:
        cursor = connection.execute(
            """INSERT INTO linkedin_tasks (lead_id, profile_url, connection_note, dm_text, status, updated_at)
               VALUES (?, ?, ?, ?, 'todo', ?)""",
            (lead_id, profile_url, notes["connection_note"], notes["dm"], timestamp),
        )
        task_id = int(cursor.lastrowid)
        row = connection.execute("SELECT * FROM linkedin_tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(row)


def list_linkedin_tasks(db_target: DatabaseTarget) -> list[dict[str, object]]:
    with database(db_target) as connection:
        rows = connection.execute("SELECT * FROM linkedin_tasks ORDER BY id DESC").fetchall()
    return [dict(row) for row in rows]


def update_linkedin_status(db_target: DatabaseTarget, task_id: int, status: str) -> dict[str, object]:
    if status not in {"todo", "copied", "sent", "accepted", "skipped"}:
        raise ValueError("Unknown LinkedIn task status.")
    with database(db_target) as connection:
        connection.execute(
            "UPDATE linkedin_tasks SET status = ?, updated_at = ? WHERE id = ?",
            (status, _now(), task_id),
        )
        row = connection.execute("SELECT * FROM linkedin_tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise ValueError("LinkedIn task was not found.")
    return dict(row)


def build_call_list(db_target: DatabaseTarget) -> list[dict[str, object]]:
    leads = search_leads(db_target, page=1, page_size=50)["leads"]
    tasks = []
    for lead in leads:
        if lead.get("do_not_contact"):
            continue
        detail = get_lead(db_target, int(lead["id"]))
        phone = ""
        missing = ""
        try:
            audit = audit_lead_website(db_target, int(lead["id"]))
        except Exception:
            audit = {"phones": [], "summary": ""}
        phones = audit.get("phones") or []
        phone = str(phones[0]) if phones else ""
        missing = str(audit.get("summary") or "")
        script = call_script(_vars(detail, missing))
        timestamp = _now()
        with database(db_target) as connection:
            existing = connection.execute(
                "SELECT id FROM call_tasks WHERE lead_id = ? AND status = 'todo'",
                (lead["id"],),
            ).fetchone()
            if existing is None:
                connection.execute(
                    """INSERT INTO call_tasks (lead_id, phone, script, outcome, status, updated_at)
                       VALUES (?, ?, ?, '', 'todo', ?)""",
                    (lead["id"], phone, script, timestamp),
                )
        tasks.append({"lead_id": lead["id"], "contact_name": lead["contact_name"], "phone": phone, "script": script})
    return tasks


def list_call_tasks(db_target: DatabaseTarget) -> list[dict[str, object]]:
    with database(db_target) as connection:
        rows = connection.execute("SELECT * FROM call_tasks ORDER BY id DESC").fetchall()
    return [dict(row) for row in rows]


def log_call_outcome(db_target: DatabaseTarget, task_id: int, outcome: str) -> dict[str, object]:
    if outcome not in {"no_answer", "callback", "interested", "not_interested", "wrong_number"}:
        raise ValueError("Unknown call outcome.")
    with database(db_target) as connection:
        connection.execute(
            "UPDATE call_tasks SET outcome = ?, status = 'done', updated_at = ? WHERE id = ?",
            (outcome, _now(), task_id),
        )
        row = connection.execute("SELECT * FROM call_tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise ValueError("Call task was not found.")
    return dict(row)


def draft_from_template(db_target: DatabaseTarget, lead_id: int, service_id: str = "voice_ai", signal_type: str = "pain") -> dict[str, str]:
    lead = get_lead(db_target, lead_id)
    return {"body": render_template(service_id, signal_type, _vars(lead)), "service_id": service_id}
