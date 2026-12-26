from __future__ import annotations

import base64
import json
import sqlite3
from http import HTTPStatus
from typing import Any

from lsgtm.ai_telemetry import AiTelemetryStore
from lsgtm.channels import get_channel_status, list_channel_statuses
from lsgtm.controls import get_controls, list_alerts, update_controls
from lsgtm.db import DatabaseError, initialize_database, resolve_database_target
from lsgtm.enrichment import enrich_lead
from lsgtm.inbox import poll_inbox
from lsgtm.outreach import approve_queue_send, list_send_queue, process_send_queue
from lsgtm.pipeline import run_scheduler_tick
from lsgtm.repository import (
    add_activity,
    add_evidence,
    add_lead_with_company,
    dashboard_summary,
    get_lead,
    list_drafts,
    search_leads,
    set_do_not_contact,
)
from lsgtm.safeguards import (
    add_suppression,
    apply_reaudit_cooldown,
    check_cost_circuit_breaker,
    check_discovery_eligibility,
    handle_reply_event,
    list_sending_domains,
    list_suppressions,
    run_domain_deliverability_checks,
    upsert_sending_domain,
)
from lsgtm.signals import convert_signal_to_lead, fetch_hn_algolia_signals, list_buying_signals
from lsgtm.sources import fetch_reddit_signals, import_signals_csv
from lsgtm.upwork import (
    build_authorization_url,
    complete_oauth_callback,
    disconnect_upwork,
    get_upwork_status,
    list_upwork_jobs,
)
from lsgtm.web_protocol import (
    CHANNEL_STATUS_ROUTE,
    DRAFT_REVIEW_ROUTE,
    LEAD_ROUTE,
    MAX_BODY_SIZE,
    QUALIFICATIONS,
    REVIEW_STATUSES,
    STAGES,
    parse_resource_id,
)
from lsgtm.webhook_auth import webhook_authorized
from lsgtm.workflow import create_outreach_draft, qualify_lead, review_draft, transition_lead

_INITIALIZED_TARGETS: set[str] = set()


def _response(status: int | HTTPStatus, payload: object) -> dict[str, object]:
    return {
        "statusCode": int(status),
        "headers": {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
        "body": json.dumps(payload, ensure_ascii=True, default=str),
    }


def _extract_owner_id(event: dict[str, Any]) -> str | None:
    request_context = event.get("requestContext")
    if not isinstance(request_context, dict):
        return None
    authorizer = request_context.get("authorizer")
    if not isinstance(authorizer, dict):
        return None
    jwt_block = authorizer.get("jwt")
    claims = jwt_block.get("claims") if isinstance(jwt_block, dict) else authorizer.get("claims")
    if not isinstance(claims, dict):
        return None
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        return None
    return sub.strip()


def _parse_body(event: dict[str, Any]) -> dict[str, object]:
    raw_body = event.get("body") or ""
    if not raw_body:
        return {}
    if event.get("isBase64Encoded"):
        try:
            raw_body = base64.b64decode(raw_body).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as error:
            raise ValueError("Request body must be valid UTF-8 JSON.") from error
    if len(raw_body.encode("utf-8")) > MAX_BODY_SIZE:
        raise OverflowError("Request body is too large.")
    try:
        parsed = json.loads(raw_body)
    except (json.JSONDecodeError, RecursionError) as error:
        raise ValueError("Request body must be valid UTF-8 JSON.") from error
    if not isinstance(parsed, dict):
        raise ValueError("Request body must be a JSON object.")
    return parsed


def _string(payload: dict[str, object], key: str, required: bool = True) -> str:
    value = payload.get(key, "")
    if not isinstance(value, str):
        raise ValueError(f"{key} must be text.")
    if required and not value.strip():
        raise ValueError(f"{key} is required.")
    return value


def _query_param(event: dict[str, Any], key: str, default: str = "") -> str:
    params = event.get("queryStringParameters")
    if not isinstance(params, dict):
        return default
    value = params.get(key)
    return value if isinstance(value, str) else default


def _query_int(event: dict[str, Any], key: str, default: int) -> int:
    raw = _query_param(event, key)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as error:
        raise ValueError(f"{key} must be a whole number.") from error


def _ensure_initialized(db_target: object) -> None:
    key = str(db_target)
    if key not in _INITIALIZED_TARGETS:
        initialize_database(db_target)  # type: ignore[arg-type]
        _INITIALIZED_TARGETS.add(key)


def handler(event: dict[str, Any], context: Any = None, *, db_target: object | None = None) -> dict[str, object]:
    """AWS Lambda entrypoint for API Gateway HTTP API (v2) with Cognito JWT authorizer."""
    http_meta = (event.get("requestContext") or {}).get("http") or {}
    method = str(http_meta.get("method") or event.get("httpMethod") or "GET").upper()
    path = str(event.get("rawPath") or event.get("path") or "/")

    if path == "/api/health" and method == "GET":
        return _response(HTTPStatus.OK, {"ok": True})

    resolved_db = resolve_database_target(db_target)  # type: ignore[arg-type]
    _ensure_initialized(resolved_db)

    # Reply webhook is authenticated by WEBHOOK_SECRET / HMAC, not Cognito.
    if path == "/api/webhooks/reply" and method == "POST":
        headers = event.get("headers") if isinstance(event.get("headers"), dict) else {}
        lowered = {str(key).lower(): str(value) for key, value in headers.items()}
        raw_body = event.get("body") or ""
        if event.get("isBase64Encoded") and isinstance(raw_body, str):
            try:
                raw_bytes = base64.b64decode(raw_body)
            except ValueError:
                raw_bytes = b""
        else:
            raw_bytes = str(raw_body).encode("utf-8")
        if not webhook_authorized(
            provided_secret=lowered.get("x-lsgtm-webhook-secret", ""),
            provided_signature=lowered.get("x-lsgtm-signature", ""),
            body=raw_bytes,
            require_configured=True,
        ):
            return _response(HTTPStatus.UNAUTHORIZED, {"error": "Webhook authentication failed."})
        try:
            payload = _parse_body(event)
            is_hard_bounce = payload.get("is_hard_bounce", False)
            if not isinstance(is_hard_bounce, bool):
                raise ValueError("is_hard_bounce must be true or false.")
            lead_id_raw = payload.get("lead_id")
            lead_id: int | None = None
            if lead_id_raw is not None:
                if isinstance(lead_id_raw, bool) or not isinstance(lead_id_raw, int):
                    raise ValueError("lead_id must be a whole number.")
                lead_id = lead_id_raw
            return _response(
                HTTPStatus.OK,
                handle_reply_event(
                    resolved_db,
                    sender_email=_string(payload, "sender_email"),
                    subject=_string(payload, "subject", required=False),
                    body=_string(payload, "body", required=False),
                    lead_id=lead_id,
                    event_type=_string(payload, "event_type", required=False) or "reply",
                    is_hard_bounce=is_hard_bounce,
                ),
            )
        except OverflowError as error:
            return _response(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": str(error)})
        except ValueError as error:
            return _response(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        except (sqlite3.Error, DatabaseError):
            return _response(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Database operation failed."})

    # All user/dashboard routes require a verified Cognito JWT `sub` claim.
    owner_id = _extract_owner_id(event)
    if not owner_id:
        return _response(HTTPStatus.UNAUTHORIZED, {"error": "Authentication required."})

    try:
        if method == "GET":
            return _handle_get(resolved_db, owner_id, path, event)
        if method == "PATCH":
            payload = _parse_body(event)
            if path == "/api/controls":
                return _response(HTTPStatus.OK, update_controls(resolved_db, payload))
            return _response(HTTPStatus.NOT_FOUND, {"error": "Route not found."})
        if method == "POST":
            payload = _parse_body(event)
            return _handle_post(resolved_db, owner_id, path, payload)
        return _response(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Method not allowed."})
    except OverflowError as error:
        return _response(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": str(error)})
    except ValueError as error:
        status = HTTPStatus.NOT_FOUND if "was not found" in str(error) else HTTPStatus.BAD_REQUEST
        return _response(status, {"error": str(error)})
    except (sqlite3.Error, DatabaseError):
        return _response(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Database operation failed."})


def _handle_get(
    db_target: object, owner_id: str, path: str, event: dict[str, Any]
) -> dict[str, object]:
    if path == "/api/channels":
        return _response(HTTPStatus.OK, list_channel_statuses())
    channel_match = CHANNEL_STATUS_ROUTE.fullmatch(path)
    if channel_match:
        status = get_channel_status(channel_match.group(1))
        if status is None:
            return _response(HTTPStatus.NOT_FOUND, {"error": "Channel not found."})
        return _response(HTTPStatus.OK, status)
    if path == "/api/summary":
        summary = dashboard_summary(db_target, owner_id=owner_id)  # type: ignore[arg-type]
        summary["controls"] = get_controls(db_target)  # type: ignore[arg-type]
        summary["budget"] = check_cost_circuit_breaker(db_target)  # type: ignore[arg-type]
        summary["alerts"] = list_alerts(db_target, limit=10)  # type: ignore[arg-type]
        summary["owner_id"] = owner_id
        summary["outbox"] = list_send_queue(db_target, owner_id=owner_id)  # type: ignore[arg-type]
        return _response(HTTPStatus.OK, summary)
    if path == "/api/controls":
        return _response(HTTPStatus.OK, get_controls(db_target))  # type: ignore[arg-type]
    if path == "/api/alerts":
        unack = _query_param(event, "unacknowledged") == "true"
        return _response(
            HTTPStatus.OK,
            list_alerts(db_target, unacknowledged_only=unack, limit=50),  # type: ignore[arg-type]
        )
    if path == "/api/suppression":
        return _response(HTTPStatus.OK, list_suppressions(db_target, limit=100))  # type: ignore[arg-type]
    if path == "/api/domains":
        return _response(HTTPStatus.OK, list_sending_domains(db_target))  # type: ignore[arg-type]
    if path == "/api/discovery/eligibility":
        return _response(
            HTTPStatus.OK,
            check_discovery_eligibility(
                db_target,  # type: ignore[arg-type]
                domain=_query_param(event, "domain"),
                email=_query_param(event, "email"),
            ),
        )
    if path == "/api/ai/usage":
        usage = AiTelemetryStore(db_target).usage_summary()  # type: ignore[arg-type]
        usage["budget"] = check_cost_circuit_breaker(db_target)  # type: ignore[arg-type]
        return _response(HTTPStatus.OK, usage)
    if path == "/api/integrations/upwork/status":
        return _response(HTTPStatus.OK, get_upwork_status(db_target, owner_id))  # type: ignore[arg-type]
    if path == "/api/integrations/upwork/jobs":
        return _response(
            HTTPStatus.OK,
            list_upwork_jobs(
                db_target,  # type: ignore[arg-type]
                owner_id,
                status=_query_param(event, "status"),
            ),
        )
    if path == "/api/leads":
        stage = _query_param(event, "stage")
        qualification = _query_param(event, "qualification")
        if stage and stage not in STAGES:
            raise ValueError("Unknown pipeline stage.")
        if qualification and qualification not in QUALIFICATIONS:
            raise ValueError("Unknown qualification status.")
        return _response(
            HTTPStatus.OK,
            search_leads(
                db_target,  # type: ignore[arg-type]
                stage,
                qualification,
                _query_param(event, "q"),
                _query_int(event, "page", 1),
                _query_int(event, "page_size", 25),
                owner_id=owner_id,
            ),
        )
    if path == "/api/drafts":
        status = _query_param(event, "status")
        if status and status not in REVIEW_STATUSES:
            raise ValueError("Unknown draft status.")
        return _response(
            HTTPStatus.OK,
            list_drafts(db_target, status=status, limit=100, owner_id=owner_id),  # type: ignore[arg-type]
        )
    if path == "/api/signals":
        return _response(
            HTTPStatus.OK,
            list_buying_signals(
                db_target,  # type: ignore[arg-type]
                source=_query_param(event, "source"),
                qualified_only=_query_param(event, "qualified_only") == "true",
                owner_id=owner_id,
            ),
        )
    if path == "/api/outbox":
        return _response(HTTPStatus.OK, list_send_queue(db_target, owner_id=owner_id))  # type: ignore[arg-type]
    lead_match = LEAD_ROUTE.fullmatch(path)
    if lead_match and lead_match.group(2) is None:
        return _response(
            HTTPStatus.OK,
            get_lead(db_target, parse_resource_id(lead_match.group(1)), owner_id=owner_id),  # type: ignore[arg-type]
        )
    return _response(HTTPStatus.NOT_FOUND, {"error": "Route not found."})


def _handle_post(
    db_target: object, owner_id: str, path: str, payload: dict[str, object]
) -> dict[str, object]:
    if path == "/api/signals/pull/hn":
        limit_raw = payload.get("limit", 15)
        if isinstance(limit_raw, bool) or not isinstance(limit_raw, int):
            raise ValueError("limit must be a whole number.")
        return _response(
            HTTPStatus.OK,
            fetch_hn_algolia_signals(
                db_target,  # type: ignore[arg-type]
                _string(payload, "query"),
                limit=limit_raw,
                owner_id=owner_id,
            ),
        )
    if path == "/api/signals/pull/reddit":
        return _response(
            HTTPStatus.OK,
            fetch_reddit_signals(
                db_target,  # type: ignore[arg-type]
                _string(payload, "query"),
                owner_id=owner_id,
            ),
        )
    if path == "/api/signals/import/csv":
        return _response(
            HTTPStatus.OK,
            import_signals_csv(db_target, _string(payload, "csv"), owner_id=owner_id),  # type: ignore[arg-type]
        )
    if path.startswith("/api/signals/") and path.endswith("/convert"):
        signal_id = parse_resource_id(path.split("/")[3])
        return _response(
            HTTPStatus.OK,
            convert_signal_to_lead(db_target, signal_id, owner_id=owner_id),  # type: ignore[arg-type]
        )
    if path == "/api/outbox/process":
        return _response(HTTPStatus.OK, process_send_queue(db_target, owner_id=owner_id))  # type: ignore[arg-type]
    if path.startswith("/api/outbox/") and path.endswith("/send"):
        queue_id = parse_resource_id(path.split("/")[3])
        approved = approve_queue_send(db_target, queue_id)  # type: ignore[arg-type]
        processed = process_send_queue(db_target, owner_id=owner_id)  # type: ignore[arg-type]
        return _response(HTTPStatus.OK, {"queue_item": approved, "processed": processed})
    if path == "/api/inbox/poll":
        return _response(HTTPStatus.OK, poll_inbox(db_target))  # type: ignore[arg-type]
    if path == "/api/scheduler/run":
        job = _string(payload, "job", required=False) or "hourly"
        return _response(
            HTTPStatus.OK,
            run_scheduler_tick(db_target, job=job, owner_id=owner_id),  # type: ignore[arg-type]
        )
    if path == "/api/integrations/upwork/connect":
        return _response(HTTPStatus.OK, build_authorization_url(db_target, owner_id))  # type: ignore[arg-type]
    if path == "/api/integrations/upwork/callback":
        return _response(
            HTTPStatus.OK,
            complete_oauth_callback(
                db_target,  # type: ignore[arg-type]
                owner_id,
                code=_string(payload, "code"),
                state=_string(payload, "state"),
            ),
        )
    if path == "/api/integrations/upwork/disconnect":
        return _response(HTTPStatus.OK, disconnect_upwork(db_target, owner_id))  # type: ignore[arg-type]
    if path == "/api/suppression":
        suppression_id = add_suppression(
            db_target,  # type: ignore[arg-type]
            email=_string(payload, "email", required=False),
            domain=_string(payload, "domain", required=False),
            reason=_string(payload, "reason", required=False) or "MANUAL",
            detail=_string(payload, "detail", required=False),
        )
        return _response(HTTPStatus.CREATED, {"suppression_id": suppression_id})
    if path == "/api/domains":
        sent_count = payload.get("sent_count", 0)
        bounce_count = payload.get("bounce_count", 0)
        if isinstance(sent_count, bool) or not isinstance(sent_count, int):
            raise ValueError("sent_count must be a whole number.")
        if isinstance(bounce_count, bool) or not isinstance(bounce_count, int):
            raise ValueError("bounce_count must be a whole number.")
        return _response(
            HTTPStatus.OK,
            upsert_sending_domain(
                db_target,  # type: ignore[arg-type]
                _string(payload, "domain"),
                dkim_selector=_string(payload, "dkim_selector", required=False) or "default",
                sent_count=sent_count,
                bounce_count=bounce_count,
            ),
        )
    if path == "/api/domains/check":
        return _response(HTTPStatus.OK, run_domain_deliverability_checks(db_target))  # type: ignore[arg-type]
    if path == "/api/budget/check":
        return _response(HTTPStatus.OK, check_cost_circuit_breaker(db_target))  # type: ignore[arg-type]
    if path == "/api/leads":
        company_id, lead_id = add_lead_with_company(
            db_target,  # type: ignore[arg-type]
            _string(payload, "company_name"),
            _string(payload, "company_domain", required=False),
            _string(payload, "contact_name"),
            _string(payload, "role", required=False),
            _string(payload, "service_interest"),
            _string(payload, "email", required=False),
            owner_id=owner_id,
        )
        return _response(HTTPStatus.CREATED, {"company_id": company_id, "lead_id": lead_id})
    draft_match = DRAFT_REVIEW_ROUTE.fullmatch(path)
    if draft_match:
        return _response(
            HTTPStatus.OK,
            review_draft(
                db_target,  # type: ignore[arg-type]
                parse_resource_id(draft_match.group(1)),
                _string(payload, "decision"),
                _string(payload, "note", required=False),
            ),
        )
    lead_match = LEAD_ROUTE.fullmatch(path)
    if not lead_match or not lead_match.group(2):
        return _response(HTTPStatus.NOT_FOUND, {"error": "Route not found."})
    lead_id = parse_resource_id(lead_match.group(1))
    action = lead_match.group(2)
    if action == "evidence":
        verified = payload.get("verified", False)
        if not isinstance(verified, bool):
            raise ValueError("verified must be true or false.")
        evidence_id = add_evidence(
            db_target,  # type: ignore[arg-type]
            lead_id,
            _string(payload, "claim"),
            _string(payload, "source_url"),
            _string(payload, "observed_at"),
            verified,
        )
        return _response(HTTPStatus.CREATED, {"evidence_id": evidence_id})
    if action == "activities":
        activity_id = add_activity(
            db_target,  # type: ignore[arg-type]
            lead_id,
            _string(payload, "activity_type"),
            _string(payload, "note"),
        )
        return _response(HTTPStatus.CREATED, {"activity_id": activity_id})
    if action == "qualification":
        qualify_lead(
            db_target,  # type: ignore[arg-type]
            lead_id,
            _string(payload, "result"),
            _string(payload, "reason"),
        )
        return _response(HTTPStatus.OK, {"lead_id": lead_id, "qualification": payload["result"]})
    if action == "stage":
        stage = _string(payload, "stage")
        transition_lead(db_target, lead_id, stage)  # type: ignore[arg-type]
        return _response(HTTPStatus.OK, {"lead_id": lead_id, "stage": stage})
    if action == "suppress":
        set_do_not_contact(db_target, lead_id, True)  # type: ignore[arg-type]
        return _response(HTTPStatus.OK, {"lead_id": lead_id, "do_not_contact": True})
    if action == "cooldown":
        days_raw = payload.get("days")
        days: int | None = None
        if days_raw is not None:
            if isinstance(days_raw, bool) or not isinstance(days_raw, int):
                raise ValueError("days must be a whole number.")
            days = days_raw
        next_eligible = apply_reaudit_cooldown(
            db_target,  # type: ignore[arg-type]
            lead_id=lead_id,
            days=days,
            reason=_string(payload, "reason", required=False),
        )
        return _response(HTTPStatus.OK, {"lead_id": lead_id, "next_eligible_at": next_eligible})
    if action == "drafts":
        return _response(
            HTTPStatus.CREATED,
            create_outreach_draft(
                db_target,  # type: ignore[arg-type]
                lead_id,
                _string(payload, "channel"),
                _string(payload, "ollama_model", required=False),
            ),
        )
    if action == "enrich":
        return _response(
            HTTPStatus.OK,
            enrich_lead(db_target, lead_id, owner_id=owner_id, fetch_website=False),  # type: ignore[arg-type]
        )
    return _response(HTTPStatus.NOT_FOUND, {"error": "Route not found."})
