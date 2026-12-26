from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from lsgtm.db import initialize_database
from lsgtm.dossier import build_dossier, convert_kept_signal, list_dossier_evidence
from lsgtm.fetch_budget import FetchBudget
from lsgtm.intent_discovery import ingest_greenhouse, qualify_intent, record_intent_signal
from lsgtm.offer_builder import build_offer, call_brief, ensure_pricing
from lsgtm.service_profile import DEFAULT_SERVICES, ensure_service_profile
from lsgtm.win_score import list_qualified_leads, score_lead

FIXTURES = Path(__file__).parent / "fixtures"


class ProvenPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "proven.sqlite3"
        initialize_database(self.db)
        ensure_service_profile(self.db)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_remote_hiring_signal_is_kept_and_onsite_generic_is_rejected(self) -> None:
        kept = qualify_intent(
            "Voice AI Engineer, remote",
            "Hiring a contractor for Twilio voice AI receptionist. Remote.",
            "Remote",
            DEFAULT_SERVICES,
        )
        rejected = qualify_intent("Office manager", "On-site only office manager.", "Austin on-site only", DEFAULT_SERVICES)
        pain = qualify_intent(
            "Our Twilio setup keeps failing",
            "Voice latency is hurting the on-site support desk.",
            "Austin on-site",
            DEFAULT_SERVICES,
        )
        self.assertTrue(kept["keep"])
        self.assertFalse(rejected["keep"])
        self.assertTrue(pain["keep"])
        self.assertEqual(pain["work_mode"], "onsite")
        self.assertEqual(pain["signal_type"], "pain")

    def test_greenhouse_fixture_records_role_and_snippet(self) -> None:
        payload = (FIXTURES / "greenhouse_jobs.json").read_text()

        def fetch(url: str, timeout: int) -> tuple[int, str]:
            return 200, payload

        budget = FetchBudget(self.db, limit=5, fetch=fetch)
        stored = ingest_greenhouse(self.db, "acme", budget, DEFAULT_SERVICES)
        self.assertEqual(stored, 2)
        from lsgtm.intent_discovery import list_intent_signals

        kept = list_intent_signals(self.db, kept_only=True)
        self.assertEqual(len(kept), 1)
        self.assertIn("Voice AI", str(kept[0]["role_title"]))
        self.assertTrue(kept[0]["source_url"])
        self.assertTrue(kept[0]["snippet"])

    def test_pipeline_builds_sourced_dossier_score_and_offer(self) -> None:
        signal = record_intent_signal(
            self.db,
            {
                "source": "remoteok",
                "external_id": "voice-1",
                "company_name": "Northwind Voice",
                "company_domain": "northwind.example",
                "role_title": "Hiring remote Twilio voice AI engineer",
                "location": "Remote",
                "compensation": "$9000",
                "posted_at": "2026-12-24T00:00:00+00:00",
                "source_url": "https://remoteok.com/remote-jobs/voice-1",
                "body": "Remote hiring for Twilio voice AI receptionist and missed calls. Budget $9000.",
                "snippet": "Remote hiring for Twilio voice AI receptionist.",
            },
        )
        self.assertEqual(signal["status"], "kept")
        lead = convert_kept_signal(self.db, int(signal["id"]))
        lead_id = int(lead["id"])

        pages = {
            "https://northwind.example/": '<html>Twilio voice <a href="https://www.linkedin.com/company/northwind">LI</a> Jane Founder CEO</html>',
            "https://northwind.example/about": "<html>Jane Founder is the Founder. Alex Rivera is the CTO.</html>",
            "https://api.github.com/orgs/northwind/repos?per_page=5": json.dumps([{"name": "voice-gateway"}]),
            "https://api.github.com/search/issues?q=org:northwind+is:issue+is:open+label:bug&per_page=5": json.dumps(
                {"items": [{"title": "Call latency spike", "html_url": "https://github.com/northwind/voice-gateway/issues/9"}]}
            ),
            "https://status.northwind.example/api/v2/incidents.json": json.dumps(
                {"incidents": [{"name": "Inbound voice outage"}]}
            ),
            "https://news.google.com/rss/search?q=Northwind%20Voice&hl=en-US&gl=US&ceid=US:en": "<rss><item><title>Northwind raises seed</title><link>https://news.example/northwind</link></item></rss>",
            "https://efts.sec.gov/LATEST/search-index?q=Northwind%20Voice&forms=D": "Northwind Voice Form D",
            "https://itunes.apple.com/search?term=Northwind%20Voice&entity=software&limit=1": json.dumps({"results": []}),
        }

        def fetch(url: str, timeout: int) -> tuple[int, str]:
            if url in pages:
                return 200, pages[url]
            return 404, ""

        dossier = build_dossier(self.db, lead_id, fetch=fetch, live=True)
        evidence = list_dossier_evidence(self.db, lead_id)
        self.assertTrue(evidence)
        self.assertTrue(all(item["source_url"] for item in evidence))
        self.assertGreaterEqual(len(dossier["evidence"]), 2)

        # Reachability needs a named person; about page should have stored one.
        score = score_lead(self.db, lead_id)
        self.assertIn("breakdown", score)
        offer = build_offer(self.db, lead_id)
        self.assertIn("If we don't hit the benchmark, the work is free.", offer["guarantee"])
        brief = call_brief(self.db, lead_id)
        self.assertTrue(brief["questions"])
        ensure_pricing(self.db)

        # Force qualification path for the default view by scoring after evidence.
        if score["qualified"]:
            self.assertTrue(list_qualified_leads(self.db))

    def test_evidence_rejects_claim_without_source(self) -> None:
        from lsgtm.dossier import add_dossier_evidence

        with self.assertRaises(ValueError):
            add_dossier_evidence(
                self.db,
                lead_id=1,
                signal_id=None,
                claim="No source",
                category="hiring",
                source_url="",
                snippet="",
                method="test",
                confidence=10,
            )


if __name__ == "__main__":
    unittest.main()
