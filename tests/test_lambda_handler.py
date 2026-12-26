from __future__ import annotations

import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from lsgtm.lambda_handler import handler
from lsgtm.upwork import UpworkConfig, build_authorization_url


def _event(
    method: str,
    path: str,
    *,
    body: dict[str, object] | None = None,
    query: dict[str, str] | None = None,
    sub: str | None = None,
) -> dict[str, object]:
    request_context: dict[str, object] = {"http": {"method": method}}
    if sub is not None:
        request_context["authorizer"] = {"jwt": {"claims": {"sub": sub}}}
    event: dict[str, object] = {
        "rawPath": path,
        "requestContext": request_context,
    }
    if query is not None:
        event["queryStringParameters"] = query
    if body is not None:
        event["body"] = json.dumps(body)
    return event


class LambdaHandlerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "lambda.sqlite3"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_health_endpoint_does_not_require_auth(self) -> None:
        resp = handler(_event("GET", "/api/health"), db_target=self.db_path)
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(json.loads(str(resp["body"])), {"ok": True})

    def test_missing_jwt_sub_returns_401(self) -> None:
        resp = handler(_event("GET", "/api/controls"), db_target=self.db_path)
        self.assertEqual(resp["statusCode"], 401)

    def test_controls_get_and_patch_via_api_gateway_v2(self) -> None:
        get_resp = handler(_event("GET", "/api/controls", sub="cognito-a"), db_target=self.db_path)
        self.assertEqual(get_resp["statusCode"], 200)
        initial = json.loads(str(get_resp["body"]))
        self.assertTrue(initial["discovery_enabled"])
        self.assertEqual(initial["outreach_mode"], "DRAFT_ONLY")

        patch_resp = handler(
            _event(
                "PATCH",
                "/api/controls",
                body={"outreach_mode": "AUTO_SEND", "discovery_enabled": False},
                sub="cognito-a",
            ),
            db_target=self.db_path,
        )
        self.assertEqual(patch_resp["statusCode"], 200)
        updated = json.loads(str(patch_resp["body"]))
        self.assertFalse(updated["discovery_enabled"])
        self.assertEqual(updated["outreach_mode"], "AUTO_SEND")

    def test_reply_webhook_works_without_cognito_and_suppresses(self) -> None:
        event = _event(
            "POST",
            "/api/webhooks/reply",
            body={
                "sender_email": "unsub@lambda.example",
                "subject": "Stop",
                "body": "Please unsubscribe me",
            },
        )
        event["headers"] = {"x-lsgtm-webhook-secret": "test-webhook-secret"}
        with unittest.mock.patch.dict("os.environ", {"WEBHOOK_SECRET": "test-webhook-secret"}):
            resp = handler(event, db_target=self.db_path)
        self.assertEqual(resp["statusCode"], 200)
        payload = json.loads(str(resp["body"]))
        self.assertEqual(payload["classification"], "UNSUBSCRIBE")
        self.assertTrue(payload["suppressed"])

    def test_upwork_status_isolates_cognito_users(self) -> None:
        cfg = UpworkConfig(
            client_id="cid",
            client_secret="csec",
            redirect_uri="https://example.amplifyapp.com/api/integrations/upwork/callback",
        )
        # Ensure schema initialized first via handler
        handler(_event("GET", "/api/controls", sub="cognito-a"), db_target=self.db_path)
        build_authorization_url(self.db_path, "cognito-a", config=cfg)

        resp_a = handler(
            _event("GET", "/api/integrations/upwork/status", sub="cognito-a"),
            db_target=self.db_path,
        )
        resp_b = handler(
            _event("GET", "/api/integrations/upwork/status", sub="cognito-b"),
            db_target=self.db_path,
        )
        status_a = json.loads(str(resp_a["body"]))
        status_b = json.loads(str(resp_b["body"]))
        self.assertEqual(status_a["owner_id"], "cognito-a")
        self.assertEqual(status_a["status"], "pending_oauth")
        self.assertEqual(status_b["owner_id"], "cognito-b")
        self.assertEqual(status_b["status"], "disconnected")

        # Spoofed owner_id inside query/body cannot read cognito-a
        summary_b = handler(
            _event("GET", "/api/summary", query={"owner_id": "cognito-a"}, sub="cognito-b"),
            db_target=self.db_path,
        )
        self.assertEqual(json.loads(str(summary_b["body"]))["owner_id"], "cognito-b")


if __name__ == "__main__":
    unittest.main()
