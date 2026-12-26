from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from lsgtm.communities import ensure_communities, run_adapter, run_communities
from lsgtm.db import initialize_database
from lsgtm.fetch_budget import FetchBudget
from lsgtm.niches import ensure_niche_catalog, rank_niches
from lsgtm.service_profile import ensure_service_profile


class CommunityFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "comm.sqlite3"
        initialize_database(self.db)
        ensure_service_profile(self.db)
        ensure_communities(self.db)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_catalog_has_at_least_25_niches(self) -> None:
        self.assertGreaterEqual(len(ensure_niche_catalog(self.db)), 25)

    def test_discourse_and_github_fixtures(self) -> None:
        pages = {
            "https://community.n8n.io/latest.json": json.dumps(
                {"topic_list": {"topics": [{"id": 7, "title": "n8n webhook keeps failing", "slug": "webhook", "excerpt": "Our Twilio webhook keeps failing", "created_at": "2026-12-20"}]}}
            ),
            "https://api.github.com/search/issues?q=twilio+latency+is%3Aissue&per_page=10": json.dumps(
                {"items": [{"id": 3, "title": "Voice latency spike", "body": "Twilio calls are timing out", "html_url": "https://github.com/acme/voice/issues/3", "created_at": "2026-12-21", "repository_url": "https://api.github.com/repos/acme/voice"}]}
            ),
        }

        def fetch(url: str, timeout: int) -> tuple[int, str]:
            return 200, pages.get(url, "{}")

        budget = FetchBudget(self.db, limit=6, fetch=fetch)
        discourse = run_adapter(self.db, {"adapter": "discourse", "url": "https://community.n8n.io", "keywords": ["failing"], "community_id": "discourse-n8n"}, budget)
        github = run_adapter(self.db, {"adapter": "github", "url": "https://api.github.com/search/issues", "keywords": ["twilio latency"], "community_id": "github-issues"}, budget)
        self.assertEqual(discourse[0]["role_title"], "n8n webhook keeps failing")
        self.assertTrue(github[0]["source_url"].startswith("https://github.com/"))

    def test_community_run_records_health(self) -> None:
        def fetch(url: str, timeout: int) -> tuple[int, str]:
            if url.endswith("/latest.json"):
                return 200, json.dumps({"topic_list": {"topics": [{"id": 1, "title": "Need help with voice AI latency", "slug": "voice", "excerpt": "looking for someone who knows Twilio", "created_at": "2026-12-22"}]}})
            return 200, "{}"

        result = run_communities(self.db, fetch=fetch, limit=1)
        self.assertEqual(result["sources"][0]["status"], "ok")
        ranked = rank_niches(self.db)
        self.assertTrue(ranked)


if __name__ == "__main__":
    unittest.main()
