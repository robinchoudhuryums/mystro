"""SQLite index: connection handling and numbered SQL migrations."""

from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

_MIGRATION_NAME = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str


class MigrationError(RuntimeError):
    pass


# How long a connection waits for another to finish writing. The app's requests, its job
# worker and a separate `masterbench watch` all open the same file; the longest thing any of
# them holds the lock for is filling a new index from a large library.
BUSY_TIMEOUT_S = 30.0


def connect(path: Path | str) -> sqlite3.Connection:
    """Open the index DB. Transactions are managed explicitly (autocommit mode)."""
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=BUSY_TIMEOUT_S)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if path != ":memory:":
        _use_wal(conn)
    return conn


def _use_wal(conn: sqlite3.Connection) -> None:
    """Put the file in write-ahead mode, which it then keeps.

    The switch needs the file to itself for a moment, and SQLite does not wait for that:
    while another connection is opening or closing the same file it answers "database is
    locked" at once, whatever the timeout. So the waiting is done here.
    """
    deadline = time.monotonic() + BUSY_TIMEOUT_S
    while True:
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            return
        except sqlite3.OperationalError as exc:
            busy = exc.sqlite_errorcode & 0xFF == sqlite3.SQLITE_BUSY
            if not busy or time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


def load_migrations() -> list[Migration]:
    migrations = []
    for entry in resources.files("masterbench.migrations").iterdir():
        if not entry.name.endswith(".sql"):
            continue
        match = _MIGRATION_NAME.match(entry.name)
        if match is None:
            raise MigrationError(f"bad migration file name: {entry.name}")
        migrations.append(
            Migration(int(match.group(1)), entry.name, entry.read_text(encoding="utf-8"))
        )
    migrations.sort(key=lambda m: m.version)
    versions = [m.version for m in migrations]
    if versions != list(range(1, len(versions) + 1)):
        raise MigrationError(f"migration versions must be contiguous from 001, got {versions}")
    return migrations


def applied_versions(conn: sqlite3.Connection) -> list[int]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version INTEGER PRIMARY KEY,"
        " name TEXT NOT NULL,"
        " applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')))"
    )
    return [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY 1")]


def statements(sql: str) -> list[str]:
    """The statements of a script, one at a time, so they can run inside one transaction.

    SQLite itself says where a statement ends, so a semicolon inside a string, a comment or
    a trigger's body does not split one.
    """
    *pieces, last = sql.split(";")
    found, pending = [], ""
    for piece in pieces:
        pending += piece + ";"
        if sqlite3.complete_statement(pending):
            found.append(pending.strip())
            pending = ""
    # What follows the last semicolon is blank or a comment; anything else fails when run.
    rest = (pending + last).strip()
    return [*found, rest] if rest else found


def migrate(conn: sqlite3.Connection) -> list[Migration]:
    """Apply pending migrations in order, each in its own transaction. Returns those applied.

    Two connections may open a new index at the same moment. Each migration takes the write
    lock first and looks again at what has been applied, so the second one finds the work
    done instead of repeating it and failing on a table that already exists.
    """
    migrations = load_migrations()
    done = applied_versions(conn)
    known = {m.version for m in migrations}
    unknown = [v for v in done if v not in known]
    if unknown:
        raise MigrationError(f"database has migrations this code doesn't know: {unknown}")

    applied = []
    for migration in migrations:
        if migration.version in done:
            continue
        try:
            conn.execute("BEGIN IMMEDIATE")
            if migration.version in applied_versions(conn):
                conn.execute("ROLLBACK")
                continue
            for statement in statements(migration.sql):
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations (version, name) VALUES (?, ?)",
                (migration.version, migration.name),
            )
            conn.execute("COMMIT")
        except sqlite3.Error as exc:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise MigrationError(f"{migration.name} failed: {exc}") from exc
        applied.append(migration)
    return applied
