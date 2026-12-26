from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lsgtm.db import initialize_database
from lsgtm.web import create_dashboard_server


def _database_target() -> tuple[object, tempfile.TemporaryDirectory[str] | None]:
    url = os.environ.get("LSGTM_SMOKE_DATABASE_URL", "").strip()
    if url:
        return url, None
    temp = tempfile.TemporaryDirectory()
    return Path(temp.name) / "smoke.sqlite3", temp


class ApiSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db_target, self.temp = _database_target()
        initialize_database(self.db_target)  # type: ignore[arg-type]
        self.server = create_dashboard_server(self.db_target, "127.0.0.1", 0)  # type: ignore[arg-type]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        if self.temp is not None:
            self.temp.cleanup()

    def request(self, path: str, method: str = "GET", body: dict[str, object] | None = None, csrf: bool = True):
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Host": f"127.0.0.1:{self.server.server_port}"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if method != "GET" and csrf:
            headers["Origin"] = self.origin
            headers["X-LSGTM-CSRF"] = self.server.csrf_token
        req = Request(f"{self.origin}{path}", data=data, headers=headers, method=method)
        return urlopen(req, timeout=8)

    def json(self, path: str, method: str = "GET", body: dict[str, object] | None = None):
        with self.request(path, method, body) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_health_reports_ai_off_without_providers(self) -> None:
        status, payload = self.json("/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertIn("ai", payload)
        self.assertIn("available", payload["ai"])
        self.assertIsInstance(payload["ai"]["available"], bool)
        self.assertNotIn("label", payload["ai"])

    def test_get_routes_happy_path(self) -> None:
        for path in (
            "/api/summary",
            "/api/analytics",
            "/api/controls",
            "/api/alerts",
            "/api/suppression",
            "/api/domains",
            "/api/channels",
            "/api/integrations",
            "/api/integrations/upwork/status",
            "/api/integrations/upwork/jobs",
            "/api/keywords",
            "/api/signals",
            "/api/outbox",
            "/api/replies",
            "/api/ai/usage",
            "/api/leads",
            "/api/drafts",
            "/api/discovery/eligibility?domain=example.com",
            "/api/services",
            "/api/intent-signals",
            "/api/qualified",
            "/api/pricing",
            "/api/linkedin/tasks",
            "/api/calls",
            "/api/demand",
            "/api/communities",
            "/api/niches",
            "/api/demand-radar",
            "/api/presets",
            "/api/motions",
        ):
            status, _payload = self.json(path)
            self.assertEqual(status, 200, path)

    def test_mutating_routes_reject_missing_csrf_and_bad_input(self) -> None:
        with self.assertRaises(HTTPError) as missing:
            self.request("/api/leads", "POST", {"company_name": "X"}, csrf=False)
        self.assertEqual(missing.exception.code, 403)

        with self.assertRaises(HTTPError) as bad:
            self.request("/api/leads", "POST", {"company_name": ""})
        self.assertEqual(bad.exception.code, 400)

        with self.assertRaises(HTTPError) as unknown:
            self.request("/api/does-not-exist")
        self.assertEqual(unknown.exception.code, 404)

    def test_core_write_flow(self) -> None:
        _status, created = self.json(
            "/api/leads",
            "POST",
            {
                "company_name": "Smoke Co",
                "company_domain": "smoke.example",
                "contact_name": "Alex Smoke",
                "service_interest": "Voice AI",
                "email": "alex@smoke.example",
            },
        )
        lead_id = created["lead_id"]
        self.json(f"/api/leads/{lead_id}/stage", "POST", {"stage": "researching"})
        self.json(
            f"/api/leads/{lead_id}/evidence",
            "POST",
            {
                "claim": "Looking for voice AI",
                "source_url": "https://example.com/smoke",
                "observed_at": "2026-12-20",
                "verified": True,
            },
        )
        self.json(
            f"/api/leads/{lead_id}/qualification",
            "POST",
            {"result": "qualified", "reason": "Verified fit"},
        )
        _status, draft = self.json(
            f"/api/leads/{lead_id}/drafts",
            "POST",
            {"channel": "email", "ollama_model": "missing-model"},
        )
        self.assertIn("Alex", draft["body"])
        self.json(f"/api/drafts/{draft['id']}/review", "POST", {"decision": "approved", "note": "ok"})
        _status, queue = self.json("/api/outbox")
        self.assertTrue(queue)
        self.json(f"/api/outbox/{queue[0]['id']}/send", "POST", {})
        self.json(
            "/api/webhooks/reply",
            "POST",
            {"sender_email": "alex@smoke.example", "subject": "Re", "body": "Please unsubscribe me"},
        )
        _status, lead = self.json(f"/api/leads/{lead_id}")
        self.assertTrue(lead["do_not_contact"])

        _status, signal = self.json(
            "/api/signals",
            "POST",
            {
                "source": "web",
                "external_id": "smoke-signal",
                "title": "Looking for voice ai receptionist, budget $2000",
                "body": "Need help with missed calls.",
                "source_url": "https://example.com/signal",
                "company_name": "Signal Co",
                "contact_email": "buyer@signal.example",
            },
        )
        self.json(f"/api/signals/{signal['id']}/convert", "POST", {})
        self.json("/api/keywords", "POST", {"keyword": "voice ai", "weight": 10})
        self.json("/api/controls", "PATCH", {"outreach_mode": "DRAFT_ONLY"})
        self.json("/api/suppression", "POST", {"email": "block@example.com", "reason": "MANUAL"})
        self.json("/api/domains", "POST", {"domain": "mail.example.com"})
        self.json("/api/budget/check", "POST", {})
        self.json(f"/api/leads/{lead_id}/enrich", "POST", {})
        self.json("/api/inbox/poll", "POST", {})
        self.json("/api/outbox/process", "POST", {})
        self.json("/api/scheduler/run", "POST", {"job": "replies"})
        self.json("/api/signals/import/csv", "POST", {"csv": "title,source_url\nNeed SMS AI,https://example.com/csv\n"})


if __name__ == "__main__":
    unittest.main()
