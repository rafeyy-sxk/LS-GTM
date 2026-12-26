from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from lsgtm.db import initialize_database
from lsgtm.free_sources import fetch_remoteok, fetch_wwr, rank_demand
from lsgtm.service_profile import ensure_service_profile, score_against_services
from lsgtm.site_audit import audit_website
from lsgtm.templates import call_script, linkedin_note, render_template


class FreeStackTests(unittest.TestCase):
    def test_service_scorer_matches_buyer_and_explains(self) -> None:
        match = score_against_services(
            "Looking for voice ai receptionist, budget $2000",
            "We keep getting missed calls after hours.",
        )
        self.assertEqual(match["service_id"], "voice_ai")
        self.assertGreaterEqual(int(match["fit_score"]), 30)
        self.assertIn("missed calls", match["matched_pains"] + match["matched_keywords"])
        vendor = score_against_services("Launch HN: we built a voice AI receptionist", "Sign up free")
        self.assertLessEqual(int(vendor["fit_score"]), 40)

    def test_remoteok_and_wwr_fixtures_store_without_network(self) -> None:
        temp = tempfile.TemporaryDirectory()
        db = Path(temp.name) / "free.sqlite3"
        initialize_database(db)

        def remote_transport(url: str, timeout: int):
            return 200, [
                {"legal": "ignore"},
                {
                    "id": "99",
                    "position": "Need a developer to fix missed calls",
                    "description": "Hiring contractor, budget $2000",
                    "company": "Clinic",
                    "url": "https://remoteok.com/remote-jobs/99",
                    "date": "2026-12-20T00:00:00+00:00",
                },
            ]

        remote = fetch_remoteok(db, transport=remote_transport)
        self.assertEqual(remote["stored"], 1)

        rss = """<?xml version="1.0"?><rss><channel>
        <item><title>Looking for freelancer to fix site is down</title>
        <link>https://weworkremotely.com/jobs/1</link><guid>wwr-1</guid>
        <description>Need someone to fix WordPress</description></item>
        </channel></rss>"""
        wwr = fetch_wwr(db, transport=lambda url, timeout: (200, rss))
        self.assertEqual(wwr["stored"], 1)
        temp.cleanup()

    def test_demand_ranking_prefers_fresh_budget_buyer(self) -> None:
        ranked = rank_demand(
            [
                {
                    "title": "Looking for voice ai receptionist, budget $2000",
                    "body": "missed calls",
                    "intent_label": "buyer",
                    "published_at": "2026-12-25T00:00:00+00:00",
                },
                {
                    "title": "Show HN: we built a chatbot",
                    "body": "sign up",
                    "intent_label": "vendor",
                    "published_at": "2026-01-01T00:00:00+00:00",
                },
            ]
        )
        self.assertGreater(ranked[0]["demand_score"], ranked[1]["demand_score"])

    def test_site_audit_fixture_lists_missing_items(self) -> None:
        html = "<html><head><title>Clinic</title></head><body><h1>Hello</h1></body></html>"
        result = audit_website(
            "https://clinic.example/",
            fetch=lambda url: html,
            dns_lookup=lambda name: [],
        )
        self.assertLess(int(result["score"]), 100)
        self.assertTrue(any("viewport" in item.lower() or "form" in item.lower() for item in result["missing"]))

    def test_templates_and_manual_channels(self) -> None:
        body = render_template("fullstack_rescue", "pain", {"first_name": "Maya", "company": "Clinic", "missing": "Site is down.", "service": "rescue"})
        self.assertIn("Maya", body)
        notes = linkedin_note({"first_name": "Maya", "company": "Clinic", "service": "Voice AI"})
        self.assertIn("Maya", notes["connection_note"])
        self.assertIn("Clinic", call_script({"first_name": "Maya", "company": "Clinic", "missing": "no booking widget"}))

    def test_service_profile_seeds(self) -> None:
        temp = tempfile.TemporaryDirectory()
        db = Path(temp.name) / "svc.sqlite3"
        initialize_database(db)
        profiles = ensure_service_profile(db)
        self.assertGreaterEqual(len(profiles), 6)
        temp.cleanup()


if __name__ == "__main__":
    unittest.main()
