import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lsgtm.web import MAX_BODY_SIZE, create_dashboard_server


class DashboardHTTPTests(unittest.TestCase):
    def test_dashboard_should_reject_non_loopback_bind(self):
        with self.assertRaisesRegex(ValueError, "127.0.0.1"):
            create_dashboard_server(
                Path(self.temp_dir.name) / "not-started.sqlite3",
                host="0.0.0.0",
                port=0,
            )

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

    def test_dashboard_and_summary_should_be_available_locally(self):
        with self.request("/") as response:
            page = response.read().decode("utf-8")
        with self.request("/styles.css") as response:
            styles = response.read().decode("utf-8")
        with self.request("/app.js") as response:
            app_script = response.read().decode("utf-8")
        with self.request("/lead-detail.js") as response:
            detail_script = response.read().decode("utf-8")
        with self.request("/api/summary") as response:
            summary = json.loads(response.read())

        self.assertIn(self.server.csrf_token, page)
        self.assertIn(".workspace-grid", styles)
        self.assertIn("createLeadDetail", app_script)
        self.assertIn("createLeadDetail", detail_script)
        self.assertEqual(summary["lead_count"], 0)
        self.assertIn("pending_drafts", summary)

    def test_create_lead_endpoint_should_persist_local_records(self):
        with self.request(
            "/api/leads",
            method="POST",
            body={
                "company_name": "Example Co",
                "company_domain": "example.test",
                "contact_name": "Alex Example",
                "role": "Founder",
                "service_interest": "Voice AI",
                "email": "",
            },
            headers=self.post_headers(),
        ) as response:
            created = json.loads(response.read())

        with self.request("/api/leads") as response:
            result = json.loads(response.read())

        self.assertEqual(created["lead_id"], 1)
        self.assertEqual(result["leads"][0]["company_name"], "Example Co")

    def test_lead_can_move_through_qualification_and_draft_review(self):
        created = json.loads(
            self.request(
                "/api/leads",
                method="POST",
                body={
                    "company_name": "Example Co",
                    "company_domain": "example.test",
                    "contact_name": "Alex Example",
                    "role": "Founder",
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
        draft = json.loads(
            self.request(
                f"/api/leads/{lead_id}/drafts",
                method="POST",
                body={"channel": "email"},
                headers=self.post_headers(),
            ).read()
        )
        self.assertEqual(draft["status"], "pending_review")

        reviewed = json.loads(
            self.request(
                f"/api/drafts/{draft['id']}/review",
                method="POST",
                body={"decision": "approved", "note": "Reviewed locally"},
                headers=self.post_headers(),
            ).read()
        )
        self.assertEqual(reviewed["status"], "approved")

    def test_post_should_reject_missing_csrf_token(self):
        with self.assertRaises(HTTPError) as error:
            self.request(
                "/api/leads",
                method="POST",
                body={"company_name": "Blocked"},
                headers={"Origin": self.origin},
            )
        self.assertEqual(error.exception.code, 403)

    def test_api_should_reject_deeply_nested_json(self):
        body = b"[" * 5000 + b"0" + b"]" * 5000
        request = Request(
            f"{self.origin}/api/leads",
            data=body,
            headers={
                **self.post_headers(),
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request, timeout=5)
        self.assertEqual(error.exception.code, 400)

    def test_lead_search_should_handle_page_numbers_beyond_available_results(self):
        with self.request("/api/leads?page=999999999999999999999999") as response:
            result = json.loads(response.read())
        self.assertEqual(result["leads"], [])
        self.assertEqual(result["total"], 0)

    def test_api_should_reject_ids_outside_sqlite_integer_range(self):
        with self.assertRaises(HTTPError) as error:
            self.request("/api/leads/9999999999999999999")
        self.assertEqual(error.exception.code, 400)

    def test_evidence_should_reject_impossible_calendar_date(self):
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
        with self.assertRaises(HTTPError) as error:
            self.request(
                f"/api/leads/{created['lead_id']}/evidence",
                method="POST",
                body={
                    "claim": "Hiring",
                    "source_url": "https://example.test/jobs",
                    "observed_at": "2026-02-30",
                },
                headers=self.post_headers(),
            )
        self.assertEqual(error.exception.code, 400)

    def test_unqualified_lead_should_not_create_a_draft(self):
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
        with self.assertRaises(HTTPError) as error:
            self.request(
                f"/api/leads/{created['lead_id']}/drafts",
                method="POST",
                body={"channel": "email"},
                headers=self.post_headers(),
            )
        self.assertEqual(error.exception.code, 400)

    def test_post_should_reject_wrong_origin_without_changing_records(self):
        with self.assertRaises(HTTPError) as error:
            self.request(
                "/api/leads",
                method="POST",
                body={"company_name": "Blocked"},
                headers={
                    "Origin": "http://attacker.example",
                    "X-LSGTM-CSRF": self.server.csrf_token,
                },
            )

        self.assertEqual(error.exception.code, 403)
        with self.request("/api/summary") as response:
            self.assertEqual(json.loads(response.read())["lead_count"], 0)

    def test_post_should_reject_wrong_host(self):
        with self.assertRaises(HTTPError) as error:
            self.request(
                "/api/leads",
                method="POST",
                body={},
                headers={**self.post_headers(), "Host": "attacker.example"},
            )
        self.assertEqual(error.exception.code, 403)

    def test_post_should_reject_oversized_body(self):
        request = Request(
            f"{self.origin}/api/leads",
            data=b" " * (MAX_BODY_SIZE + 1),
            headers={
                **self.post_headers(),
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request, timeout=5)
        self.assertEqual(error.exception.code, 413)


if __name__ == "__main__":
    unittest.main()
