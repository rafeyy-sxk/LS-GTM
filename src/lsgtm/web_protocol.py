from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

MAX_BODY_SIZE = 262_144
LEAD_ROUTE = re.compile(
    r"^/api/leads/(\d+)(?:/(evidence|activities|qualification|stage|suppress|cooldown|drafts|enrich|audit|linkedin|dossier|brief|offer))?$"
)
DRAFT_REVIEW_ROUTE = re.compile(r"^/api/drafts/(\d+)/review$")
SIGNAL_CONVERT_ROUTE = re.compile(r"^/api/signals/(\d+)/convert$")
QUEUE_SEND_ROUTE = re.compile(r"^/api/outbox/(\d+)/send$")
UNSUBSCRIBE_ROUTE = re.compile(r"^/unsubscribe/([A-Za-z0-9_-]+)$")
CHANNEL_STATUS_ROUTE = re.compile(r"^/api/channels/([a-z0-9_-]+)/status$")
KEYWORD_ROUTE = re.compile(r"^/api/keywords/(\d+)$")
STATIC_FILES = {
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/lead-detail.js": ("lead-detail.js", "text/javascript; charset=utf-8"),
    "/login.js": ("login.js", "text/javascript; charset=utf-8"),
    "/config.js": ("config.js", "text/javascript; charset=utf-8"),
}
STAGES = {"new", "researching", "qualified", "proposal", "won", "lost"}
QUALIFICATIONS = {"pending", "qualified", "not_fit"}
REVIEW_STATUSES = {"pending_review", "approved", "rejected"}


class RequestBodyTooLarge(ValueError):
    pass


def parse_path_and_query(target: str) -> tuple[str, dict[str, list[str]]]:
    parsed = urlsplit(target)
    return parsed.path, parse_qs(parsed.query, keep_blank_values=True)


def query_text(query: dict[str, list[str]], key: str) -> str:
    values = query.get(key, [])
    if len(values) > 1:
        raise ValueError(f"Only one {key} value is allowed.")
    return values[0] if values else ""


def query_int(query: dict[str, list[str]], key: str, default: int) -> int:
    value = query_text(query, key)
    if not value:
        return default
    try:
        return int(value)
    except ValueError as error:
        raise ValueError(f"{key} must be a whole number.") from error


def parse_resource_id(value: str) -> int:
    if len(value) > 19:
        raise ValueError("Resource ID is out of range.")
    try:
        result = int(value)
    except ValueError as error:
        raise ValueError("Resource ID must be a whole number.") from error
    if result < 1 or result > 9_223_372_036_854_775_807:
        raise ValueError("Resource ID is out of range.")
    return result
