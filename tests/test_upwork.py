from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lsgtm.db import initialize_database
from lsgtm.upwork import (
    UpworkConfig,
    build_authorization_url,
    complete_oauth_callback,
    disconnect_upwork,
    get_upwork_status,
    list_upwork_jobs,
    sync_marketplace_jobs,
    sync_upwork_profile,
)
from lsgtm.web import create_dashboard_server


class UpworkIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "lsgtm.sqlite3"
        initialize_database(self.db_path)
        self.config = UpworkConfig(
            client_id="test-client-id",
            client_secret="test-client-secret",
            redirect_uri="https://example.amplifyapp.com/api/integrations/upwork/callback",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_status_defaults_to_disconnected_and_unconfigured(self) -> None:
        status = get_upwork_status(
            self.db_path,
            "user-a",
            config=UpworkConfig(client_id="", client_secret="", redirect_uri=""),
        )
        self.assertEqual(status["status"], "disconnected")
        self.assertFalse(status["configured"])
        self.assertFalse(status["has_access_token"])

    def test_oauth_connect_and_callback_isolates_users_and_redacts_tokens(self) -> None:
        auth = build_authorization_url(self.db_path, "user-a", config=self.config)
        self.assertIn("https://www.upwork.com/ab/account-security/oauth2/authorize?", auth["authorization_url"])
        self.assertIn("state=", auth["authorization_url"])

        # Wrong state must be rejected
        with self.assertRaises(ValueError):
            complete_oauth_callback(
                self.db_path,
                "user-a",
                code="code-123",
                state="wrong-state",
                config=self.config,
            )

        def fake_transport(method, url, headers, body, timeout):
            self.assertEqual(method, "POST")
            self.assertEqual(url, "https://www.upwork.com/api/v3/oauth2/token")
            return 200, {
                "access_token": "raw-secret-access",
                "refresh_token": "raw-secret-refresh",
                "expires_in": 3600,
            }

        connected = complete_oauth_callback(
            self.db_path,
            "user-a",
            code="code-123",
            state=str(auth["state"]),
            config=self.config,
            transport=fake_transport,
        )
        self.assertEqual(connected["status"], "connected")
        self.assertTrue(connected["has_access_token"])
        self.assertNotIn("raw-secret-access", json.dumps(connected))

        # User B remains disconnected
        user_b = get_upwork_status(self.db_path, "user-b", config=self.config)
        self.assertEqual(user_b["status"], "disconnected")

        # Disconnect clears user A
        disconnected = disconnect_upwork(self.db_path, "user-a")
        self.assertEqual(disconnected["status"], "disconnected")
        self.assertFalse(disconnected["has_access_token"])

    def test_profile_and_job_sync_via_graphql_mock(self) -> None:
        def graphql_transport(method, url, headers, body, timeout):
            self.assertEqual(url, "https://api.upwork.com/graphql")
            self.assertEqual(headers["Authorization"], "Bearer token-abc")
            req = json.loads(body.decode("utf-8"))
            if "CurrentUserProfile" in req["query"]:
                return 200, {
                    "data": {
                        "user": {
                            "id": "u-99",
                            "name": "Abdul Test",
                            "nid": "0123456789abcdef",
                            "profile": {
                                "title": "AI Automation Engineer",
                                "skills": [{"name": "Python"}, {"name": "Voice AI"}],
                            },
                        }
                    }
                }
            return 200, {
                "data": {
                    "marketplaceJobPostings": {
                        "edges": [
                            {
                                "node": {
                                    "id": "job1",
                                    "title": "Build Voice AI Receptionist",
                                    "description": "Need automated booking agent",
                                    "createdDateTime": "2026-12-26T00:00:00Z",
                                    "client": {"location": {"country": "United States"}},
                                    "amount": {"displayValue": "$2,500"},
                                    "skills": [{"name": "Python"}, {"name": "Twilio"}],
                                }
                            }
                        ]
                    }
                }
            }

        profile = sync_upwork_profile(
            self.db_path, "user-a", "token-abc", transport=graphql_transport
        )
        self.assertEqual(profile["display_name"], "Abdul Test")
        self.assertEqual(profile["title"], "AI Automation Engineer")
        self.assertEqual(profile["skills"], ["Python", "Voice AI"])
        self.assertEqual(profile["profile_url"], "https://www.upwork.com/freelancers/~0123456789abcdef")

        sync_result = sync_marketplace_jobs(
            self.db_path,
            "user-a",
            "token-abc",
            query="Voice AI",
            transport=graphql_transport,
        )
        self.assertEqual(sync_result["fetched"], 1)
        self.assertEqual(sync_result["inserted"], 1)

        # Dedupe on re-sync
        repeat = sync_marketplace_jobs(
            self.db_path,
            "user-a",
            "token-abc",
            query="Voice AI",
            transport=graphql_transport,
        )
        self.assertEqual(repeat["inserted"], 0)

        jobs_a = list_upwork_jobs(self.db_path, "user-a")
        self.assertEqual(len(jobs_a), 1)
        self.assertEqual(jobs_a[0]["client_country"], "United States")
        self.assertEqual(list_upwork_jobs(self.db_path, "user-b"), [])

    def test_upwork_http_endpoints(self) -> None:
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
            with urlopen(f"{base}/api/integrations/upwork/status") as resp:
                status = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(status["status"], "disconnected")
            self.assertFalse(status["configured"])

            req = Request(
                f"{base}/api/integrations/upwork/connect",
                data=json.dumps({}).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(req)
            self.assertEqual(ctx.exception.code, 400)

            with urlopen(f"{base}/api/integrations/upwork/jobs") as resp:
                jobs = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(jobs, [])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
