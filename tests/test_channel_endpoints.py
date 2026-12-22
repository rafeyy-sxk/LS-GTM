import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lsgtm.web import create_dashboard_server


class ChannelEndpointTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.server = create_dashboard_server(
            Path(self.temp_dir.name) / "crm.sqlite3", port=0
        )
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp_dir.cleanup()

    def request(self, path, method="GET", body=None, headers=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        request_headers = dict(headers or {})
        if data is not None:
            request_headers["Content-Type"] = "application/json"
        request = Request(
            f"{self.origin}{path}",
            data=data,
            headers=request_headers,
            method=method,
        )
        return urlopen(request, timeout=5)

    def post_headers(self):
        return {
            "Origin": self.origin,
            "X-LSGTM-CSRF": self.server.csrf_token,
        }

    def test_channel_registry_reports_unconfigured_and_disabled_channels(self):
        with self.request("/api/channels") as response:
            channels = json.loads(response.read())

        channel_ids = {channel["id"] for channel in channels}
        self.assertTrue(
            {"email", "linkedin", "instagram", "x", "reddit", "discord"} <= channel_ids
        )
        self.assertTrue({"hacker_news", "community"} <= channel_ids)
        self.assertTrue(all(channel["status"] == "unconfigured" for channel in channels))
        self.assertTrue(all(channel["outbound_enabled"] is False for channel in channels))

        with self.request("/api/channels/linkedin/status") as response:
            linkedin = json.loads(response.read())
        self.assertEqual(linkedin["id"], "linkedin")
        self.assertFalse(linkedin["inbound_enabled"])

    def test_unknown_channel_status_returns_not_found(self):
        with self.assertRaises(HTTPError) as error:
            self.request("/api/channels/not-a-channel/status")
        self.assertEqual(error.exception.code, 404)

    def test_all_registered_channels_accept_local_draft_creation(self):
        created = json.loads(
            self.request(
                "/api/leads",
                method="POST",
                body={
                    "company_name": "Example Co",
                    "contact_name": "Alex Example",
                    "service_interest": "Voice AI",
                },
                headers=self.post_headers(),
            ).read()
        )
        lead_id = created["lead_id"]
        self.request(
            f"/api/leads/{lead_id}/stage",
            method="POST",
            body={"stage": "researching"},
            headers=self.post_headers(),
        ).close()
        self.request(
            f"/api/leads/{lead_id}/qualification",
            method="POST",
            body={"result": "qualified", "reason": "Verified service fit"},
            headers=self.post_headers(),
        ).close()
        self.request(
            f"/api/leads/{lead_id}/evidence",
            method="POST",
            body={
                "claim": "Hiring an operations manager",
                "source_url": "https://example.test/jobs",
                "observed_at": "2026-03-01",
                "verified": True,
            },
            headers=self.post_headers(),
        ).close()

        with self.request("/api/channels") as response:
            channels = json.loads(response.read())
        for channel in channels:
            with self.request(
                f"/api/leads/{lead_id}/drafts",
                method="POST",
                body={"channel": channel["id"]},
                headers=self.post_headers(),
            ) as response:
                draft = json.loads(response.read())
            self.assertEqual(draft["channel"], channel["id"])
            self.assertEqual(draft["status"], "pending_review")

    def test_send_route_is_not_available(self):
        with self.assertRaises(HTTPError) as error:
            self.request(
                "/api/channels/email/send",
                method="POST",
                body={},
                headers=self.post_headers(),
            )
        self.assertEqual(error.exception.code, 404)

    def test_lead_detail_activity_draft_list_and_suppression_routes(self):
        created = json.loads(
            self.request(
                "/api/leads",
                method="POST",
                body={
                    "company_name": "Example Co",
                    "contact_name": "Alex Example",
                    "service_interest": "Voice AI",
                },
                headers=self.post_headers(),
            ).read()
        )
        lead_id = created["lead_id"]

        with self.request(f"/api/leads/{lead_id}") as response:
            self.assertEqual(json.loads(response.read())["contact_name"], "Alex Example")

        self.request(
            f"/api/leads/{lead_id}/activities",
            method="POST",
            body={"activity_type": "note", "note": "Initial research started"},
            headers=self.post_headers(),
        ).close()
        with self.request(f"/api/leads/{lead_id}") as response:
            detail = json.loads(response.read())
        self.assertEqual(detail["activities"][0]["note"], "Initial research started")

        with self.request("/api/drafts") as response:
            self.assertEqual(json.loads(response.read()), [])

        self.request(
            f"/api/leads/{lead_id}/suppress",
            method="POST",
            body={},
            headers=self.post_headers(),
        ).close()
        with self.request(f"/api/leads/{lead_id}") as response:
            self.assertTrue(json.loads(response.read())["do_not_contact"])


if __name__ == "__main__":
    unittest.main()
