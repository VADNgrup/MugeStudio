from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.config import BE_ROOT, settings

SCHEMA_PATH = BE_ROOT / "schema.sql"


def get_connection(
    db_path: Path | str | None = None,
    *,
    enable_wal: bool = True,
) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys and safe concurrency settings."""
    target = str(db_path if db_path is not None else settings.db_path)
    if target != ":memory:":
        Path(target).parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(target, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    if enable_wal and target != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


@contextmanager
def immediate_transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a write transaction with BEGIN IMMEDIATE to avoid lock-upgrade deadlocks."""
    conn.execute("BEGIN IMMEDIATE;")
    try:
        yield conn
        conn.execute("COMMIT;")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise


def apply_schema(conn: sqlite3.Connection, schema_path: Path | None = None) -> None:
    """Apply schema.sql statements to an open SQLite connection."""
    sql_path = schema_path or SCHEMA_PATH
    sql = sql_path.read_text(encoding="utf-8")
    conn.executescript(sql)
    # executescript resets connection pragmas if needed; enforce foreign_keys explicitly.
    conn.execute("PRAGMA foreign_keys = ON;")
    migrate_schema(conn)


def _column_names(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def migrate_schema(conn: sqlite3.Connection) -> None:
    """Apply idempotent in-place migrations for databases created by older schema versions."""
    tables = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    if "ai_services" in tables and "api_key" not in _column_names(conn, "ai_services"):
        # API keys moved from BE/.env (secret_ref) into the local DB file.
        conn.execute("ALTER TABLE ai_services ADD COLUMN api_key TEXT")


def allocate_next_generation_version(conn: sqlite3.Connection, project_id: str) -> int:
    """Allocate the next version_no for a project (call inside immediate_transaction)."""
    row = conn.execute(
        "SELECT COALESCE(MAX(version_no), 0) + 1 AS next_version "
        "FROM generations WHERE project_id = ?",
        (project_id,),
    ).fetchone()
    return int(row["next_version"])
