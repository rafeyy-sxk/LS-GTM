import os
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from lsgtm.db import (
    _apply_schema,
    database,
    initialize_database,
    is_deadlock_error,
    resolve_database_target,
    retry_on_deadlock,
)


class DatabaseTests(unittest.TestCase):
    def test_schema_initialization_should_roll_back_on_sql_error(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            db_path = Path(temporary_directory) / "crm.sqlite3"

            with (
                patch("lsgtm.db.SCHEMA", "CREATE TABLE partial_table (id INTEGER); INVALID SQL;"),
                self.assertRaises(sqlite3.OperationalError),
            ):
                initialize_database(db_path)

            with database(db_path) as connection:
                tables = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()

            self.assertEqual(tables, [])

    def test_schema_adds_nullable_owners_and_ai_usage_tables(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            db_path = Path(temporary_directory) / "crm.sqlite3"
            initialize_database(db_path)

            with database(db_path) as connection:
                company_columns = {
                    row["name"]: row for row in connection.execute(
                        "PRAGMA table_info(companies)"
                    ).fetchall()
                }
                tables = {
                    row["name"] for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    ).fetchall()
                }

            self.assertIn("owner_id", company_columns)
            self.assertEqual(company_columns["owner_id"]["notnull"], 0)
            self.assertIn("ai_provider_attempts", tables)
            self.assertIn("ai_daily_spend", tables)

    def test_database_url_takes_precedence_over_sqlite_fallback(self):
        with patch.dict(
            "os.environ",
            {
                "DATABASE_URL": "postgresql://user:pass@localhost/db",
                "LSGTM_DB_PATH": "/tmp/fallback.sqlite3",
            },
            clear=True,
        ):
            target = resolve_database_target()

        self.assertEqual(target, "postgresql://user:pass@localhost/db?sslmode=disable")

    def test_deadlock_retry_succeeds_after_40p01(self):
        calls = {"count": 0}

        class Deadlock(Exception):
            sqlstate = "40P01"

        def flaky() -> str:
            calls["count"] += 1
            if calls["count"] < 3:
                raise Deadlock("deadlock detected")
            return "ok"

        self.assertEqual(retry_on_deadlock(flaky), "ok")
        self.assertEqual(calls["count"], 3)
        self.assertTrue(is_deadlock_error(Deadlock("deadlock detected")))

    def test_concurrent_initialize_database(self):
        url = os.environ.get("LSGTM_SMOKE_DATABASE_URL", "").strip()
        temp: tempfile.TemporaryDirectory[str] | None = None
        if url:
            target: object = url
        else:
            temp = tempfile.TemporaryDirectory()
            target = Path(temp.name) / "init.sqlite3"

        errors: list[BaseException] = []

        def worker() -> None:
            try:
                initialize_database(target)  # type: ignore[arg-type]
            except BaseException as error:
                errors.append(error)

        try:
            threads = [threading.Thread(target=worker) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(errors, [])
            with database(target) as connection:  # type: ignore[arg-type]
                row = connection.execute("SELECT COUNT(*) FROM companies").fetchone()
            self.assertIsNotNone(row)
        finally:
            if temp is not None:
                temp.cleanup()

    def test_concurrent_schema_apply_is_safe(self):
        url = os.environ.get("LSGTM_SMOKE_DATABASE_URL", "").strip()
        if not url:
            self.skipTest("Postgres URL is required for concurrent schema apply")
        errors: list[BaseException] = []

        def worker() -> None:
            try:
                _apply_schema(url)
            except BaseException as error:
                errors.append(error)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])

    def test_local_database_path_is_used_when_database_url_is_not_set(self):
        with patch.dict(
            "os.environ", {"LSGTM_DB_PATH": "/tmp/lsgtm-test.sqlite3"}, clear=True
        ):
            target = resolve_database_target()

        self.assertEqual(target, Path("/tmp/lsgtm-test.sqlite3"))


if __name__ == "__main__":
    unittest.main()
