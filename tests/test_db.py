from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import pytest

from masterbench import db

EXPECTED_TABLES = {
    "analyses",
    "band_deltas",
    "blind_tests",
    "flags",
    "notes",
    "reference_tracks",
    "runs",
    "schema_migrations",
    "sessions",
    "vocal_reports",
    "tracks",
}


def tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {row["name"] for row in rows}


def test_migrations_are_contiguous_from_one() -> None:
    migrations = db.load_migrations()
    assert [m.version for m in migrations] == list(range(1, len(migrations) + 1))
    assert migrations[0].name == "001_init.sql"


def test_migrate_creates_schema_and_is_idempotent(tmp_path: Path) -> None:
    conn = db.connect(tmp_path / "nested" / "index.db")
    assert [m.version for m in db.migrate(conn)] == [m.version for m in db.load_migrations()]
    assert tables(conn) == EXPECTED_TABLES
    assert db.migrate(conn) == []
    assert db.applied_versions(conn) == [m.version for m in db.load_migrations()]


def test_foreign_keys_cascade() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn)
    conn.execute("INSERT INTO tracks (slug, title, genre) VALUES ('song', 'Song', 'hip-hop')")
    conn.execute(
        "INSERT INTO runs (id, track_id, kind, settings_json, path, created_at)"
        " VALUES ('20260101-abc', 1, 'master', '{}', '/x', '2026-01-01T00:00:00Z')"
    )
    conn.execute(
        "INSERT INTO analyses (run_id, role, lufs_i) VALUES ('20260101-abc', 'master', -14)"
    )
    conn.execute(
        "INSERT INTO band_deltas (analysis_id, band, delta_db, vs)"
        " VALUES (1, 'sub', -2.0, 'reference')"
    )
    conn.execute("DELETE FROM tracks WHERE slug = 'song'")
    for table in ("runs", "analyses", "band_deltas"):
        assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_constraints_reject_bad_rows() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn)
    conn.execute("INSERT INTO tracks (slug, title) VALUES ('song', 'Song')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO runs (id, track_id, kind, settings_json, path, created_at)"
            " VALUES ('r', 1, 'remix', '{}', '/x', '2026-01-01T00:00:00Z')"
        )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO analyses (role) VALUES ('mix')")


def test_failed_migration_rolls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    good = db.load_migrations()
    broken = db.Migration(len(good) + 1, "999_broken.sql", "CREATE TABLE half (id INTEGER); NOPE;")
    monkeypatch.setattr(db, "load_migrations", lambda: [*good, broken])
    conn = db.connect(":memory:")
    with pytest.raises(db.MigrationError, match="999_broken.sql"):
        db.migrate(conn)
    assert "half" not in tables(conn)
    assert db.applied_versions(conn) == [m.version for m in good]


def test_a_migration_is_split_where_sqlite_says_a_statement_ends() -> None:
    script = (
        "-- a note; with a semicolon\nCREATE TABLE a (x TEXT DEFAULT ';');\nCREATE TABLE b (y);\n"
    )
    assert db.statements(script) == [
        "-- a note; with a semicolon\nCREATE TABLE a (x TEXT DEFAULT ';');",
        "CREATE TABLE b (y);",
    ]
    assert db.statements("CREATE TABLE a (x); NOPE") == ["CREATE TABLE a (x);", "NOPE"]
    assert [len(db.statements(m.sql)) for m in db.load_migrations()] == [
        m.sql.count(";") for m in db.load_migrations()
    ], "no migration has a semicolon inside a statement, so the counts agree"


def open_together(path: Path, count: int) -> tuple[list[BaseException], list[int]]:
    """Open and migrate one database from several threads at the same moment."""
    start, errors, applied = threading.Barrier(count), [], []

    def open_it() -> None:
        try:
            start.wait()
            conn = db.connect(path)
            applied.append(len(db.migrate(conn)))
            conn.close()
        except BaseException as exc:
            errors.append(exc)

    workers = [threading.Thread(target=open_it) for _ in range(count)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    return errors, applied


def test_connections_opening_a_new_database_together_do_not_collide(tmp_path: Path) -> None:
    errors, applied = open_together(tmp_path / "index.db", 6)
    assert errors == []
    assert sum(applied) == len(db.load_migrations()), "each migration was applied once"
    conn = db.connect(tmp_path / "index.db")
    assert tables(conn) == EXPECTED_TABLES


def test_opening_waits_for_a_connection_that_is_opening_or_closing(tmp_path: Path) -> None:
    """The switch to write-ahead mode is refused at once while another connection opens or
    closes the file. It happened about once in forty tries here, and on the macOS runner."""
    for attempt in range(60):
        errors, _ = open_together(tmp_path / f"{attempt}.db", 12)
        assert errors == [], f"round {attempt}"


def test_a_lock_that_is_not_let_go_still_ends_the_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    holder = sqlite3.connect(tmp_path / "index.db", isolation_level=None)
    holder.execute("PRAGMA locking_mode = EXCLUSIVE")
    holder.execute("BEGIN EXCLUSIVE")
    monkeypatch.setattr(db, "BUSY_TIMEOUT_S", 0.2)
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        db.connect(tmp_path / "index.db")


def test_database_newer_than_code_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = db.connect(":memory:")
    db.migrate(conn)
    conn.execute("INSERT INTO schema_migrations (version, name) VALUES (99, '099_future.sql')")
    with pytest.raises(db.MigrationError, match="doesn't know"):
        db.migrate(conn)
