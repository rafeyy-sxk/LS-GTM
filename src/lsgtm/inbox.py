from __future__ import annotations

import email
import imaplib
import os
from email.header import decode_header
from typing import Callable

from lsgtm.db import DatabaseTarget, database
from lsgtm.outreach import allow_real_send, gmail_configured, sending_inbox
from lsgtm.repository import now
from lsgtm.safeguards import handle_reply_event

ReplyFetcher = Callable[[], list[dict[str, str]]]
MOCK_INBOX: list[dict[str, str]] = []


def _decode(value: str | None) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    chunks: list[str] = []
    for text, charset in parts:
        if isinstance(text, bytes):
            chunks.append(text.decode(charset or "utf-8", errors="replace"))
        else:
            chunks.append(text)
    return "".join(chunks)


def fetch_gmail_replies() -> list[dict[str, str]]:
    if not allow_real_send() or not gmail_configured():
        return list(MOCK_INBOX)
    host = os.environ.get("GMAIL_IMAP_HOST", "imap.gmail.com")
    mailbox = imaplib.IMAP4_SSL(host)
    mailbox.login(os.environ["GMAIL_ADDRESS"], os.environ["GMAIL_APP_PASSWORD"])
    mailbox.select("INBOX")
    status, data = mailbox.search(None, "UNSEEN")
    messages: list[dict[str, str]] = []
    if status == "OK" and data and data[0]:
        for raw_id in data[0].split():
            fetch_status, payload = mailbox.fetch(raw_id, "(RFC822)")
            if fetch_status != "OK" or not payload or not payload[0]:
                continue
            parsed = email.message_from_bytes(payload[0][1])
            body = ""
            if parsed.is_multipart():
                for part in parsed.walk():
                    if part.get_content_type() == "text/plain":
                        body = part.get_payload(decode=True).decode("utf-8", errors="replace")
                        break
            else:
                payload_body = parsed.get_payload(decode=True)
                body = payload_body.decode("utf-8", errors="replace") if payload_body else ""
            messages.append(
                {
                    "sender_email": email.utils.parseaddr(parsed.get("From", ""))[1],
                    "subject": _decode(parsed.get("Subject")),
                    "body": body,
                    "uid": raw_id.decode("ascii", errors="replace"),
                }
            )
    mailbox.logout()
    return messages


def poll_inbox(
    db_target: DatabaseTarget,
    *,
    fetcher: ReplyFetcher | None = None,
) -> dict[str, object]:
    fetch = fetcher or fetch_gmail_replies
    replies = fetch()
    ingested = 0
    results: list[dict[str, object]] = []
    inbox = sending_inbox()
    last_uid = ""
    for reply in replies:
        sender = str(reply.get("sender_email") or "").strip()
        if not sender:
            continue
        result = handle_reply_event(
            db_target,
            sender_email=sender,
            subject=str(reply.get("subject") or ""),
            body=str(reply.get("body") or ""),
        )
        results.append(result)
        ingested += 1
        last_uid = str(reply.get("uid") or last_uid)
    if last_uid:
        with database(db_target) as connection:
            connection.execute(
                """INSERT INTO inbox_cursors (inbox_address, last_uid, updated_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(inbox_address) DO UPDATE SET
                       last_uid = excluded.last_uid,
                       updated_at = excluded.updated_at""",
                (inbox, last_uid, now()),
            )
    MOCK_INBOX.clear()
    return {"ingested": ingested, "results": results, "inbox": inbox}
