from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import GhbbError, get_db_path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def connect_db(path: Path | None = None, *, create: bool = True) -> sqlite3.Connection:
    db_path = path or get_db_path()
    if not create and not db_path.exists():
        raise GhbbError(f"No ghbb database found at {db_path}. Run: ghbb import [BACKUP_ROOT]")
    if create:
        db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA temp_store = MEMORY")
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS __ghbb_fts_check USING fts5(x)")
        conn.execute("DROP TABLE IF EXISTS __ghbb_fts_check")
    except sqlite3.OperationalError as exc:
        raise GhbbError("This Python SQLite build does not support FTS5, which ghbb requires.") from exc

    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    except sqlite3.OperationalError as exc:
        raise GhbbError(f"Failed to initialize database schema: {exc}") from exc


def open_existing_db(path: Path | None = None) -> sqlite3.Connection:
    conn = connect_db(path, create=False)
    ensure_schema(conn)
    return conn


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def require_imported_db(conn: sqlite3.Connection) -> None:
    if not table_exists(conn, "import_runs"):
        raise GhbbError("Database is missing ghbb tables. Run: ghbb import [BACKUP_ROOT]")
    row = conn.execute("SELECT 1 FROM import_runs WHERE status = 'ok' LIMIT 1").fetchone()
    if row is None:
        raise GhbbError("Database exists but contains no imported backup. Run: ghbb import [BACKUP_ROOT]")


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def rows_to_dicts(rows: list[sqlite3.Row] | sqlite3.Cursor) -> list[dict[str, Any]]:
    return [row_to_dict(row) or {} for row in rows]
