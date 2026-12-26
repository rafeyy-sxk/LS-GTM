from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Union

from lsgtm.migrations import POSTGRES_SCHEMA, SQLITE_SCHEMA, migrate_postgres_schema, migrate_sqlite_schema

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "lsgtm.sqlite3"
SCHEMA = SQLITE_SCHEMA
DatabaseTarget = Union[str, Path]
SCHEMA_ADVISORY_LOCK_ID = 87231400
_INIT_GUARD = threading.Lock()
_INITIALIZED_TARGETS: set[str] = set()


class DatabaseError(RuntimeError):
    pass


class _PostgresRow(Mapping[str, object]):
    def __init__(self, names: tuple[str, ...], values: tuple[object, ...]):
        self._names = names
        self._values = values
        self._lookup = dict(zip(names, values))

    def __getitem__(self, key: str | int) -> object:
        if isinstance(key, int):
            return self._values[key]
        return self._lookup[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._names)

    def __len__(self) -> int:
        return len(self._names)


class _PostgresCursor:
    def __init__(self, cursor: Any, connection: Any, is_insert: bool):
        self._cursor = cursor
        self._connection = connection
        self._is_insert = is_insert
        description = cursor.description or ()
        self._names = tuple(column.name for column in description)

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    @property
    def lastrowid(self) -> int | None:
        if not self._is_insert:
            return None
        try:
            row = self._connection.execute("SELECT LASTVAL()").fetchone()
        except Exception as error:
            raise DatabaseError("Could not read the inserted PostgreSQL row ID.") from error
        return int(row[0]) if row else None

    def _row(self, values: tuple[object, ...] | None) -> _PostgresRow | None:
        if values is None:
            return None
        return _PostgresRow(self._names, values)

    def fetchone(self) -> _PostgresRow | None:
        return self._row(self._cursor.fetchone())

    def fetchall(self) -> list[_PostgresRow]:
        return [self._row(row) for row in self._cursor.fetchall()]

    def __iter__(self) -> Iterator[_PostgresRow]:
        for row in self._cursor:
            yield self._row(row)


class _PostgresConnection:
    def __init__(self, connection: Any, driver_error: type[BaseException]):
        self._connection = connection
        self._driver_error = driver_error

    def execute(self, query: str, parameters: object = ()) -> _PostgresCursor:
        converted = re.sub(r"\?", "%s", query)
        try:
            cursor = self._connection.execute(converted, parameters)
        except self._driver_error as error:
            raise DatabaseError("PostgreSQL operation failed.") from error
        return _PostgresCursor(
            cursor,
            self._connection,
            converted.lstrip().upper().startswith("INSERT"),
        )

    def commit(self) -> None:
        try:
            self._connection.commit()
        except self._driver_error as error:
            raise DatabaseError("PostgreSQL transaction could not be committed.") from error

    def rollback(self) -> None:
        try:
            self._connection.rollback()
        except self._driver_error as error:
            raise DatabaseError("PostgreSQL transaction could not be rolled back.") from error

    def close(self) -> None:
        self._connection.close()


def resolve_database_target(value: str | Path | None = None) -> DatabaseTarget:
    if value is not None:
        target = value
    elif os.environ.get("DATABASE_URL"):
        target = os.environ["DATABASE_URL"]
    else:
        target = os.environ.get("LSGTM_DB_PATH", str(DEFAULT_DB_PATH))

    if isinstance(target, str) and target.startswith("postgres://"):
        target = "postgresql://" + target[len("postgres://") :]
    if isinstance(target, str) and target.startswith("postgresql+psycopg://"):
        target = "postgresql://" + target[len("postgresql+psycopg://") :]
    if isinstance(target, str) and target.startswith("postgresql://"):
        return _normalize_postgres_url(target)
    return Path(target).expanduser() if not _is_postgres(target) else str(target)


def _normalize_postgres_url(url: str) -> str:
    if "sslmode=" in url:
        return url
    local = "localhost" in url or "127.0.0.1" in url
    return url + ("&" if "?" in url else "?") + ("sslmode=disable" if local else "sslmode=require")


def _is_postgres(target: DatabaseTarget) -> bool:
    return isinstance(target, str) and target.startswith("postgresql://")


def connect(db_target: DatabaseTarget) -> Any:
    if _is_postgres(db_target):
        try:
            import psycopg
        except ImportError as error:
            raise DatabaseError(
                "PostgreSQL DATABASE_URL requires installing the 'postgres' extra."
            ) from error
        try:
            # Transaction-mode poolers such as Supabase/pgbouncer cannot use prepared statements.
            connection = psycopg.connect(str(db_target), prepare_threshold=None)
        except psycopg.Error as error:
            raise DatabaseError("Could not connect to the configured PostgreSQL database.") from error
        return _PostgresConnection(connection, psycopg.Error)

    path = Path(db_target).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def database(db_target: DatabaseTarget) -> Iterator[Any]:
    connection = connect(db_target)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _target_key(db_target: DatabaseTarget) -> str:
    if _is_postgres(db_target):
        return str(db_target)
    return str(Path(db_target).expanduser().resolve())


def _error_chain(error: BaseException) -> Iterator[BaseException]:
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        yield current
        seen.add(id(current))
        current = current.__cause__ or current.__context__


def is_deadlock_error(error: BaseException) -> bool:
    for item in _error_chain(error):
        sqlstate = getattr(item, "sqlstate", None) or getattr(item, "pgcode", None)
        if sqlstate == "40P01":
            return True
        text = str(item).lower()
        if "40p01" in text or "deadlock detected" in text:
            return True
    return False


def retry_on_deadlock(operation: Callable[[], Any], *, attempts: int = 5) -> Any:
    last_error: BaseException | None = None
    for attempt in range(attempts):
        try:
            return operation()
        except Exception as error:
            last_error = error
            if not is_deadlock_error(error) or attempt == attempts - 1:
                raise
            time.sleep(0.05 * (attempt + 1))
    if last_error is not None:
        raise last_error
    return None


def lock_schema(connection: Any, db_target: DatabaseTarget) -> None:
    if _is_postgres(db_target):
        # Transaction-scoped so this works with Supabase/pgbouncer transaction pooling.
        connection.execute("SELECT pg_advisory_xact_lock(?)", (SCHEMA_ADVISORY_LOCK_ID,))


def _apply_schema(db_target: DatabaseTarget) -> None:
    postgres = _is_postgres(db_target)
    with database(db_target) as connection:
        lock_schema(connection, db_target)
        if not postgres:
            connection.execute("BEGIN")
        schema = POSTGRES_SCHEMA if postgres else SCHEMA
        for statement in schema.split(";"):
            if statement.strip():
                connection.execute(statement)
        if not postgres:
            migrate_sqlite_schema(connection)
        else:
            migrate_postgres_schema(connection)


def initialize_database(db_target: DatabaseTarget) -> None:
    key = _target_key(db_target)
    if key in _INITIALIZED_TARGETS:
        return
    with _INIT_GUARD:
        if key in _INITIALIZED_TARGETS:
            return
        retry_on_deadlock(lambda: _apply_schema(db_target))
        _INITIALIZED_TARGETS.add(key)
