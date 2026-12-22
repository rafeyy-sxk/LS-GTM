from __future__ import annotations

import json
import secrets
import sqlite3
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from lsgtm.channels import get_channel_status, list_channel_statuses
from lsgtm.db import initialize_database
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
from lsgtm.workflow import (
    create_outreach_draft,
    qualify_lead,
    review_draft,
    transition_lead,
)
from lsgtm.web_protocol import (
    CHANNEL_STATUS_ROUTE,
    DRAFT_REVIEW_ROUTE,
    LEAD_ROUTE,
    MAX_BODY_SIZE,
    QUALIFICATIONS,
    REVIEW_STATUSES,
    STATIC_FILES,
    STAGES,
    RequestBodyTooLarge,
    parse_path_and_query,
    parse_resource_id,
    query_int,
    query_text,
)


STATIC_DIR = Path(__file__).resolve().parent / "static"


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, db_path: str | Path, host: str, port: int):
        if host != "127.0.0.1":
            raise ValueError("The personal dashboard can only bind to 127.0.0.1.")
        initialize_database(db_path)
        self.db_path = Path(db_path).expanduser()
        self.csrf_token = secrets.token_urlsafe(32)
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
            "connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: object) -> None:
        body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"error": message})

    def _host_is_local(self) -> bool:
        expected = f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host", "").lower() == expected

    def _origin_is_local(self) -> bool:
        expected = f"http://127.0.0.1:{self.server.server_port}"
        return self.headers.get("Origin", "") == expected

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

    def do_GET(self) -> None:
        if not self._host_is_local():
            self._error(HTTPStatus.FORBIDDEN, "Only the local dashboard host is allowed.")
            return
        path, query = parse_path_and_query(self.path)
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
            if path == "/api/summary":
                self._json(HTTPStatus.OK, dashboard_summary(self.server.db_path))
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
        except sqlite3.Error:
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "The local database operation failed.")
            return
        self._error(HTTPStatus.NOT_FOUND, "Route not found.")

    def do_POST(self) -> None:
        if not self._host_is_local() or not self._origin_is_local():
            self._error(HTTPStatus.FORBIDDEN, "Only same-origin local requests are allowed.")
            return
        if self.headers.get("X-LSGTM-CSRF", "") != self.server.csrf_token:
            self._error(HTTPStatus.FORBIDDEN, "The local request token is missing or invalid.")
            return
        try:
            payload = self._read_json()
            path, _ = parse_path_and_query(self.path)
            self._dispatch_post(path, payload)
        except RequestBodyTooLarge as error:
            self.close_connection = True
            self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, str(error))
        except ValueError as error:
            status = HTTPStatus.NOT_FOUND if "was not found" in str(error) else HTTPStatus.BAD_REQUEST
            self._error(status, str(error))
        except sqlite3.Error:
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "The local database operation failed.")
        except OSError:
            self._error(HTTPStatus.BAD_REQUEST, "The local model service could not be reached.")

    def _dispatch_post(self, path: str, payload: dict[str, object]) -> None:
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
        elif action == "drafts":
            channel = self._string(payload, "channel")
            model = self._string(payload, "ollama_model", required=False)
            result = create_outreach_draft(self.server.db_path, lead_id, channel, model)
            self._json(HTTPStatus.CREATED, result)


def create_dashboard_server(
    db_path: str | Path, host: str = "127.0.0.1", port: int = 8765
) -> DashboardServer:
    return DashboardServer(db_path, host, port)
