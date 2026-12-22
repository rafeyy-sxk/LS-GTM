import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lsgtm.db import database, initialize_database


class DatabaseTests(unittest.TestCase):
    def test_schema_initialization_should_roll_back_on_sql_error(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            db_path = Path(temporary_directory) / "crm.sqlite3"

            with patch("lsgtm.db.SCHEMA", "CREATE TABLE partial_table (id INTEGER); INVALID SQL;"):
                with self.assertRaises(sqlite3.OperationalError):
                    initialize_database(db_path)

            with database(db_path) as connection:
                tables = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()

            self.assertEqual(tables, [])


if __name__ == "__main__":
    unittest.main()
