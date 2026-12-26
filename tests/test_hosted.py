from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lsgtm.auth import encode_hs256, verify_hs256
from lsgtm.db import initialize_database, resolve_database_target
from lsgtm.web import DashboardHandler


class HostedHandler(DashboardHandler):
    def setup(self) -> None:
        super().setup()
        self.server.hosted = True
        self.server.csrf_token = "hosted"


class HostedServer(ThreadingHTTPServer):
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.hosted = True
        self.csrf_token = "hosted"
        initialize_database(db_path)
        super().__init__(("127.0.0.1", 0), HostedHandler)


class HostedAuthTests(unittest.TestCase):
    def test_supabase_hs256_token_maps_subject(self) -> None:
        token = encode_hs256(
            {"sub": "user-123", "aud": "authenticated", "exp": int(time.time()) + 3600},
            "jwt-secret",
        )
        self.assertEqual(verify_hs256(token, "jwt-secret", audience="authenticated"), "user-123")

    def test_pooler_url_gets_sslmode(self) -> None:
        target = resolve_database_target(
            "postgresql://postgres.abc:pw@aws-0-us-east-1.pooler.supabase.com:6543/postgres"
        )
        self.assertIn("sslmode=require", str(target))

    def test_hosted_api_rejects_missing_jwt_and_cron_requires_secret(self) -> None:
        temp = tempfile.TemporaryDirectory()
        server = HostedServer(Path(temp.name) / "hosted.sqlite3")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with patch.dict(
                os.environ,
                {
                    "AUTH_PROVIDER": "supabase",
                    "SUPABASE_JWT_SECRET": "jwt-secret",
                    "CRON_SECRET": "cron-secret",
                    "LSGTM_HOSTED": "1",
                },
            ):
                with self.assertRaises(HTTPError) as denied:
                    urlopen(f"{base}/api/summary")
                self.assertEqual(denied.exception.code, 401)

                token = encode_hs256(
                    {"sub": "owner-a", "aud": "authenticated", "exp": int(time.time()) + 3600},
                    "jwt-secret",
                )
                req = Request(f"{base}/api/summary", headers={"Authorization": f"Bearer {token}"})
                with urlopen(req) as resp:
                    summary = json.loads(resp.read().decode("utf-8"))
                self.assertIn("lead_count", summary)

                with self.assertRaises(HTTPError) as cron_denied:
                    urlopen(f"{base}/api/cron/daily")
                self.assertEqual(cron_denied.exception.code, 401)

                cron_req = Request(
                    f"{base}/api/cron/replies",
                    headers={"Authorization": "Bearer cron-secret"},
                )
                with urlopen(cron_req) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(payload["job"], "replies")
        finally:
            server.shutdown()
            server.server_close()
            temp.cleanup()


if __name__ == "__main__":
    unittest.main()
