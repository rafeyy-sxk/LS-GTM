from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lsgtm.auth import encode_hs256
from lsgtm.db import database, initialize_database
from lsgtm.hunt import ensure_hunt_tables, hunt_status, run_hunt_until_done, start_hunt, step_hunt
from lsgtm.web import create_dashboard_server


class HuntTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "hunt.sqlite3"
        initialize_database(self.db)
        os.environ["LSGTM_HUNT_LIVE"] = "0"

    def tearDown(self) -> None:
        self.temp.cleanup()
        os.environ.pop("LSGTM_HUNT_LIVE", None)

    def test_chunked_fixture_hunt_qualifies_leads(self) -> None:
        start_hunt(self.db, {"live": False, "work_modes": ["remote", "hybrid", "onsite", "unknown"]})
        status = hunt_status(self.db)
        self.assertEqual(status["run"]["status"], "running")
        finished = run_hunt_until_done(self.db, live=False)
        self.assertEqual(finished["run"]["status"], "complete")
        self.assertGreaterEqual(len(finished["qualified"]), 1)

    def test_step_requires_a_started_hunt(self) -> None:
        with self.assertRaises(ValueError):
            step_hunt(self.db, live=False)

    def test_fixture_hunt_works_with_ai_unset(self) -> None:
        for key in ("OLLAMA_MODEL", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
            os.environ.pop(key, None)
        finished = run_hunt_until_done(self.db, live=False)
        self.assertEqual(finished["run"]["status"], "complete")
        self.assertGreaterEqual(len(finished["qualified"]), 1)


class HuntTableConcurrencyTests(unittest.TestCase):
    def test_concurrent_ensure_hunt_tables(self) -> None:
        url = os.environ.get("LSGTM_SMOKE_DATABASE_URL", "").strip()
        temp: tempfile.TemporaryDirectory[str] | None = None
        if url:
            target: object = url
            initialize_database(url)
            with database(url) as connection:
                connection.execute("DROP TABLE IF EXISTS hunt_steps")
                connection.execute("DROP TABLE IF EXISTS hunt_runs")
                connection.execute("DROP TABLE IF EXISTS hunt_settings")
        else:
            temp = tempfile.TemporaryDirectory()
            target = Path(temp.name) / "hunt-tables.sqlite3"
            initialize_database(target)  # type: ignore[arg-type]

        errors: list[BaseException] = []

        def worker() -> None:
            try:
                ensure_hunt_tables(target)  # type: ignore[arg-type]
            except BaseException as error:
                errors.append(error)

        try:
            threads = [threading.Thread(target=worker) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(errors, [])
            status = hunt_status(target)  # type: ignore[arg-type]
            self.assertIn("settings", status)
        finally:
            if temp is not None:
                temp.cleanup()


class HostedHuntAuthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "hosted.sqlite3"
        initialize_database(self.db)
        os.environ["LSGTM_HUNT_LIVE"] = "0"
        os.environ["LSGTM_HOSTED"] = "1"
        os.environ["AUTH_PROVIDER"] = "supabase"
        os.environ["SUPABASE_JWT_SECRET"] = "test-secret-for-hunt"
        self.server = create_dashboard_server(self.db, "127.0.0.1", 0)
        self.server.hosted = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()
        for key in ("LSGTM_HUNT_LIVE", "LSGTM_HOSTED", "AUTH_PROVIDER", "SUPABASE_JWT_SECRET"):
            os.environ.pop(key, None)

    def _token(self) -> str:
        return encode_hs256(
            {"sub": "owner-1", "aud": "authenticated", "exp": int(time.time()) + 600},
            "test-secret-for-hunt",
        )

    def test_hunt_requires_owner_jwt(self) -> None:
        request = Request(f"{self.origin}/api/hunt", headers={"Host": f"127.0.0.1:{self.server.server_port}"})
        with self.assertRaises(HTTPError) as raised:
            urlopen(request, timeout=8)
        self.assertEqual(raised.exception.code, 401)
        token = self._token()
        authed = Request(
            f"{self.origin}/api/hunt",
            headers={"Host": f"127.0.0.1:{self.server.server_port}", "Authorization": f"Bearer {token}"},
        )
        with urlopen(authed, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
        self.assertIn("settings", payload)
        start = Request(
            f"{self.origin}/api/hunt/start",
            data=json.dumps({"live": False}).encode("utf-8"),
            headers={
                "Host": f"127.0.0.1:{self.server.server_port}",
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Origin": self.origin,
            },
            method="POST",
        )
        with urlopen(start, timeout=8) as response:
            started = json.loads(response.read().decode("utf-8"))
        self.assertEqual(started["run"]["status"], "running")
