from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen

from lsgtm.db import initialize_database
from lsgtm.demo import seed_demo_data
from lsgtm.enrichment import enrich_lead, verify_email_mx
from lsgtm.http_guard import UnsafeURLError, assert_public_http_url
from lsgtm.inbox import MOCK_INBOX, poll_inbox
from lsgtm.outreach import MOCK_SENT, approve_queue_send, list_send_queue, process_send_queue
from lsgtm.repository import get_lead
from lsgtm.safeguards import is_suppressed
from lsgtm.signals import convert_signal_to_lead, record_buying_signal, score_buying_signal
from lsgtm.sources import fetch_reddit_signals, import_signals_csv
from lsgtm.web import create_dashboard_server
from lsgtm.workflow import create_outreach_draft, qualify_lead, review_draft, transition_lead


class SignalQualityTests(unittest.TestCase):
    def test_buyer_post_passes_and_vendor_launch_fails(self) -> None:
        buyer = score_buying_signal(
            "Looking for voice ai receptionist, budget $2000",
            "Our clinic is missing calls after hours.",
            source_url="https://reddit.com/r/smallbusiness/comments/abc",
            author="clinic_ops",
        )
        vendor = score_buying_signal(
            "Launch HN: VoiceAI receptionist – we built an AI that answers your calls",
            "Show HN: introducing our product. Sign up and try our voice AI receptionist free.",
            source_url="https://news.ycombinator.com/item?id=1",
            author="founder",
        )
        self.assertTrue(buyer["audit_passed"], buyer)
        self.assertGreaterEqual(buyer["confidence_score"], 75)
        self.assertEqual(buyer["intent_label"], "buyer")
        self.assertFalse(vendor["audit_passed"], vendor)
        self.assertEqual(vendor["intent_label"], "vendor")
        self.assertLess(vendor["confidence_score"], 75)


class PipelineFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "flow.sqlite3"
        initialize_database(self.db_path)
        MOCK_SENT.clear()
        MOCK_INBOX.clear()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_signal_to_mocked_send_and_unsubscribe_suppression(self) -> None:
        signal = record_buying_signal(
            self.db_path,
            source="reddit",
            external_id="flow-1",
            title="Looking for voice ai receptionist, budget $2000",
            body="We keep missing calls. Looking for help.",
            source_url="https://www.reddit.com/r/smallbusiness/comments/flow1",
            author="Maya Chen",
            company_name="Northside Family Clinic",
            company_domain="northsideclinic.example",
            contact_email="maya.chen@northsideclinic.example",
        )
        self.assertTrue(signal["audit_passed"])
        converted = convert_signal_to_lead(self.db_path, int(signal["id"]))
        lead_id = int(converted["lead_id"])
        enrich_lead(
            self.db_path,
            lead_id,
            mx_lookup=lambda domain: ["mx.northsideclinic.example"],
            fetch_website=False,
        )
        lead = get_lead(self.db_path, lead_id)
        self.assertTrue(lead["enrichment"]["mx_valid"])
        transition_lead(self.db_path, lead_id, "researching")
        qualify_lead(self.db_path, lead_id, "qualified", "Verified buyer signal")
        draft = create_outreach_draft(self.db_path, lead_id, "email")
        review_draft(self.db_path, int(draft["id"]), "approved", "Looks good")
        queued = list_send_queue(self.db_path)
        self.assertTrue(queued)
        self.assertEqual(queued[0]["status"], "queued")
        blocked = process_send_queue(self.db_path)
        self.assertEqual(blocked["sent"], 0)
        approve_queue_send(self.db_path, int(queued[0]["id"]))
        sent = process_send_queue(self.db_path)
        self.assertEqual(sent["sent"], 1)
        self.assertEqual(len(MOCK_SENT), 1)
        self.assertIn("unsubscribe", MOCK_SENT[0]["body"].lower())
        lead = get_lead(self.db_path, lead_id)
        self.assertGreaterEqual(len(lead["sequence_steps"]), 3)

        MOCK_INBOX.append(
            {
                "sender_email": "maya.chen@northsideclinic.example",
                "subject": "Please stop",
                "body": "Please unsubscribe me from future emails.",
                "uid": "1",
            }
        )
        replies = poll_inbox(self.db_path)
        self.assertEqual(replies["ingested"], 1)
        self.assertTrue(is_suppressed(self.db_path, email="maya.chen@northsideclinic.example"))

    def test_csv_and_reddit_sources_store_signals(self) -> None:
        csv_result = import_signals_csv(
            self.db_path,
            "title,source_url,body,company_name\n"
            "Looking for SMS AI,https://example.com/rfp,Need help with missed calls. Budget $1500,BrightPath\n",
        )
        self.assertEqual(csv_result["stored"], 1)

        def fake_reddit(url: str, timeout: int) -> tuple[int, dict[str, object]]:
            self.assertIn("reddit.com", url)
            return 200, {
                "data": {
                    "children": [
                        {
                            "data": {
                                "id": "rd1",
                                "title": "Looking for CRM automation, budget $3000",
                                "selftext": "We are losing leads from manual follow-up.",
                                "permalink": "/r/saas/comments/rd1",
                                "author": "ops",
                                "created_utc": 1766400000,
                            }
                        }
                    ]
                }
            }

        reddit = fetch_reddit_signals(self.db_path, "crm automation", transport=fake_reddit)
        self.assertEqual(reddit["stored"], 1)

    def test_ssrf_guard_blocks_private_hosts(self) -> None:
        with self.assertRaises(UnsafeURLError):
            assert_public_http_url("http://127.0.0.1/admin")
        with self.assertRaises(UnsafeURLError):
            assert_public_http_url("http://169.254.169.254/latest/meta-data")

    def test_mx_check_uses_injected_lookup(self) -> None:
        result = verify_email_mx("a@example.com", mx_lookup=lambda domain: ["mx.example.com"])
        self.assertTrue(result["mx_valid"])

    def test_demo_seed_creates_dashboard_records(self) -> None:
        result = seed_demo_data(self.db_path)
        self.assertTrue(result["seeded"])
        self.assertGreaterEqual(int(result["signals"]), 25)
        self.assertGreaterEqual(int(result["leads"]), 15)

    def test_http_convert_and_outbox_routes(self) -> None:
        signal = record_buying_signal(
            self.db_path,
            source="web",
            external_id="http-1",
            title="Looking for voice ai receptionist, budget $2000",
            body="Need help with missed calls.",
            source_url="https://example.com/need-voice-ai",
            company_name="Clinic",
            contact_email="lead@clinic.example",
        )
        server = create_dashboard_server(self.db_path, "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        headers = {
            "Host": f"127.0.0.1:{server.server_port}",
            "Origin": base,
            "X-LSGTM-CSRF": server.csrf_token,
            "Content-Type": "application/json",
        }
        try:
            req = Request(
                f"{base}/api/signals/{signal['id']}/convert",
                data=json.dumps({}).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urlopen(req) as resp:
                converted = json.loads(resp.read().decode("utf-8"))
            self.assertIn("lead_id", converted)
            with urlopen(f"{base}/api/summary") as resp:
                summary = json.loads(resp.read().decode("utf-8"))
            self.assertIn("Draft only", summary["status_badge"])
            self.assertNotIn("1,000+/day", summary["status_badge"])
        finally:
            server.shutdown()
            server.server_close()


class WebhookAuthTests(unittest.TestCase):
    def test_lambda_webhook_requires_secret_when_configured(self) -> None:
        from lsgtm.lambda_handler import handler

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "lambda.sqlite3"
            event = {
                "rawPath": "/api/webhooks/reply",
                "requestContext": {"http": {"method": "POST"}},
                "headers": {},
                "body": json.dumps(
                    {
                        "sender_email": "unsub@lambda.example",
                        "subject": "Stop",
                        "body": "Please unsubscribe me",
                    }
                ),
            }
            with patch.dict(os.environ, {"WEBHOOK_SECRET": "top-secret"}, clear=False):
                denied = handler(event, db_target=db_path)
                self.assertEqual(denied["statusCode"], 401)
                event["headers"] = {"x-lsgtm-webhook-secret": "top-secret"}
                allowed = handler(event, db_target=db_path)
                self.assertEqual(allowed["statusCode"], 200)


if __name__ == "__main__":
    unittest.main()
