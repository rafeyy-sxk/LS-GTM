import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lsgtm.db import database, initialize_database, resolve_database_target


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

    def test_local_database_path_is_used_when_database_url_is_not_set(self):
        with patch.dict(
            "os.environ", {"LSGTM_DB_PATH": "/tmp/lsgtm-test.sqlite3"}, clear=True
        ):
            target = resolve_database_target()

        self.assertEqual(target, Path("/tmp/lsgtm-test.sqlite3"))


if __name__ == "__main__":
    unittest.main()
