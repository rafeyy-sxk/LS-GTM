from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen

from lsgtm.db import initialize_database
from lsgtm.signals import (
    add_niche_keyword,
    delete_niche_keyword,
    fetch_hn_algolia_signals,
    list_buying_signals,
    list_niche_keywords,
    record_buying_signal,
    score_buying_signal,
)
from lsgtm.web import create_dashboard_server


class BuyingSignalsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "signals.sqlite3"
        initialize_database(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_niche_keywords_add_list_delete(self) -> None:
        created = add_niche_keyword(self.db_path, "Voice AI", weight=15)
        self.assertEqual(created["keyword"], "voice ai")
        self.assertEqual(len(list_niche_keywords(self.db_path)), 1)
        delete_niche_keyword(self.db_path, int(created["id"]))
        self.assertEqual(list_niche_keywords(self.db_path), [])

    def test_scoring_filters_out_low_intent_and_passes_high_intent(self) -> None:
        weak = score_buying_signal("Check out my blog post", "Just sharing some weekend thoughts.")
        self.assertFalse(weak["audit_passed"])
        self.assertLess(weak["confidence_score"], 75)

        strong = score_buying_signal(
            "Looking for a Voice AI agency — budget $5k/mo",
            "We are funded (Series A) and losing leads from missed calls. Can't find anyone reliable.",
            keywords=["voice ai", "missed calls"],
            source_url="https://news.ycombinator.com/item?id=123",
            contact_email="founder@buyer.example",
            author="founder",
        )
        self.assertTrue(strong["audit_passed"])
        self.assertGreaterEqual(strong["confidence_score"], 75)
        self.assertIn("voice ai", strong["matched_keywords"])
        self.assertIn("missed calls", strong["matched_keywords"])

    def test_hn_algolia_pull_stores_and_scores_signals(self) -> None:
        add_niche_keyword(self.db_path, "voice ai")

        def fake_transport(url: str, timeout: int) -> tuple[int, dict[str, object]]:
            self.assertIn("hn.algolia.com", url)
            return 200, {
                "hits": [
                    {
                        "objectID": "hn-1",
                        "title": "Hiring: Voice AI engineer, $5,000 budget",
                        "story_text": "We are struggling with missed calls and looking for someone ASAP.",
                        "url": "https://news.ycombinator.com/item?id=hn-1",
                        "author": "cto_user",
                    },
                    {
                        "objectID": "hn-2",
                        "title": "Random tech link",
                        "story_text": "Interesting article about compilers.",
                        "url": "https://news.ycombinator.com/item?id=hn-2",
                        "author": "reader",
                    },
                ]
            }

        summary = fetch_hn_algolia_signals(
            self.db_path, "voice ai", limit=10, transport=fake_transport
        )
        self.assertEqual(summary["stored"], 2)
        self.assertEqual(summary["qualified"], 1)

        all_signals = list_buying_signals(self.db_path)
        self.assertEqual(len(all_signals), 2)
        qualified_only = list_buying_signals(self.db_path, qualified_only=True)
        self.assertEqual(len(qualified_only), 1)
        self.assertEqual(qualified_only[0]["external_id"], "hn-1")

    def test_http_endpoints_for_signals_keywords_integrations_and_login(self) -> None:
        record_buying_signal(
            self.db_path,
            source="reddit",
            external_id="r-1",
            title="Need help with CRM automation — $3000 budget",
            body="We are losing leads from manual follow-up. Anyone built this?",
            source_url="https://reddit.com/r/saas/comments/r1",
            contact_email="ops@saas.example",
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
            with urlopen(f"{base}/login") as resp:
                html = resp.read().decode("utf-8")
            self.assertIn("Sign in to your workspace", html)
            self.assertNotIn("rafeyy123dev", html)

            with urlopen(f"{base}/api/integrations") as resp:
                integrations = json.loads(resp.read().decode("utf-8"))
            self.assertEqual([i["id"] for i in integrations], ["upwork", "linkedin", "x"])

            with urlopen(f"{base}/api/signals?qualified_only=true") as resp:
                signals = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(len(signals), 1)

            kw_req = Request(
                f"{base}/api/keywords",
                data=json.dumps({"keyword": "hubspot"}).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urlopen(kw_req) as resp:
                kw = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(kw["keyword"], "hubspot")

            del_req = Request(
                f"{base}/api/keywords/{kw['id']}",
                headers={
                    "Host": f"127.0.0.1:{server.server_port}",
                    "Origin": base,
                    "X-LSGTM-CSRF": server.csrf_token,
                },
                method="DELETE",
            )
            with urlopen(del_req) as resp:
                self.assertTrue(json.loads(resp.read().decode("utf-8"))["deleted"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
