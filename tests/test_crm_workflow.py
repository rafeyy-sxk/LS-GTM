import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from lsgtm.assist import generate_ollama_draft
from lsgtm.db import initialize_database
from lsgtm.repository import (
    add_company,
    add_evidence,
    add_lead,
    get_lead,
    list_leads,
    set_do_not_contact,
)
from lsgtm.workflow import (
    create_outreach_draft,
    qualify_lead,
    review_draft,
    transition_lead,
)


class CRMWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "crm.sqlite3"
        initialize_database(self.db_path)
        self.company_id = add_company(self.db_path, "Example Co", "example.test")
        self.lead_id = add_lead(
            self.db_path,
            self.company_id,
            "Alex Example",
            "Founder",
            "SMS AI",
            "alex@example.test",
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_lead_and_evidence_should_round_trip_with_provenance(self):
        evidence_id = add_evidence(
            self.db_path,
            self.lead_id,
            "Hiring an operations manager",
            "https://example.test/careers",
            "2026-12-22",
            verified=True,
        )

        lead = get_lead(self.db_path, self.lead_id)

        self.assertEqual(lead["contact_name"], "Alex Example")
        self.assertEqual(lead["evidence"][0]["id"], evidence_id)
        self.assertEqual(lead["evidence"][0]["source_url"], "https://example.test/careers")
        self.assertEqual(lead["evidence"][0]["verified"], 1)

    def test_company_should_reject_domain_with_path_or_credentials(self):
        from lsgtm.repository import add_company

        with self.assertRaises(ValueError):
            add_company(self.db_path, "Bad Co", "https://user:pass@example.test/path")

    def test_evidence_should_reject_non_http_source_url(self):
        with self.assertRaises(ValueError):
            add_evidence(
                self.db_path,
                self.lead_id,
                "Unverified fact",
                "javascript:alert(1)",
                "2026-12-22",
            )

    def test_pipeline_should_reject_skipping_required_stage(self):
        with self.assertRaises(ValueError):
            transition_lead(self.db_path, self.lead_id, "won")

        self.assertEqual(get_lead(self.db_path, self.lead_id)["stage"], "new")

    def test_pipeline_should_allow_progression_and_list_leads(self):
        transition_lead(self.db_path, self.lead_id, "researching")
        qualify_lead(self.db_path, self.lead_id, "qualified", "Verified buyer fit")

        self.assertEqual(list_leads(self.db_path)[0]["stage"], "qualified")

    def test_draft_should_require_verified_evidence_and_start_pending_review(self):
        with self.assertRaises(ValueError):
            create_outreach_draft(self.db_path, self.lead_id, "email")

        transition_lead(self.db_path, self.lead_id, "researching")
        qualify_lead(self.db_path, self.lead_id, "qualified", "Verified buyer fit")
        add_evidence(
            self.db_path,
            self.lead_id,
            "Hiring an operations manager",
            "https://example.test/careers",
            "2026-12-22",
            verified=True,
        )
        draft = create_outreach_draft(self.db_path, self.lead_id, "email")

        self.assertEqual(draft["status"], "pending_review")
        self.assertIn("Hiring an operations manager", draft["body"])
        self.assertIn("https://example.test/careers", draft["body"])

    def test_approving_draft_should_only_record_local_review(self):
        transition_lead(self.db_path, self.lead_id, "researching")
        qualify_lead(self.db_path, self.lead_id, "qualified", "Verified buyer fit")
        add_evidence(
            self.db_path,
            self.lead_id,
            "Hiring an operations manager",
            "https://example.test/careers",
            "2026-12-22",
            verified=True,
        )
        draft = create_outreach_draft(self.db_path, self.lead_id, "email")
        reviewed = review_draft(self.db_path, draft["id"], "approved", "Reviewed locally")

        self.assertEqual(reviewed["status"], "approved")
        self.assertEqual(reviewed["review_note"], "Reviewed locally")
        lead = get_lead(self.db_path, self.lead_id)
        self.assertTrue(any(item["activity_type"] == "draft_review" for item in lead["activities"]))

    def test_suppressed_lead_should_not_get_outreach_draft(self):
        transition_lead(self.db_path, self.lead_id, "researching")
        qualify_lead(self.db_path, self.lead_id, "qualified", "Verified buyer fit")
        set_do_not_contact(self.db_path, self.lead_id, True)
        add_evidence(
            self.db_path,
            self.lead_id,
            "Hiring an operations manager",
            "https://example.test/careers",
            "2026-12-22",
            verified=True,
        )

        with self.assertRaises(ValueError):
            create_outreach_draft(self.db_path, self.lead_id, "email")

    def test_approval_should_recheck_suppression(self):
        transition_lead(self.db_path, self.lead_id, "researching")
        qualify_lead(self.db_path, self.lead_id, "qualified", "Verified buyer fit")
        add_evidence(
            self.db_path,
            self.lead_id,
            "Hiring an operations manager",
            "https://example.test/careers",
            "2026-12-22",
            verified=True,
        )
        draft = create_outreach_draft(self.db_path, self.lead_id, "email")
        set_do_not_contact(self.db_path, self.lead_id, True)

        with self.assertRaisesRegex(ValueError, "no longer eligible"):
            review_draft(self.db_path, draft["id"], "approved")

    def test_qualification_and_stage_should_roll_back_together(self):
        transition_lead(self.db_path, self.lead_id, "researching")
        from lsgtm.db import database

        with database(self.db_path) as connection:
            connection.execute(
                """CREATE TRIGGER reject_qualification_stage
                   BEFORE INSERT ON activities
                   WHEN NEW.activity_type = 'stage_change'
                   BEGIN SELECT RAISE(ABORT, 'test failure'); END"""
            )

        with self.assertRaises(sqlite3.IntegrityError):
            qualify_lead(self.db_path, self.lead_id, "qualified", "Verified fit")

        lead = get_lead(self.db_path, self.lead_id)
        self.assertEqual(lead["stage"], "researching")
        self.assertEqual(lead["qualification"], "pending")
        self.assertFalse(any(item["activity_type"] == "qualification" for item in lead["activities"]))

    @patch("lsgtm.assist.urlopen")
    def test_ollama_assist_should_use_local_endpoint_and_return_reviewable_text(self, mock_urlopen):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"response":"Hello there."}'
        mock_urlopen.return_value = response

        draft = generate_ollama_draft(
            {"contact_name": "Alex Example", "service_interest": "Voice AI"},
            [{"claim": "Hiring an operations manager", "source_url": "https://example.test"}],
            "email",
            "local-model",
        )

        request = mock_urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/generate")
        self.assertEqual(draft, "Hello there.")

    @patch("lsgtm.assist.urlopen")
    def test_ollama_assist_should_report_unavailable_local_service(self, mock_urlopen):
        from urllib.error import URLError

        mock_urlopen.side_effect = URLError("connection refused")

        with self.assertRaisesRegex(ValueError, "Local Ollama request failed"):
            generate_ollama_draft(
                {"contact_name": "Alex Example", "service_interest": "Voice AI"},
                [{"claim": "Hiring", "source_url": "https://example.test"}],
                "email",
                "local-model",
            )

    @patch("lsgtm.assist.urlopen")
    def test_ollama_assist_should_reject_malformed_response_shape(self, mock_urlopen):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"response":42}'
        mock_urlopen.return_value = response

        with self.assertRaisesRegex(ValueError, "must contain a text response"):
            generate_ollama_draft(
                {"contact_name": "Alex Example", "service_interest": "Voice AI"},
                [{"claim": "Hiring", "source_url": "https://example.test"}],
                "email",
                "local-model",
            )


if __name__ == "__main__":
    unittest.main()
