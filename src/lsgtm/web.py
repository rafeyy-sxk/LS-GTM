from __future__ import annotations

import json
import os
import secrets
import sqlite3
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from lsgtm.ai_status import ai_status
from lsgtm.ai_telemetry import AiTelemetryStore
from lsgtm.analytics import dashboard_analytics
from lsgtm.auth import AuthError, cron_authorized, is_hosted, owner_id_from_authorization
from lsgtm.channels import get_channel_status, list_channel_statuses
from lsgtm.controls import get_controls, list_alerts, update_controls
from lsgtm.db import DatabaseError, DatabaseTarget, initialize_database, resolve_database_target
from lsgtm.demo import seed_demo_data
from lsgtm.enrichment import enrich_lead
from lsgtm.inbox import poll_inbox
from lsgtm.outreach import (
    approve_queue_send,
    handle_unsubscribe_token,
    list_send_queue,
    process_send_queue,
)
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
from lsgtm.signals import (
    add_niche_keyword,
    convert_signal_to_lead,
    delete_niche_keyword,
    fetch_hn_algolia_signals,
    list_buying_signals,
    list_niche_keywords,
    record_buying_signal,
)
from lsgtm.sources import fetch_reddit_signals, import_signals_csv, import_upwork_jobs_as_signals
from lsgtm.upwork import (
    build_authorization_url,
    complete_oauth_callback,
    disconnect_upwork,
    get_upwork_status,
    list_upwork_jobs,
    load_upwork_access_token,
    sync_marketplace_jobs,
)
from lsgtm.web_protocol import (
    CHANNEL_STATUS_ROUTE,
    DRAFT_REVIEW_ROUTE,
    KEYWORD_ROUTE,
    LEAD_ROUTE,
    MAX_BODY_SIZE,
    QUALIFICATIONS,
    QUEUE_SEND_ROUTE,
    REVIEW_STATUSES,
    SIGNAL_CONVERT_ROUTE,
    STAGES,
    STATIC_FILES,
    UNSUBSCRIBE_ROUTE,
    RequestBodyTooLarge,
    parse_path_and_query,
    parse_resource_id,
    query_int,
    query_text,
)
from lsgtm.webhook_auth import webhook_authorized
from lsgtm.workflow import (
    create_outreach_draft,
    qualify_lead,
    review_draft,
    transition_lead,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, db_path: DatabaseTarget, host: str, port: int):
        if host != "127.0.0.1":
            raise ValueError("The personal dashboard can only bind to 127.0.0.1.")
        self.db_path = resolve_database_target(db_path)
        initialize_database(self.db_path)
        if os.environ.get("LSGTM_SEED_DEMO", "").strip().lower() in {"1", "true", "yes"}:
            seed_demo_data(self.db_path)
        self.csrf_token = secrets.token_urlsafe(32)
        self.hosted = False
        super().__init__((host, port), DashboardHandler)


class DashboardHandler(BaseHTTPRequestHandler):
    server: DashboardServer
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self'; script-src 'self'; "
            "connect-src 'self' https://*.supabase.co; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'",
        )
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _json(self, status: int, payload: object) -> None:
        body = json.dumps(payload, ensure_ascii=True, default=str).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"error": message})

    def _hosted(self) -> bool:
        return bool(getattr(self.server, "hosted", False) or is_hosted())

    def _host_is_local(self) -> bool:
        if self._hosted():
            return True
        expected = f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host", "").lower() == expected

    def _origin_is_local(self) -> bool:
        if self._hosted():
            return True
        origin = self.headers.get("Origin", "")
        if not origin:
            return True
        allowed = {
            f"http://127.0.0.1:{self.server.server_port}",
            f"http://localhost:{self.server.server_port}",
        }
        if origin in allowed:
            return True
        return origin.startswith(("http://127.0.0.1:", "http://localhost:"))

    def _csrf_ok(self) -> bool:
        if self._hosted():
            return True
        return self.headers.get("X-LSGTM-CSRF", "") == self.server.csrf_token

    def _public_path(self, path: str) -> bool:
        return path in {
            "/",
            "/index.html",
            "/login",
            "/config.js",
            "/styles.css",
            "/app.js",
            "/lead-detail.js",
            "/login.js",
            "/api/health",
            "/api/csrf",
        } or path.startswith("/unsubscribe/")

    def _authorize_request(self, path: str) -> bool:
        if not self._hosted() or self._public_path(path) or path.startswith("/api/cron/"):
            return True
        if path == "/api/webhooks/reply":
            return True
        try:
            self._hosted_owner = owner_id_from_authorization(self.headers.get("Authorization", ""))
        except AuthError as error:
            self._error(HTTPStatus.UNAUTHORIZED, str(error))
            return False
        return True

    @staticmethod
    def _string(payload: dict[str, object], key: str, required: bool = True) -> str:
        value = payload.get(key, "")
        if not isinstance(value, str):
            raise ValueError(f"{key} must be text.")
        if required and not value.strip():
            raise ValueError(f"{key} is required.")
        return value

    def _read_json(self) -> dict[str, object]:
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise ValueError("Content-Type must be application/json.")
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise ValueError("Content-Length is required.")
        try:
            length = int(raw_length)
        except ValueError as error:
            raise ValueError("Content-Length must be a whole number.") from error
        if length < 1:
            raise ValueError("A JSON request body is required.")
        if length > MAX_BODY_SIZE:
            raise RequestBodyTooLarge("Request body is too large.")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
            raise ValueError("Request body must be valid UTF-8 JSON.") from error
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
        return payload

    def _owner_id(self) -> str:
        if self._hosted():
            return getattr(self, "_hosted_owner", "")
        return "local"

    def do_GET(self) -> None:
        if not self._host_is_local():
            self._error(HTTPStatus.FORBIDDEN, "Only the local dashboard host is allowed.")
            return
        path, query = parse_path_and_query(self.path)
        if path == "/api/health":
            status = ai_status()
            self._json(HTTPStatus.OK, {"ok": True, "ai": {"available": bool(status["available"])}})
            return
        if path == "/api/csrf":
            self._json(HTTPStatus.OK, {"csrf": self.server.csrf_token})
            return
        if path.startswith("/api/cron/"):
            self._handle_cron(path)
            return
        if not self._authorize_request(path):
            return
        if path == "/login":
            try:
                body = (STATIC_DIR / "login.html").read_bytes()
            except OSError:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "Login page is unavailable.")
                return
            page = body.decode("utf-8").replace(
                "__LSGTM_CSRF_TOKEN__", self.server.csrf_token
            )
            self._send(HTTPStatus.OK, page.encode("utf-8"), "text/html; charset=utf-8")
            return
        unsubscribe_match = UNSUBSCRIBE_ROUTE.fullmatch(path)
        if unsubscribe_match:
            try:
                result = handle_unsubscribe_token(self.server.db_path, unsubscribe_match.group(1))
            except ValueError as error:
                self._error(HTTPStatus.BAD_REQUEST, str(error))
                return
            body = (
                "<!doctype html><html><body><h1>You are unsubscribed</h1>"
                f"<p>{result['sender_email']} will not receive further outreach.</p>"
                "</body></html>"
            ).encode()
            self._send(HTTPStatus.OK, body, "text/html; charset=utf-8")
            return
        if path in {"/", "/index.html"}:
            try:
                body = (STATIC_DIR / "index.html").read_bytes()
            except OSError:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "Dashboard files are unavailable.")
                return
            page = body.decode("utf-8").replace(
                "__LSGTM_CSRF_TOKEN__", self.server.csrf_token
            )
            self._send(HTTPStatus.OK, page.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path in STATIC_FILES:
            file_name, content_type = STATIC_FILES[path]
            try:
                body = (STATIC_DIR / file_name).read_bytes()
            except OSError:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "Dashboard files are unavailable.")
                return
            self._send(HTTPStatus.OK, body, content_type)
            return
        try:
            if path == "/api/channels":
                self._json(HTTPStatus.OK, list_channel_statuses())
                return
            channel_match = CHANNEL_STATUS_ROUTE.fullmatch(path)
            if channel_match:
                status = get_channel_status(channel_match.group(1))
                if status is None:
                    self._error(HTTPStatus.NOT_FOUND, "Channel not found.")
                else:
                    self._json(HTTPStatus.OK, status)
                return
            if path == "/api/hunt":
                from lsgtm.hunt import hunt_status

                self._json(HTTPStatus.OK, hunt_status(self.server.db_path))
                return
            if path == "/api/onboarding":
                from lsgtm.communities import ensure_communities
                from lsgtm.filters import ensure_presets
                from lsgtm.hunt import get_hunt_settings
                from lsgtm.niches import ensure_niche_catalog

                self._json(
                    HTTPStatus.OK,
                    {
                        "settings": get_hunt_settings(self.server.db_path),
                        "niches": ensure_niche_catalog(self.server.db_path),
                        "communities": ensure_communities(self.server.db_path),
                        "presets": ensure_presets(self.server.db_path),
                    },
                )
                return
            if path == "/api/intent-signals":
                from lsgtm.intent_discovery import list_intent_signals

                kept_only = query_text(query, "kept_only") == "true"
                self._json(HTTPStatus.OK, list_intent_signals(self.server.db_path, kept_only=kept_only))
                return
            if path == "/api/qualified":
                from lsgtm.win_score import list_qualified_leads

                self._json(HTTPStatus.OK, list_qualified_leads(self.server.db_path))
                return
            if path == "/api/communities":
                from lsgtm.communities import ensure_communities

                self._json(HTTPStatus.OK, ensure_communities(self.server.db_path))
                return
            if path == "/api/niches":
                from lsgtm.niches import ensure_niche_catalog

                self._json(HTTPStatus.OK, ensure_niche_catalog(self.server.db_path))
                return
            if path == "/api/demand-radar":
                from lsgtm.niches import rank_niches

                self._json(HTTPStatus.OK, rank_niches(self.server.db_path))
                return
            if path == "/api/presets":
                from lsgtm.filters import ensure_presets

                self._json(HTTPStatus.OK, ensure_presets(self.server.db_path))
                return
            if path == "/api/motions":
                from lsgtm.motions import ensure_motions

                self._json(HTTPStatus.OK, ensure_motions(self.server.db_path))
                return
            if path == "/api/pricing":
                from lsgtm.offer_builder import ensure_pricing

                self._json(HTTPStatus.OK, ensure_pricing(self.server.db_path))
                return
            if path == "/api/services":
                from lsgtm.service_profile import ensure_service_profile

                self._json(HTTPStatus.OK, ensure_service_profile(self.server.db_path))
                return
            if path == "/api/demand":
                from lsgtm.free_sources import rank_demand
                from lsgtm.service_profile import ensure_service_profile

                services = ensure_service_profile(self.server.db_path)
                self._json(HTTPStatus.OK, rank_demand(list_buying_signals(self.server.db_path), services)[:25])
                return
            if path == "/api/linkedin/tasks":
                from lsgtm.reach import list_linkedin_tasks

                self._json(HTTPStatus.OK, list_linkedin_tasks(self.server.db_path))
                return
            if path == "/api/calls":
                from lsgtm.reach import list_call_tasks

                self._json(HTTPStatus.OK, list_call_tasks(self.server.db_path))
                return
            if path == "/api/analytics":
                self._json(HTTPStatus.OK, dashboard_analytics(self.server.db_path))
                return
            if path == "/api/summary":
                summary = dashboard_summary(self.server.db_path)
                summary["ai"] = ai_status()
                controls = get_controls(self.server.db_path)
                summary["controls"] = controls
                summary["budget"] = check_cost_circuit_breaker(self.server.db_path)
                summary["alerts"] = list_alerts(self.server.db_path, limit=10)
                summary["outbox"] = list_send_queue(self.server.db_path, limit=50)
                mode = str(controls["outreach_mode"])
                if mode == "PAUSED":
                    badge = f"Paused · {controls.get('pause_reason') or 'outreach halted'}"
                elif mode == "AUTO_SEND":
                    badge = (
                        f"Auto-send · {controls['sends_per_inbox_min']}–"
                        f"{controls['sends_per_inbox_max']}/inbox/day"
                    )
                else:
                    badge = "Draft only · human approval required"
                if not controls["discovery_enabled"]:
                    badge += " · discovery paused"
                summary["status_badge"] = badge
                self._json(HTTPStatus.OK, summary)
                return
            if path == "/api/controls":
                self._json(HTTPStatus.OK, get_controls(self.server.db_path))
                return
            if path == "/api/alerts":
                unack = query_text(query, "unacknowledged") == "true"
                self._json(
                    HTTPStatus.OK,
                    list_alerts(self.server.db_path, unacknowledged_only=unack, limit=50),
                )
                return
            if path == "/api/suppression":
                self._json(HTTPStatus.OK, list_suppressions(self.server.db_path, limit=100))
                return
            if path == "/api/domains":
                self._json(HTTPStatus.OK, list_sending_domains(self.server.db_path))
                return
            if path == "/api/integrations/upwork/status":
                self._json(
                    HTTPStatus.OK,
                    get_upwork_status(self.server.db_path, self._owner_id()),
                )
                return
            if path == "/api/integrations/upwork/jobs":
                status_filter = query_text(query, "status")
                self._json(
                    HTTPStatus.OK,
                    list_upwork_jobs(
                        self.server.db_path, self._owner_id(), status=status_filter
                    ),
                )
                return
            if path == "/api/integrations":
                upwork = get_upwork_status(self.server.db_path, self._owner_id())
                linkedin_ok = bool(
                    os.environ.get("LINKEDIN_CLIENT_ID")
                    and os.environ.get("LINKEDIN_CLIENT_SECRET")
                )
                x_ok = bool(
                    os.environ.get("X_CLIENT_ID") and os.environ.get("X_CLIENT_SECRET")
                )
                self._json(
                    HTTPStatus.OK,
                    [
                        {
                            "id": "upwork",
                            "label": "Upwork",
                            "protocol": "OAuth 2.0 + GraphQL",
                            "configured": bool(upwork["configured"]),
                            "status": upwork["status"],
                            "display_name": upwork.get("display_name", ""),
                            "connect_path": "/api/integrations/upwork/connect",
                        },
                        {
                            "id": "linkedin",
                            "label": "LinkedIn",
                            "protocol": "OAuth 2.0",
                            "configured": linkedin_ok,
                            "status": "ready" if linkedin_ok else "not_configured",
                            "display_name": "",
                            "connect_path": "",
                        },
                        {
                            "id": "x",
                            "label": "X",
                            "protocol": "OAuth 2.0 PKCE",
                            "configured": x_ok,
                            "status": "ready" if x_ok else "not_configured",
                            "display_name": "",
                            "connect_path": "",
                        },
                    ],
                )
                return
            if path == "/api/keywords":
                self._json(HTTPStatus.OK, list_niche_keywords(self.server.db_path))
                return
            if path == "/api/outbox":
                self._json(HTTPStatus.OK, list_send_queue(self.server.db_path, limit=100))
                return
            if path == "/api/replies":
                from lsgtm.db import database

                with database(self.server.db_path) as connection:
                    rows = connection.execute(
                        "SELECT * FROM reply_events ORDER BY id DESC LIMIT 100"
                    ).fetchall()
                self._json(HTTPStatus.OK, [dict(row) for row in rows])
                return
            if path == "/api/signals":
                source = query_text(query, "source")
                min_score = query_int(query, "min_score", 0)
                qualified_only = query_text(query, "qualified_only") == "true"
                self._json(
                    HTTPStatus.OK,
                    list_buying_signals(
                        self.server.db_path,
                        source=source,
                        min_score=min_score,
                        qualified_only=qualified_only,
                    ),
                )
                return
            if path == "/api/discovery/eligibility":
                domain = query_text(query, "domain")
                email = query_text(query, "email")
                self._json(
                    HTTPStatus.OK,
                    check_discovery_eligibility(
                        self.server.db_path, domain=domain, email=email
                    ),
                )
                return
            if path == "/api/ai/usage":
                usage = AiTelemetryStore(self.server.db_path).usage_summary()
                usage["budget"] = check_cost_circuit_breaker(self.server.db_path)
                self._json(HTTPStatus.OK, usage)
                return
            if path == "/api/leads":
                page = query_int(query, "page", 1)
                page_size = query_int(query, "page_size", 25)
                stage = query_text(query, "stage")
                qualification = query_text(query, "qualification")
                search = query_text(query, "q")
                if stage and stage not in STAGES:
                    raise ValueError("Unknown pipeline stage.")
                if qualification and qualification not in QUALIFICATIONS:
                    raise ValueError("Unknown qualification status.")
                self._json(
                    HTTPStatus.OK,
                    search_leads(
                        self.server.db_path, stage, qualification, search, page, page_size
                    ),
                )
                return
            if path == "/api/drafts":
                status = query_text(query, "status")
                if status and status not in REVIEW_STATUSES:
                    raise ValueError("Unknown draft status.")
                self._json(
                    HTTPStatus.OK,
                    list_drafts(self.server.db_path, status=status, limit=100),
                )
                return
            lead_match = LEAD_ROUTE.fullmatch(path)
            if lead_match and lead_match.group(2) == "dossier":
                from lsgtm.dossier import get_dossier

                self._json(HTTPStatus.OK, get_dossier(self.server.db_path, parse_resource_id(lead_match.group(1))))
                return
            if lead_match and lead_match.group(2) == "brief":
                from lsgtm.offer_builder import call_brief

                self._json(HTTPStatus.OK, call_brief(self.server.db_path, parse_resource_id(lead_match.group(1))))
                return
            if lead_match and lead_match.group(2) is None:
                self._json(
                    HTTPStatus.OK,
                    get_lead(self.server.db_path, parse_resource_id(lead_match.group(1))),
                )
                return
        except ValueError as error:
            status = HTTPStatus.NOT_FOUND if "was not found" in str(error) else HTTPStatus.BAD_REQUEST
            self._error(status, str(error))
            return
        except (sqlite3.Error, DatabaseError):
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "The local database operation failed.")
            return
        self._error(HTTPStatus.NOT_FOUND, "Route not found.")

    def do_DELETE(self) -> None:
        if not self._host_is_local() or not self._origin_is_local():
            self._error(HTTPStatus.FORBIDDEN, "Only same-origin local requests are allowed.")
            return
        if not self._csrf_ok():
            self._error(HTTPStatus.FORBIDDEN, "The local request token is missing or invalid.")
            return
        try:
            path, _ = parse_path_and_query(self.path)
            if not self._authorize_request(path):
                return
            keyword_match = KEYWORD_ROUTE.fullmatch(path)
            if keyword_match:
                delete_niche_keyword(
                    self.server.db_path, parse_resource_id(keyword_match.group(1))
                )
                self._json(HTTPStatus.OK, {"deleted": True})
                return
            self._error(HTTPStatus.NOT_FOUND, "Route not found.")
        except ValueError as error:
            status = HTTPStatus.NOT_FOUND if "was not found" in str(error) else HTTPStatus.BAD_REQUEST
            self._error(status, str(error))
        except (sqlite3.Error, DatabaseError):
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "The local database operation failed.")

    def do_PATCH(self) -> None:
        if not self._host_is_local() or not self._origin_is_local():
            self._error(HTTPStatus.FORBIDDEN, "Only same-origin local requests are allowed.")
            return
        if not self._csrf_ok():
            self._error(HTTPStatus.FORBIDDEN, "The local request token is missing or invalid.")
            return
        try:
            payload = self._read_json()
            path, _ = parse_path_and_query(self.path)
            if not self._authorize_request(path):
                return
            if path == "/api/controls":
                self._json(HTTPStatus.OK, update_controls(self.server.db_path, payload))
                return
            if path.startswith("/api/pricing/"):
                from lsgtm.offer_builder import save_pricing

                self._json(HTTPStatus.OK, save_pricing(self.server.db_path, path.rsplit("/", 1)[-1], payload))
                return
            if path.startswith("/api/services/"):
                from lsgtm.service_profile import save_service_profile

                self._json(HTTPStatus.OK, save_service_profile(self.server.db_path, path.rsplit("/", 1)[-1], payload))
                return
            self._error(HTTPStatus.NOT_FOUND, "Route not found.")
        except RequestBodyTooLarge as error:
            self.close_connection = True
            self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, str(error))
        except ValueError as error:
            self._error(HTTPStatus.BAD_REQUEST, str(error))
        except (sqlite3.Error, DatabaseError):
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "The local database operation failed.")

    def do_POST(self) -> None:
        if not self._host_is_local() or not self._origin_is_local():
            self._error(HTTPStatus.FORBIDDEN, "Only same-origin local requests are allowed.")
            return
        path, _ = parse_path_and_query(self.path)
        if path.startswith("/api/cron/"):
            self._handle_cron(path)
            return
        if path == "/api/webhooks/reply" and self._hosted():
            raw_length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(raw_length) if raw_length else b"{}"
            if not webhook_authorized(
                provided_secret=self.headers.get("X-LSGTM-Webhook-Secret", ""),
                provided_signature=self.headers.get("X-LSGTM-Signature", ""),
                body=raw,
                require_configured=True,
            ):
                self._error(HTTPStatus.UNAUTHORIZED, "Webhook authentication failed.")
                return
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._error(HTTPStatus.BAD_REQUEST, "Request body must be valid UTF-8 JSON.")
                return
            try:
                self._dispatch_post(path, payload if isinstance(payload, dict) else {})
            except ValueError as error:
                self._error(HTTPStatus.BAD_REQUEST, str(error))
            return
        if path != "/api/webhooks/reply" and not self._csrf_ok():
            self._error(HTTPStatus.FORBIDDEN, "The local request token is missing or invalid.")
            return
        if not self._authorize_request(path):
            return
        try:
            payload = self._read_json()
            self._dispatch_post(path, payload)
        except RequestBodyTooLarge as error:
            self.close_connection = True
            self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, str(error))
        except ValueError as error:
            status = HTTPStatus.NOT_FOUND if "was not found" in str(error) else HTTPStatus.BAD_REQUEST
            self._error(status, str(error))
        except (sqlite3.Error, DatabaseError):
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "The local database operation failed.")
        except (BrokenPipeError, ConnectionResetError):
            return
        except OSError:
            self._error(HTTPStatus.BAD_REQUEST, "The local model service could not be reached.")

    def _dispatch_post(self, path: str, payload: dict[str, object]) -> None:
        if path == "/api/webhooks/reply":
            is_hard_bounce = payload.get("is_hard_bounce", False)
            if not isinstance(is_hard_bounce, bool):
                raise ValueError("is_hard_bounce must be true or false.")
            lead_id_raw = payload.get("lead_id")
            lead_id: int | None = None
            if lead_id_raw is not None:
                if isinstance(lead_id_raw, bool) or not isinstance(lead_id_raw, int):
                    raise ValueError("lead_id must be a whole number.")
                lead_id = lead_id_raw
            result = handle_reply_event(
                self.server.db_path,
                sender_email=self._string(payload, "sender_email"),
                subject=self._string(payload, "subject", required=False),
                body=self._string(payload, "body", required=False),
                lead_id=lead_id,
                event_type=self._string(payload, "event_type", required=False) or "reply",
                is_hard_bounce=is_hard_bounce,
            )
            self._json(HTTPStatus.OK, result)
            return

        if path == "/api/suppression":
            suppression_id = add_suppression(
                self.server.db_path,
                email=self._string(payload, "email", required=False),
                domain=self._string(payload, "domain", required=False),
                reason=self._string(payload, "reason", required=False) or "MANUAL",
                detail=self._string(payload, "detail", required=False),
            )
            self._json(HTTPStatus.CREATED, {"suppression_id": suppression_id})
            return

        if path == "/api/domains":
            sent_count = payload.get("sent_count", 0)
            bounce_count = payload.get("bounce_count", 0)
            if isinstance(sent_count, bool) or not isinstance(sent_count, int):
                raise ValueError("sent_count must be a whole number.")
            if isinstance(bounce_count, bool) or not isinstance(bounce_count, int):
                raise ValueError("bounce_count must be a whole number.")
            record = upsert_sending_domain(
                self.server.db_path,
                self._string(payload, "domain"),
                dkim_selector=self._string(payload, "dkim_selector", required=False) or "default",
                sent_count=sent_count,
                bounce_count=bounce_count,
            )
            self._json(HTTPStatus.OK, record)
            return

        if path == "/api/domains/check":
            self._json(
                HTTPStatus.OK,
                run_domain_deliverability_checks(self.server.db_path),
            )
            return

        if path == "/api/budget/check":
            self._json(HTTPStatus.OK, check_cost_circuit_breaker(self.server.db_path))
            return

        if path == "/api/integrations/upwork/connect":
            self._json(
                HTTPStatus.OK,
                build_authorization_url(self.server.db_path, self._owner_id()),
            )
            return

        if path == "/api/integrations/upwork/callback":
            result = complete_oauth_callback(
                self.server.db_path,
                self._owner_id(),
                code=self._string(payload, "code"),
                state=self._string(payload, "state"),
            )
            self._json(HTTPStatus.OK, result)
            return

        if path == "/api/integrations/upwork/disconnect":
            self._json(
                HTTPStatus.OK,
                disconnect_upwork(self.server.db_path, self._owner_id()),
            )
            return

        if path == "/api/keywords":
            weight_raw = payload.get("weight", 10)
            if isinstance(weight_raw, bool) or not isinstance(weight_raw, int):
                raise ValueError("weight must be a whole number.")
            self._json(
                HTTPStatus.CREATED,
                add_niche_keyword(
                    self.server.db_path,
                    self._string(payload, "keyword"),
                    weight=weight_raw,
                ),
            )
            return

        if path == "/api/signals":
            record = record_buying_signal(
                self.server.db_path,
                source=self._string(payload, "source"),
                external_id=self._string(payload, "external_id"),
                title=self._string(payload, "title"),
                body=self._string(payload, "body", required=False),
                source_url=self._string(payload, "source_url"),
                author=self._string(payload, "author", required=False),
                company_name=self._string(payload, "company_name", required=False),
                company_domain=self._string(payload, "company_domain", required=False),
                contact_email=self._string(payload, "contact_email", required=False),
            )
            self._json(HTTPStatus.CREATED, record)
            return

        convert_match = SIGNAL_CONVERT_ROUTE.fullmatch(path)
        if convert_match:
            self._json(
                HTTPStatus.OK,
                convert_signal_to_lead(
                    self.server.db_path,
                    parse_resource_id(convert_match.group(1)),
                    owner_id=self._owner_id(),
                    contact_name=self._string(payload, "contact_name", required=False),
                    service_interest=self._string(payload, "service_interest", required=False),
                ),
            )
            return

        if path == "/api/signals/import/csv":
            self._json(
                HTTPStatus.OK,
                import_signals_csv(
                    self.server.db_path,
                    self._string(payload, "csv"),
                    owner_id=self._owner_id(),
                ),
            )
            return

        if path == "/api/signals/pull/reddit":
            limit_raw = payload.get("limit", 10)
            if isinstance(limit_raw, bool) or not isinstance(limit_raw, int):
                raise ValueError("limit must be a whole number.")
            self._json(
                HTTPStatus.OK,
                fetch_reddit_signals(
                    self.server.db_path,
                    self._string(payload, "query"),
                    limit=limit_raw,
                    subreddit=self._string(payload, "subreddit", required=False),
                    owner_id=self._owner_id(),
                ),
            )
            return

        if path == "/api/integrations/upwork/sync":
            token = load_upwork_access_token(self._owner_id())
            if not token:
                raise ValueError("Connect Upwork before syncing jobs.")
            synced = sync_marketplace_jobs(
                self.server.db_path,
                self._owner_id(),
                token,
                query=self._string(payload, "query", required=False),
            )
            imported = import_upwork_jobs_as_signals(self.server.db_path, self._owner_id())
            self._json(HTTPStatus.OK, {"sync": synced, "signals": imported})
            return

        queue_match = QUEUE_SEND_ROUTE.fullmatch(path)
        if queue_match:
            approved = approve_queue_send(
                self.server.db_path, parse_resource_id(queue_match.group(1))
            )
            processed = process_send_queue(self.server.db_path)
            self._json(HTTPStatus.OK, {"queue_item": approved, "processed": processed})
            return

        if path == "/api/outbox/process":
            self._json(HTTPStatus.OK, process_send_queue(self.server.db_path))
            return

        if path == "/api/inbox/poll":
            self._json(HTTPStatus.OK, poll_inbox(self.server.db_path))
            return

        if path == "/api/onboarding":
            from lsgtm.hunt import save_hunt_settings

            self._json(HTTPStatus.OK, save_hunt_settings(self.server.db_path, payload))
            return
        if path == "/api/hunt/start":
            from lsgtm.hunt import start_hunt

            self._json(HTTPStatus.OK, start_hunt(self.server.db_path, payload))
            return
        if path == "/api/hunt/step":
            from lsgtm.hunt import step_hunt

            live = payload.get("live")
            self._json(HTTPStatus.OK, step_hunt(self.server.db_path, live=None if live is None else bool(live)))
            return
        if path == "/api/discovery/intent":
            from lsgtm.intent_discovery import run_intent_discovery

            self._json(HTTPStatus.OK, run_intent_discovery(self.server.db_path, live=True))
            return
        if path == "/api/communities/run":
            from lsgtm.communities import run_communities

            self._json(HTTPStatus.OK, run_communities(self.server.db_path))
            return
        if path == "/api/communities":
            from lsgtm.communities import save_community

            self._json(HTTPStatus.OK, save_community(self.server.db_path, payload))
            return
        if path == "/api/presets":
            from lsgtm.filters import save_preset

            self._json(HTTPStatus.OK, save_preset(self.server.db_path, payload))
            return
        if path == "/api/pipeline/proven":
            from lsgtm.proven_pipeline import run_proven_pipeline

            self._json(HTTPStatus.OK, run_proven_pipeline(self.server.db_path, live=True))
            return
        if path == "/api/discovery/free":
            from lsgtm.free_sources import run_free_discovery

            self._json(HTTPStatus.OK, run_free_discovery(self.server.db_path))
            return
        if path.startswith("/api/calls/") and path.endswith("/outcome"):
            from lsgtm.reach import log_call_outcome

            task_id = parse_resource_id(path.split("/")[3])
            self._json(HTTPStatus.OK, log_call_outcome(self.server.db_path, task_id, self._string(payload, "outcome")))
            return
        if path.startswith("/api/linkedin/tasks/") and path.endswith("/status"):
            from lsgtm.reach import update_linkedin_status

            task_id = parse_resource_id(path.split("/")[4])
            self._json(HTTPStatus.OK, update_linkedin_status(self.server.db_path, task_id, self._string(payload, "status")))
            return
        if path == "/api/calls/build":
            from lsgtm.reach import build_call_list

            self._json(HTTPStatus.OK, build_call_list(self.server.db_path))
            return
        if path == "/api/scheduler/run":
            job = self._string(payload, "job", required=False) or "hourly"
            self._json(
                HTTPStatus.OK,
                run_scheduler_tick(self.server.db_path, job=job, owner_id=self._owner_id()),
            )
            return

        if path == "/api/signals/pull/hn":
            limit_raw = payload.get("limit", 15)
            if isinstance(limit_raw, bool) or not isinstance(limit_raw, int):
                raise ValueError("limit must be a whole number.")
            self._json(
                HTTPStatus.OK,
                fetch_hn_algolia_signals(
                    self.server.db_path,
                    self._string(payload, "query"),
                    limit=limit_raw,
                ),
            )
            return

        if path == "/api/leads":
            company_id, lead_id = add_lead_with_company(
                self.server.db_path,
                self._string(payload, "company_name"),
                self._string(payload, "company_domain", required=False),
                self._string(payload, "contact_name"),
                self._string(payload, "role", required=False),
                self._string(payload, "service_interest"),
                self._string(payload, "email", required=False),
            )
            self._json(
                HTTPStatus.CREATED,
                {"company_id": company_id, "lead_id": lead_id},
            )
            return

        draft_match = DRAFT_REVIEW_ROUTE.fullmatch(path)
        if draft_match:
            result = review_draft(
                self.server.db_path,
                parse_resource_id(draft_match.group(1)),
                self._string(payload, "decision"),
                self._string(payload, "note", required=False),
            )
            self._json(HTTPStatus.OK, result)
            return

        lead_match = LEAD_ROUTE.fullmatch(path)
        if not lead_match or not lead_match.group(2):
            self._error(HTTPStatus.NOT_FOUND, "Route not found.")
            return
        lead_id = parse_resource_id(lead_match.group(1))
        action = lead_match.group(2)
        if action == "evidence":
            verified = payload.get("verified", False)
            if not isinstance(verified, bool):
                raise ValueError("verified must be true or false.")
            result = add_evidence(
                self.server.db_path,
                lead_id,
                self._string(payload, "claim"),
                self._string(payload, "source_url"),
                self._string(payload, "observed_at"),
                verified,
            )
            self._json(HTTPStatus.CREATED, {"evidence_id": result})
        elif action == "activities":
            result = add_activity(
                self.server.db_path,
                lead_id,
                self._string(payload, "activity_type"),
                self._string(payload, "note"),
            )
            self._json(HTTPStatus.CREATED, {"activity_id": result})
        elif action == "qualification":
            qualify_lead(
                self.server.db_path,
                lead_id,
                self._string(payload, "result"),
                self._string(payload, "reason"),
            )
            self._json(HTTPStatus.OK, {"lead_id": lead_id, "qualification": payload["result"]})
        elif action == "stage":
            stage = self._string(payload, "stage")
            transition_lead(self.server.db_path, lead_id, stage)
            self._json(HTTPStatus.OK, {"lead_id": lead_id, "stage": stage})
        elif action == "suppress":
            set_do_not_contact(self.server.db_path, lead_id, True)
            self._json(HTTPStatus.OK, {"lead_id": lead_id, "do_not_contact": True})
        elif action == "cooldown":
            days_raw = payload.get("days")
            days: int | None = None
            if days_raw is not None:
                if isinstance(days_raw, bool) or not isinstance(days_raw, int):
                    raise ValueError("days must be a whole number.")
                days = days_raw
            next_eligible = apply_reaudit_cooldown(
                self.server.db_path,
                lead_id=lead_id,
                days=days,
                reason=self._string(payload, "reason", required=False),
            )
            self._json(
                HTTPStatus.OK,
                {"lead_id": lead_id, "next_eligible_at": next_eligible},
            )
        elif action == "drafts":
            channel = self._string(payload, "channel")
            model = self._string(payload, "ollama_model", required=False)
            result = create_outreach_draft(self.server.db_path, lead_id, channel, model)
            self._json(HTTPStatus.CREATED, result)
        elif action == "dossier":
            from lsgtm.dossier import build_dossier
            from lsgtm.win_score import score_lead

            dossier = build_dossier(self.server.db_path, lead_id)
            score = score_lead(self.server.db_path, lead_id)
            self._json(HTTPStatus.OK, {"dossier": dossier, "score": score})
        elif action == "offer":
            from lsgtm.offer_builder import build_offer

            self._json(HTTPStatus.OK, build_offer(self.server.db_path, lead_id))
        elif action == "audit":
            from lsgtm.site_audit import audit_lead_website

            self._json(HTTPStatus.OK, audit_lead_website(self.server.db_path, lead_id))
        elif action == "linkedin":
            from lsgtm.reach import create_linkedin_task

            self._json(
                HTTPStatus.CREATED,
                create_linkedin_task(
                    self.server.db_path,
                    lead_id,
                    self._string(payload, "profile_url", required=False),
                ),
            )
        elif action == "enrich":
            self._json(
                HTTPStatus.OK,
                enrich_lead(
                    self.server.db_path,
                    lead_id,
                    owner_id=self._owner_id(),
                    fetch_website=False,
                ),
            )


    def _handle_cron(self, path: str) -> None:
        if not cron_authorized(self.headers.get("Authorization", "")):
            self._error(HTTPStatus.UNAUTHORIZED, "Cron authentication failed.")
            return
        job = path.rsplit("/", 1)[-1]
        if job not in {"hourly", "daily", "send", "replies"}:
            self._error(HTTPStatus.NOT_FOUND, "Unknown cron job.")
            return
        self._json(HTTPStatus.OK, run_scheduler_tick(self.server.db_path, job=job))

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin", "*"))
        self.send_header("Access-Control-Allow-Headers", "authorization, content-type, x-lsgtm-csrf, x-lsgtm-webhook-secret")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.end_headers()


def create_dashboard_server(
    db_path: DatabaseTarget, host: str = "127.0.0.1", port: int = 8765
) -> DashboardServer:
    return DashboardServer(db_path, host, port)
