from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from lsgtm.db import initialize_database
from lsgtm.fetch_budget import FetchBudget
from lsgtm.intent_discovery import (
    ingest_ashby,
    ingest_lever,
    ingest_remoteok,
    ingest_wwr,
    list_intent_signals,
)
from lsgtm.service_profile import DEFAULT_SERVICES, ensure_service_profile


class SourceFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "src.sqlite3"
        initialize_database(self.db)
        ensure_service_profile(self.db)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_lever_ashby_remoteok_wwr_fixtures(self) -> None:
        pages = {
            "https://api.lever.co/v0/postings/acme?mode=json": json.dumps(
                [
                    {
                        "id": "lv1",
                        "text": "Remote Twilio voice AI engineer",
                        "hostedUrl": "https://jobs.lever.co/acme/lv1",
                        "categories": {"location": "Remote"},
                        "descriptionPlain": "Hiring for missed calls and voice AI. Remote.",
                        "createdAt": 1,
                    }
                ]
            ),
            "https://api.ashbyhq.com/posting-api/job-board/acme": json.dumps(
                {
                    "jobs": [
                        {
                            "id": "as1",
                            "title": "n8n CRM automation contractor",
                            "location": "Remote",
                            "isRemote": True,
                            "jobUrl": "https://jobs.ashbyhq.com/acme/as1",
                            "descriptionPlain": "Looking for HubSpot and n8n help. Remote.",
                            "publishedAt": "2026-12-20",
                        }
                    ]
                }
            ),
            "https://remoteok.com/api": json.dumps(
                [
                    {"legal": "x"},
                    {
                        "id": "99",
                        "position": "Remote LangGraph agent engineer",
                        "company": "Agent Co",
                        "description": "Hiring remote multi-agent LangGraph contractor",
                        "url": "https://remoteok.com/remote-jobs/99",
                        "date": "2026-12-20T00:00:00+00:00",
                    },
                ]
            ),
            "https://weworkremotely.com/remote-jobs.rss": """<?xml version="1.0"?><rss><channel>
            <item><title>Acme: Remote full-stack rescue developer</title>
            <link>https://weworkremotely.com/jobs/1</link><guid>wwr-1</guid>
            <description>Need a developer to rescue a broken app. Remote.</description></item>
            </channel></rss>""",
        }

        def fetch(url: str, timeout: int) -> tuple[int, str]:
            return 200, pages[url]

        budget = FetchBudget(self.db, limit=10, fetch=fetch)
        self.assertEqual(ingest_lever(self.db, "acme", budget, DEFAULT_SERVICES), 1)
        self.assertEqual(ingest_ashby(self.db, "acme", budget, DEFAULT_SERVICES), 1)
        self.assertEqual(ingest_remoteok(self.db, budget, DEFAULT_SERVICES), 1)
        self.assertEqual(ingest_wwr(self.db, budget, DEFAULT_SERVICES), 1)
        kept = list_intent_signals(self.db, kept_only=True)
        self.assertGreaterEqual(len(kept), 3)


if __name__ == "__main__":
    unittest.main()
