from __future__ import annotations

import os
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Callable

from lsgtm.controls import get_controls, is_inbox_send_allowed
from lsgtm.db import DatabaseTarget, database
from lsgtm.repository import get_lead, now
from lsgtm.safeguards import check_outreach_eligibility, is_suppressed

MailSender = Callable[[dict[str, str]], str]
SEQUENCE_OFFSETS_DAYS = (0, 3, 7)
MOCK_SENT: list[dict[str, str]] = []


def _now() -> datetime:
    return datetime.now(timezone.utc)


def gmail_configured() -> bool:
    return bool(
        os.environ.get("GMAIL_ADDRESS", "").strip()
        and os.environ.get("GMAIL_APP_PASSWORD", "").strip()
    )


def sending_inbox() -> str:
    return os.environ.get("GMAIL_ADDRESS", "").strip() or "mock@localhost"


def allow_real_send() -> bool:
    return os.environ.get("LSGTM_ALLOW_REAL_SEND", "").strip().lower() in {"1", "true", "yes"}


def physical_address() -> str:
    return os.environ.get("OUTREACH_PHYSICAL_ADDRESS", "").strip()


def public_base_url() -> str:
    return os.environ.get("PUBLIC_BASE_URL", "http://127.0.0.1:8765").rstrip("/")


def mock_send(message: dict[str, str]) -> str:
    MOCK_SENT.append(dict(message))
    return f"mock-{len(MOCK_SENT)}"


def gmail_smtp_send(message: dict[str, str]) -> str:
    if not allow_real_send():
        raise RuntimeError("Real email sending is disabled. Set LSGTM_ALLOW_REAL_SEND=1 to enable.")
    if not gmail_configured():
        raise RuntimeError("GMAIL_ADDRESS and GMAIL_APP_PASSWORD are required.")
    email = EmailMessage()
    email["From"] = message["from"]
    email["To"] = message["to"]
    email["Subject"] = message["subject"]
    email["List-Unsubscribe"] = f"<{message['unsubscribe_url']}>"
    email.set_content(message["body"])
    with smtplib.SMTP(os.environ.get("GMAIL_SMTP_HOST", "smtp.gmail.com"), 587, timeout=20) as smtp:
        smtp.starttls()
        smtp.login(os.environ["GMAIL_ADDRESS"], os.environ["GMAIL_APP_PASSWORD"])
        smtp.send_message(email)
    return email.get("Message-ID") or f"gmail-{secrets.token_hex(8)}"


def resolve_sender() -> MailSender:
    if allow_real_send() and gmail_configured():
        return gmail_smtp_send
    return mock_send


def _ensure_unsubscribe_token(db_target: DatabaseTarget, email: str, lead_id: int) -> str:
    token = secrets.token_urlsafe(24)
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO unsubscribe_tokens (token, email, lead_id, created_at)
               VALUES (?, ?, ?, ?)""",
            (token, email.strip().lower(), lead_id, now()),
        )
    return token


def compliance_footer(db_target: DatabaseTarget, email: str, lead_id: int) -> tuple[str, str]:
    address = physical_address() or "Address pending — set OUTREACH_PHYSICAL_ADDRESS before live sending"
    token = _ensure_unsubscribe_token(db_target, email, lead_id)
    unsubscribe_url = f"{public_base_url()}/unsubscribe/{token}"
    footer = (
        f"\n\n--\n{os.environ.get('OUTREACH_FROM_NAME', 'Abdul Rafey')}\n"
        f"{address}\n"
        f"If you do not want further emails, unsubscribe here: {unsubscribe_url}\n"
        "You can also reply STOP or UNSUBSCRIBE."
    )
    return footer, unsubscribe_url


def create_followup_sequence(
    db_target: DatabaseTarget,
    lead_id: int,
    draft_id: int,
    *,
    subject: str,
    body: str,
    owner_id: str = "local",
) -> list[dict[str, object]]:
    timestamp = now()
    created: list[dict[str, object]] = []
    with database(db_target) as connection:
        existing = connection.execute(
            "SELECT id FROM sequence_steps WHERE lead_id = ? AND status = 'pending'",
            (lead_id,),
        ).fetchone()
        if existing is not None:
            rows = connection.execute(
                "SELECT * FROM sequence_steps WHERE lead_id = ? ORDER BY step_number",
                (lead_id,),
            ).fetchall()
            return [dict(row) for row in rows]
        for index, offset in enumerate(SEQUENCE_OFFSETS_DAYS, start=1):
            scheduled = (_now() + timedelta(days=offset)).isoformat()
            step_body = body if index == 1 else (
                f"{body}\n\nFollowing up in case this is still relevant."
            )
            cursor = connection.execute(
                """INSERT INTO sequence_steps (
                       lead_id, step_number, channel, status, scheduled_at,
                       draft_id, subject, body, created_at, updated_at
                   ) VALUES (?, ?, 'email', 'pending', ?, ?, ?, ?, ?, ?)""",
                (lead_id, index, scheduled, draft_id, subject, step_body, timestamp, timestamp),
            )
            created.append(
                {
                    "id": int(cursor.lastrowid),
                    "lead_id": lead_id,
                    "step_number": index,
                    "scheduled_at": scheduled,
                    "status": "pending",
                }
            )
        connection.execute(
            "UPDATE leads SET sequence_status = 'active', updated_at = ? WHERE id = ?",
            (timestamp, lead_id),
        )
    first = created[0]
    enqueue_sequence_step(db_target, int(first["id"]), owner_id=owner_id)
    return created


def enqueue_sequence_step(
    db_target: DatabaseTarget, step_id: int, *, owner_id: str = "local"
) -> dict[str, object]:
    with database(db_target) as connection:
        step = connection.execute(
            "SELECT * FROM sequence_steps WHERE id = ?", (step_id,)
        ).fetchone()
        if step is None:
            raise ValueError(f"Sequence step {step_id} was not found.")
        lead = connection.execute(
            "SELECT * FROM leads WHERE id = ?", (step["lead_id"],)
        ).fetchone()
        if lead is None:
            raise ValueError("Lead was not found.")
        existing = connection.execute(
            """SELECT id FROM send_queue
               WHERE sequence_step_id = ? AND status IN ('queued', 'sending', 'sent')""",
            (step_id,),
        ).fetchone()
        if existing is not None:
            row = connection.execute(
                "SELECT * FROM send_queue WHERE id = ?", (existing["id"],)
            ).fetchone()
            return dict(row)
        timestamp = now()
        cursor = connection.execute(
            """INSERT INTO send_queue (
                   lead_id, draft_id, sequence_step_id, inbox_address, to_email,
                   subject, body, status, send_approved, owner_id, created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?)""",
            (
                int(step["lead_id"]),
                step["draft_id"],
                step_id,
                sending_inbox(),
                str(lead["email"] or ""),
                str(step["subject"] or "Quick question"),
                str(step["body"] or ""),
                False,
                owner_id,
                timestamp,
                timestamp,
            ),
        )
        queue_id = int(cursor.lastrowid)
        row = connection.execute("SELECT * FROM send_queue WHERE id = ?", (queue_id,)).fetchone()
    return dict(row)


def approve_queue_send(db_target: DatabaseTarget, queue_id: int) -> dict[str, object]:
    timestamp = now()
    with database(db_target) as connection:
        row = connection.execute("SELECT * FROM send_queue WHERE id = ?", (queue_id,)).fetchone()
        if row is None:
            raise ValueError(f"Queue item {queue_id} was not found.")
        if row["status"] not in {"queued", "blocked"}:
            raise ValueError("Only queued messages can be approved for sending.")
        connection.execute(
            """UPDATE send_queue
               SET send_approved = ?, status = 'queued', blocked_reason = '', updated_at = ?
               WHERE id = ?""",
            (True, timestamp, queue_id),
        )
        updated = connection.execute("SELECT * FROM send_queue WHERE id = ?", (queue_id,)).fetchone()
    return dict(updated)


def list_send_queue(
    db_target: DatabaseTarget, *, owner_id: str = "", limit: int = 100
) -> list[dict[str, object]]:
    bounded = min(max(limit, 1), 200)
    with database(db_target) as connection:
        if owner_id.strip():
            rows = connection.execute(
                """SELECT * FROM send_queue
                   WHERE owner_id = ? OR owner_id IS NULL
                   ORDER BY id DESC LIMIT ?""",
                (owner_id.strip(), bounded),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM send_queue ORDER BY id DESC LIMIT ?", (bounded,)
            ).fetchall()
    return [dict(row) for row in rows]


def _sent_today(db_target: DatabaseTarget, inbox: str) -> int:
    day = _now().date().isoformat()
    with database(db_target) as connection:
        row = connection.execute(
            """SELECT COUNT(*) AS count FROM send_queue
               WHERE inbox_address = ? AND status = 'sent' AND sent_at LIKE ?""",
            (inbox, f"{day}%"),
        ).fetchone()
    return int(row["count"] if row is not None else 0)


def _domain_health_ok(db_target: DatabaseTarget) -> bool:
    inbox = sending_inbox()
    domain = inbox.split("@", 1)[1] if "@" in inbox else ""
    if domain in {"gmail.com", "googlemail.com", "localhost"}:
        return True
    with database(db_target) as connection:
        if not domain:
            return True
        row = connection.execute(
            "SELECT status FROM sending_domains WHERE domain = ?", (domain,)
        ).fetchone()
    if row is None:
        return True
    return str(row["status"]) != "failing"


def process_send_queue(
    db_target: DatabaseTarget,
    *,
    sender: MailSender | None = None,
    owner_id: str = "",
) -> dict[str, object]:
    controls = get_controls(db_target)
    mode = str(controls["outreach_mode"])
    send_fn = sender or resolve_sender()
    processed = 0
    sent = 0
    blocked = 0
    items = list_send_queue(db_target, owner_id=owner_id, limit=50)
    for item in reversed(items):
        if item["status"] != "queued":
            continue
        processed += 1
        reason = _block_reason(db_target, item, mode, controls)
        timestamp = now()
        if reason == "awaiting_human_send_approval":
            with database(db_target) as connection:
                connection.execute(
                    """UPDATE send_queue
                       SET blocked_reason = ?, updated_at = ?
                       WHERE id = ?""",
                    (reason, timestamp, item["id"]),
                )
            blocked += 1
            continue
        if reason:
            with database(db_target) as connection:
                connection.execute(
                    """UPDATE send_queue
                       SET status = 'blocked', blocked_reason = ?, updated_at = ?
                       WHERE id = ?""",
                    (reason, timestamp, item["id"]),
                )
            blocked += 1
            continue
        lead = get_lead(db_target, int(item["lead_id"]))
        footer, unsubscribe_url = compliance_footer(
            db_target, str(item["to_email"]), int(item["lead_id"])
        )
        body = str(item["body"])
        if "unsubscribe" not in body.lower():
            body = body + footer
        message = {
            "from": sending_inbox(),
            "to": str(item["to_email"]),
            "subject": str(item["subject"]),
            "body": body,
            "unsubscribe_url": unsubscribe_url,
        }
        try:
            provider_id = send_fn(message)
        except Exception as error:
            with database(db_target) as connection:
                connection.execute(
                    """UPDATE send_queue
                       SET status = 'failed', blocked_reason = ?, updated_at = ?
                       WHERE id = ?""",
                    (str(error)[:300], timestamp, item["id"]),
                )
            continue
        with database(db_target) as connection:
            connection.execute(
                """UPDATE send_queue
                   SET status = 'sent', provider_message_id = ?, sent_at = ?, updated_at = ?
                   WHERE id = ?""",
                (provider_id, timestamp, timestamp, item["id"]),
            )
            if item.get("sequence_step_id"):
                connection.execute(
                    """UPDATE sequence_steps
                       SET status = 'sent', completed_at = ?, updated_at = ?
                       WHERE id = ?""",
                    (timestamp, timestamp, item["sequence_step_id"]),
                )
            connection.execute(
                """INSERT INTO activities (lead_id, activity_type, note, created_at)
                   VALUES (?, 'email_sent', ?, ?)""",
                (item["lead_id"], f"Sent to {item['to_email']} via {sending_inbox()}", timestamp),
            )
        sent += 1
        _enqueue_due_followups(db_target, int(item["lead_id"]))
        _ = lead
    return {"processed": processed, "sent": sent, "blocked": blocked, "mode": mode}


def _block_reason(
    db_target: DatabaseTarget,
    item: dict[str, object],
    mode: str,
    controls: dict[str, object],
) -> str:
    if mode == "PAUSED":
        return "outreach_paused"
    if not item.get("to_email") or "@" not in str(item.get("to_email")):
        return "missing_recipient"
    if is_suppressed(db_target, email=str(item["to_email"])):
        return "suppressed_dnc"
    eligibility = check_outreach_eligibility(db_target, int(item["lead_id"]))
    if (
        not eligibility["eligible"]
        and eligibility["reason"] not in {"ok", "outreach_paused"}
    ):
        return str(eligibility["reason"])
    if not _domain_health_ok(db_target):
        return "domain_unhealthy"
    if mode == "DRAFT_ONLY" and not item.get("send_approved"):
        return "awaiting_human_send_approval"
    if mode == "AUTO_SEND":
        sent_today = _sent_today(db_target, str(item.get("inbox_address") or sending_inbox()))
        try:
            allowed = is_inbox_send_allowed(
                sent_today,
                controls=controls,
                inbox_daily_cap=int(controls["sends_per_inbox_max"]),
            )
        except ValueError:
            allowed = False
        if not allowed:
            return "inbox_daily_cap"
    if mode == "DRAFT_ONLY" and item.get("send_approved"):
        sent_today = _sent_today(db_target, str(item.get("inbox_address") or sending_inbox()))
        cap = int(controls["sends_per_inbox_max"])
        if sent_today >= cap:
            return "inbox_daily_cap"
    if allow_real_send() and not physical_address():
        return "missing_physical_address"
    return ""


def _enqueue_due_followups(db_target: DatabaseTarget, lead_id: int) -> None:
    timestamp = _now()
    with database(db_target) as connection:
        rows = connection.execute(
            """SELECT * FROM sequence_steps
               WHERE lead_id = ? AND status = 'pending'
               ORDER BY step_number""",
            (lead_id,),
        ).fetchall()
    for row in rows:
        scheduled = str(row["scheduled_at"] or "")
        if scheduled:
            try:
                when = datetime.fromisoformat(scheduled)
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
                if when > timestamp:
                    continue
            except ValueError:
                pass
        enqueue_sequence_step(db_target, int(row["id"]))
        break


def handle_unsubscribe_token(db_target: DatabaseTarget, token: str) -> dict[str, object]:
    from lsgtm.safeguards import handle_reply_event

    with database(db_target) as connection:
        row = connection.execute(
            "SELECT * FROM unsubscribe_tokens WHERE token = ?", (token.strip(),)
        ).fetchone()
    if row is None:
        raise ValueError("Unsubscribe link is invalid.")
    return handle_reply_event(
        db_target,
        sender_email=str(row["email"]),
        subject="Unsubscribe",
        body="Please unsubscribe me.",
        lead_id=int(row["lead_id"]) if row["lead_id"] is not None else None,
        event_type="unsubscribe",
    )
