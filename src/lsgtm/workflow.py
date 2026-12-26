from __future__ import annotations

from pathlib import Path

from lsgtm.assist import generate_ollama_draft
from lsgtm.channels import CHANNEL_IDS as CHANNELS
from lsgtm.db import database
from lsgtm.repository import get_lead, now
from lsgtm.safeguards import is_suppressed

ALLOWED_STAGES = {"new", "researching", "qualified", "proposal", "won", "lost"}
STAGE_TRANSITIONS = {
    "new": {"researching", "lost"},
    "researching": {"qualified", "lost"},
    "qualified": {"proposal", "lost"},
    "proposal": {"won", "lost"},
    "won": set(),
    "lost": set(),
}


def transition_lead(db_path: str | Path, lead_id: int, new_stage: str) -> None:
    if new_stage not in ALLOWED_STAGES:
        raise ValueError(f"Unknown pipeline stage: {new_stage}.")
    with database(db_path) as connection:
        row = connection.execute(
            "SELECT stage, qualification FROM leads WHERE id = ?", (lead_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Lead {lead_id} was not found.")
        old_stage = row["stage"]
        if new_stage not in STAGE_TRANSITIONS[old_stage]:
            raise ValueError(f"Cannot move a lead from {old_stage} to {new_stage}.")
        if new_stage == "qualified" and row["qualification"] != "qualified":
            raise ValueError("Record a qualified decision and reason before moving this lead.")
        connection.execute(
            "UPDATE leads SET stage = ?, updated_at = ? WHERE id = ?",
            (new_stage, now(), lead_id),
        )
        connection.execute(
            "INSERT INTO activities (lead_id, activity_type, note, created_at) VALUES (?, ?, ?, ?)",
            (lead_id, "stage_change", f"{old_stage} -> {new_stage}", now()),
        )


def qualify_lead(
    db_path: str | Path, lead_id: int, result: str, reason: str
) -> None:
    if result not in {"qualified", "not_fit"}:
        raise ValueError("Qualification must be qualified or not_fit.")
    if not reason.strip():
        raise ValueError("A qualification reason is required.")
    with database(db_path) as connection:
        lead = connection.execute(
            "SELECT stage FROM leads WHERE id = ?", (lead_id,)
        ).fetchone()
        if lead is None:
            raise ValueError(f"Lead {lead_id} was not found.")
        if lead["stage"] != "researching":
            raise ValueError("Move the lead to researching before qualifying it.")
        connection.execute(
            """UPDATE leads
               SET qualification = ?, qualification_reason = ?, updated_at = ?
               WHERE id = ?""",
            (result, reason.strip(), now(), lead_id),
        )
        connection.execute(
            "INSERT INTO activities (lead_id, activity_type, note, created_at) VALUES (?, ?, ?, ?)",
            (lead_id, "qualification", f"{result}: {reason.strip()}", now()),
        )
        if result == "qualified":
            connection.execute(
                "UPDATE leads SET stage = 'qualified', updated_at = ? WHERE id = ?",
                (now(), lead_id),
            )
            connection.execute(
                "INSERT INTO activities (lead_id, activity_type, note, created_at) VALUES (?, ?, ?, ?)",
                (lead_id, "stage_change", "researching -> qualified", now()),
            )


def create_outreach_draft(
    db_path: str | Path, lead_id: int, channel: str, ollama_model: str = ""
) -> dict[str, object]:
    if channel not in CHANNELS:
        raise ValueError(f"Unsupported draft channel: {channel}.")
    lead = get_lead(db_path, lead_id)
    if lead["do_not_contact"] or is_suppressed(
        db_path,
        email=str(lead.get("email") or ""),
        domain=str(lead.get("company_domain") or ""),
    ):
        raise ValueError("This lead is marked do-not-contact; draft creation is blocked.")
    if lead["qualification"] != "qualified" or lead["stage"] not in {"qualified", "proposal"}:
        raise ValueError("Qualify this lead before creating an outreach draft.")
    verified = [item for item in lead["evidence"] if item["verified"]]
    if not verified:
        raise ValueError("Add at least one verified evidence item before drafting.")
    evidence = verified[0]
    greeting_name = str(lead["contact_name"]).split()[0]
    template = (
        f"Hi {greeting_name},\n\n"
        f"I noticed: {evidence['claim']}.\n"
        f"Source: {evidence['source_url']} (observed {evidence['observed_at']}).\n\n"
        f"I help teams with {lead['service_interest']}. If improving this is relevant, "
        "would a short conversation be useful?\n\n"
        "Best,\nAbdul"
    )
    if ollama_model:
        try:
            body = generate_ollama_draft(lead, verified, channel, ollama_model)
        except (ValueError, OSError, TimeoutError):
            body = template
    else:
        body = template
    with database(db_path) as connection:
        current_lead = connection.execute(
            "SELECT qualification, stage, do_not_contact FROM leads WHERE id = ?",
            (lead_id,),
        ).fetchone()
        if current_lead is None:
            raise ValueError(f"Lead {lead_id} was not found.")
        if current_lead["do_not_contact"]:
            raise ValueError("This lead is marked do-not-contact; draft creation is blocked.")
        if (
            current_lead["qualification"] != "qualified"
            or current_lead["stage"] not in {"qualified", "proposal"}
        ):
            raise ValueError("Qualify this lead before creating an outreach draft.")
        if connection.execute(
            "SELECT 1 FROM evidence WHERE lead_id = ? AND verified = ? LIMIT 1",
            (lead_id, True),
        ).fetchone() is None:
            raise ValueError("Add at least one verified evidence item before drafting.")
        cursor = connection.execute(
            """INSERT INTO drafts (lead_id, channel, body, status, created_at)
               VALUES (?, ?, ?, 'pending_review', ?)""",
            (lead_id, channel, body, now()),
        )
        draft_id = int(cursor.lastrowid)
        connection.execute(
            "INSERT INTO activities (lead_id, activity_type, note, created_at) VALUES (?, ?, ?, ?)",
            (lead_id, "draft_created", f"{channel} draft {draft_id} created for review", now()),
        )
        draft = connection.execute(
            "SELECT * FROM drafts WHERE id = ?", (draft_id,)
        ).fetchone()
        return dict(draft)


def review_draft(
    db_path: str | Path, draft_id: int, decision: str, note: str = ""
) -> dict[str, object]:
    if decision not in {"approved", "rejected"}:
        raise ValueError("Draft decision must be approved or rejected.")
    with database(db_path) as connection:
        row = connection.execute(
            """SELECT drafts.*, leads.qualification, leads.stage, leads.do_not_contact
               FROM drafts JOIN leads ON leads.id = drafts.lead_id
               WHERE drafts.id = ?""",
            (draft_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Draft {draft_id} was not found.")
        if row["status"] != "pending_review":
            raise ValueError("Only drafts pending review can be reviewed.")
        if decision == "approved" and (
            row["qualification"] != "qualified"
            or row["stage"] not in {"qualified", "proposal"}
            or row["do_not_contact"]
        ):
            raise ValueError("Lead is no longer eligible for draft approval.")
        eligibility_clause = (
            """AND EXISTS (
                SELECT 1 FROM leads
                WHERE leads.id = drafts.lead_id
                  AND leads.qualification = 'qualified'
                  AND leads.stage IN ('qualified', 'proposal')
                  AND leads.do_not_contact = ?
            )"""
            if decision == "approved"
            else ""
        )
        updated = connection.execute(
            f"""UPDATE drafts
                SET status = ?, review_note = ?, reviewed_at = ?
                WHERE id = ? AND status = 'pending_review' {eligibility_clause}""",
            (decision, note.strip(), now(), draft_id, False) if decision == "approved" else (decision, note.strip(), now(), draft_id),
        )
        if updated.rowcount != 1:
            raise ValueError("Draft is no longer pending review or the lead is no longer eligible.")
        connection.execute(
            "INSERT INTO activities (lead_id, activity_type, note, created_at) VALUES (?, ?, ?, ?)",
            (row["lead_id"], "draft_review", f"Draft {draft_id}: {decision}", now()),
        )
        reviewed = dict(
            connection.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
        )
    if decision == "approved" and str(reviewed.get("channel")) == "email":
        from lsgtm.outreach import create_followup_sequence

        lead = get_lead(db_path, int(reviewed["lead_id"]))
        subject = f"Quick question about {lead.get('company_name') or 'your team'}"
        create_followup_sequence(
            db_path,
            int(reviewed["lead_id"]),
            draft_id,
            subject=subject,
            body=str(reviewed["body"]),
            owner_id=str(reviewed.get("owner_id") or "local"),
        )
    return reviewed
