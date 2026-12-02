"""Writes run manifests, analyses and references into the SQLite index, and rebuilds it."""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from masterbench import blind, db, monitoring, projects
from masterbench.analysis.report import AnalysisReport
from masterbench.config import Paths
from masterbench.projects import RunManifest, Track
from masterbench.references import library, suggest

log = logging.getLogger(__name__)
# PRAGMA user_version, once the index has been filled from the files on disk.
FILLED = 1
# What reading a file that is missing, half-synced or damaged raises. Such a file is left
# out and named; it must not cost the rest of the library its place in the index.
UNREADABLE = (OSError, ValueError, KeyError, TypeError)
# A run that could not be read is tried again, but not on every open: when it was last tried.
RETRY_S = 60.0
_tried: dict[Path, float] = {}


@contextmanager
def open_index(paths: Paths) -> Iterator[sqlite3.Connection]:
    """Open the index, creating it if needed, and bring it in line with the files.

    An index that has never been filled is filled from disk, so a deleted database, or a
    synced data root opened on another machine, heals itself. The fill is marked done only
    when it has run to the end, so one that was interrupted is done again. After that each
    open compares the run folders with the runs it knows, which catches a run whose files
    were written but never indexed and one that became readable later.
    """
    conn = db.connect(paths.db)
    try:
        db.migrate(conn)
        if paths.projects.is_dir():
            if not _filled(conn):
                _fill(conn, paths)
            else:
                reconcile(conn, paths)
        yield conn
    finally:
        conn.close()


@contextmanager
def _transaction(conn: sqlite3.Connection, immediate: bool = False) -> Iterator[None]:
    conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def _filled(conn: sqlite3.Connection) -> bool:
    return conn.execute("PRAGMA user_version").fetchone()[0] >= FILLED


def _fill(conn: sqlite3.Connection, paths: Paths) -> None:
    """The first fill. It takes the write lock and looks again, so two connections opening
    a new index together do not both do it."""
    skipped: list[str] = []
    with _transaction(conn, immediate=True):
        if _filled(conn):
            return
        _rebuild(conn, paths, skipped)
        conn.execute(f"PRAGMA user_version = {FILLED}")
    for line in skipped:
        log.warning("left out of the index: %s", line)


def _attempt(
    conn: sqlite3.Connection, what: str, skipped: list[str], work: Callable[[], int]
) -> int:
    """Do one part of a rebuild. If its files cannot be read it is undone and named."""
    conn.execute("SAVEPOINT part")
    try:
        done = work()
    except UNREADABLE as exc:
        conn.execute("ROLLBACK TO part")
        conn.execute("RELEASE part")
        skipped.append(f"{what} ({type(exc).__name__}: {exc})")
        return 0
    conn.execute("RELEASE part")
    return done


def reconcile(conn: sqlite3.Connection, paths: Paths) -> None:
    """Make the runs the index knows the runs that are on disk. Cheap: it lists folders and
    reads only the runs the index is missing."""
    on_disk = {run_dir.name: run_dir for run_dir in projects.iter_run_dirs(paths)}
    known = {row[0] for row in conn.execute("SELECT id FROM runs")}
    now = time.monotonic()
    missing = [
        on_disk[run_id]
        for run_id in sorted(on_disk.keys() - known)
        if now - _tried.get(on_disk[run_id], -RETRY_S) >= RETRY_S
    ]
    gone = sorted(known - on_disk.keys())
    if not missing and not gone:
        return
    skipped: list[str] = []
    with _transaction(conn, immediate=True):
        conn.executemany("DELETE FROM runs WHERE id = ?", [(run_id,) for run_id in gone])
        for run_dir in missing:
            if _attempt(conn, str(run_dir), skipped, lambda d=run_dir: _read_run(conn, d)):
                _tried.pop(run_dir, None)
            elif run_dir in _tried:
                # Already said. It is still tried again, in case it has finished syncing.
                skipped.pop()
                _tried[run_dir] = now
            else:
                _tried[run_dir] = now
    for line in skipped:
        log.warning("left out of the index: %s", line)


def _read_run(conn: sqlite3.Connection, run_dir: Path) -> int:
    manifest, reports = projects.read_run(run_dir)
    _index_run(conn, manifest, run_dir, reports)
    return 1


def _upsert_track(conn: sqlite3.Connection, track: Track) -> int:
    row = conn.execute(
        "INSERT INTO tracks (slug, title, genre, created_at) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (slug) DO UPDATE SET title = excluded.title, genre = excluded.genre"
        " RETURNING id",
        (track.slug, track.title, track.genre, track.created_at),
    ).fetchone()
    return int(row[0])


def _insert_analysis(
    conn: sqlite3.Connection, report: AnalysisReport, run_id: str | None, created_at: str
) -> int:
    loud, info = report.loudness, report.info
    cursor = conn.execute(
        "INSERT INTO analyses (run_id, source_path, role, sha256, sample_rate, channels, bit_depth,"
        " duration_s, lufs_i, lufs_s_max, lufs_m_max, true_peak_dbtp, sample_peak_dbfs, lra, plr,"
        " crest_db, correlation, low_mono_corr, key, key_confidence, tempo_bpm,"
        " hook_contrast_lu, bass_in_tune_share, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            run_id,
            report.source_path,
            report.role,
            report.sha256,
            info.sample_rate,
            info.channels,
            info.bit_depth,
            info.duration_s,
            loud.lufs_i,
            loud.lufs_s_max,
            loud.lufs_m_max,
            loud.true_peak_dbtp,
            loud.sample_peak_dbfs,
            loud.lra,
            loud.plr,
            loud.crest_db,
            report.stereo.correlation if report.stereo else None,
            report.stereo.low_mono_corr if report.stereo else None,
            report.musical.key if report.musical else None,
            report.musical.key_confidence if report.musical else None,
            report.musical.tempo_bpm if report.musical else None,
            report.sections.contrast_lu if report.sections else None,
            report.lowend.in_tune_share if report.lowend else None,
            created_at,
        ),
    )
    analysis_id = cursor.lastrowid
    assert analysis_id is not None
    conn.executemany(
        "INSERT INTO flags (analysis_id, code, severity, message, value, start_s, end_s)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (analysis_id, f.code, f.severity, f.message, f.value, f.start_s, f.end_s)
            for f in report.flags
        ],
    )
    conn.executemany(
        "INSERT INTO band_deltas (analysis_id, band, delta_db, vs) VALUES (?, ?, ?, 'reference')",
        [(analysis_id, band, delta) for band, delta in (report.band_deltas or {}).items()],
    )
    conn.executemany(
        "INSERT INTO band_deltas (analysis_id, band, delta_db, vs)"
        " VALUES (?, ?, ?, 'target_curve')",
        [(analysis_id, band, delta) for band, delta in (report.curve_deltas or {}).items()],
    )
    conn.executemany(
        "INSERT INTO band_deltas (analysis_id, band, delta_db, vs, section)"
        " VALUES (?, ?, ?, 'reference', ?)",
        [
            (analysis_id, band, delta, section.label)
            for section in (report.sections.items if report.sections else [])
            for band, delta in (section.band_deltas or {}).items()
        ],
    )
    return analysis_id


def _index_run(
    conn: sqlite3.Connection,
    manifest: RunManifest,
    run_dir: Path,
    reports: dict[str, AnalysisReport],
) -> None:
    track_id = _upsert_track(conn, manifest.track)
    conn.execute("DELETE FROM runs WHERE id = ?", (manifest.id,))
    conn.execute(
        "INSERT INTO runs (id, track_id, kind, settings_json, path, lib_versions_json, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            manifest.id,
            track_id,
            manifest.kind,
            json.dumps(manifest.settings, sort_keys=True),
            str(run_dir),
            json.dumps(manifest.lib_versions, sort_keys=True),
            manifest.created_at,
        ),
    )
    for name in sorted(reports):
        _insert_analysis(conn, reports[name], manifest.id, manifest.created_at)


def index_run(
    conn: sqlite3.Connection,
    manifest: RunManifest,
    run_dir: Path,
    reports: dict[str, AnalysisReport],
) -> None:
    with _transaction(conn):
        _index_run(conn, manifest, run_dir, reports)


def _sync_references(conn: sqlite3.Connection, paths: Paths) -> int:
    conn.execute(
        "DELETE FROM analyses WHERE run_id IS NULL"
        " AND source_path IN (SELECT path FROM reference_tracks)"
    )
    conn.execute("DELETE FROM reference_tracks")
    references = library.list_references(paths)
    for ref in references:
        conn.execute(
            "INSERT INTO reference_tracks (genre, name, path, is_default, notes, quality_json,"
            " features_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                ref.genre,
                ref.name,
                str(ref.path),
                int(ref.is_default),
                ref.notes,
                json.dumps(asdict(ref.quality), sort_keys=True) if ref.quality else "{}",
                json.dumps(suggest.features(ref.report) or {}, sort_keys=True),
            ),
        )
        _insert_analysis(conn, ref.report, None, ref.added_at or projects.now_iso())
    return len(references)


def sync_references(conn: sqlite3.Connection, paths: Paths) -> int:
    """Make the reference tables mirror the library on disk."""
    with _transaction(conn):
        return _sync_references(conn, paths)


def _sync_blind_tests(conn: sqlite3.Connection, paths: Paths) -> int:
    conn.execute("DELETE FROM blind_tests")
    tests = blind.load_all(paths)
    for test in tests:
        conn.execute(
            "INSERT INTO blind_tests (track_id, candidates_json, ranking_json, revealed_json,"
            " created_at) SELECT id, ?, ?, ?, ? FROM tracks WHERE slug = ?",
            (
                json.dumps(test.candidates),
                json.dumps(test.ranking),
                json.dumps(test.revealed),
                test.created_at,
                test.track_slug,
            ),
        )
    return len(tests)


def sync_blind_tests(conn: sqlite3.Connection, paths: Paths) -> int:
    """Make the blind_tests table mirror the result files on disk."""
    with _transaction(conn):
        return _sync_blind_tests(conn, paths)


def _sync_notes(conn: sqlite3.Connection, paths: Paths) -> int:
    """AI notes live in each run's notes.json; the table mirrors them for spend tracking."""
    conn.execute("DELETE FROM notes")
    files = sorted(paths.projects.glob("*/runs/*/notes.json"))
    for file in files:
        note = json.loads(file.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO notes (run_id, model, cost_usd, payload_hash, body_json, created_at)"
            " SELECT id, ?, ?, ?, ?, ? FROM runs WHERE id = ?",
            (
                note["model"],
                note["cost_usd"],
                note["payload_hash"],
                json.dumps(note["body"], sort_keys=True),
                note["created_at"],
                file.parent.name,
            ),
        )
    return len(files)


def sync_notes(conn: sqlite3.Connection, paths: Paths) -> int:
    with _transaction(conn):
        return _sync_notes(conn, paths)


def _sync_sessions(conn: sqlite3.Connection, paths: Paths) -> int:
    conn.execute("DELETE FROM sessions")
    sessions = monitoring.all_sessions(paths)
    conn.executemany(
        "INSERT INTO sessions (started_at, calibrated, minutes) VALUES (?, ?, ?)",
        [(s.started_at, int(s.calibrated), s.minutes) for s in sessions],
    )
    return len(sessions)


def sync_sessions(conn: sqlite3.Connection, paths: Paths) -> int:
    with _transaction(conn):
        return _sync_sessions(conn, paths)


def _sync_vocal_reports(conn: sqlite3.Connection, paths: Paths) -> int:
    """Pitch reports live beside each vocal; the table mirrors them for the progress view."""
    conn.execute("DELETE FROM vocal_reports")
    count = 0
    for file in sorted(paths.projects.glob("*/vocal/*/pitch.json")):
        manifest = file.with_name("vocal.json")
        if not manifest.is_file():
            continue
        source = json.loads(manifest.read_text(encoding="utf-8"))
        found = json.loads(file.read_text(encoding="utf-8"))
        slug = file.parent.parent.parent.name
        done = conn.execute(
            "INSERT INTO vocal_reports (id, track_id, created_at, source_sha256, kind, key,"
            " notes, in_tune_share, mean_cents, mean_abs_cents)"
            " SELECT ?, id, ?, ?, ?, ?, ?, ?, ?, ? FROM tracks WHERE slug = ?",
            (
                f"{slug}/{file.parent.name}",
                source["created_at"],
                source["sha256"],
                source["kind"],
                found["key"],
                len(found["notes"]),
                found["in_tune_share"],
                found["mean_cents"],
                found["mean_abs_cents"],
                slug,
            ),
        )
        count += done.rowcount
    return count


def sync_vocal_reports(conn: sqlite3.Connection, paths: Paths) -> int:
    with _transaction(conn):
        for track_file in sorted(paths.projects.glob("*/track.json")):
            _upsert_track(conn, Track(**json.loads(track_file.read_text(encoding="utf-8"))))
        return _sync_vocal_reports(conn, paths)


def _rebuild(conn: sqlite3.Connection, paths: Paths, skipped: list[str]) -> dict[str, int]:
    """Every row from the files on disk, inside the caller's transaction. A part that cannot
    be read is left out and described in `skipped`; the rest is still indexed."""
    conn.execute("DELETE FROM runs")
    conn.execute("DELETE FROM analyses")
    on_disk = []
    for track_file in sorted(paths.projects.glob("*/track.json")):
        try:
            track = Track(**json.loads(track_file.read_text(encoding="utf-8")))
        except UNREADABLE as exc:
            skipped.append(f"{track_file} ({type(exc).__name__}: {exc})")
            continue
        on_disk.append(track.slug)
        _upsert_track(conn, track)
    runs, now = 0, time.monotonic()
    _tried.clear()
    for run_dir in projects.iter_run_dirs(paths):
        if _attempt(conn, str(run_dir), skipped, lambda d=run_dir: _read_run(conn, d)):
            runs += 1
        else:
            # Said by the caller. The next opens try it again, without saying it again.
            _tried[run_dir] = now
    # A track whose own file could not be read still has its runs, which name it.
    on_disk += [
        row[0]
        for row in conn.execute("SELECT slug FROM tracks WHERE id IN (SELECT track_id FROM runs)")
    ]
    marks = ", ".join("?" * len(on_disk))
    conn.execute(f"DELETE FROM tracks WHERE slug NOT IN ({marks})", on_disk)
    counts = {
        "tracks": conn.execute("SELECT count(*) FROM tracks").fetchone()[0],
        "runs": runs,
    }
    for name, sync in (
        ("references", _sync_references),
        ("blind tests", _sync_blind_tests),
        ("notes", _sync_notes),
        ("sessions", _sync_sessions),
        ("vocal reports", _sync_vocal_reports),
    ):
        counts[name] = _attempt(conn, f"the {name}", skipped, lambda s=sync: s(conn, paths))
    return counts


def reindex(
    conn: sqlite3.Connection, paths: Paths, skipped: list[str] | None = None
) -> dict[str, int]:
    """Rebuild every row from the files on disk: tracks, runs, analyses, references, tests.

    What could not be read is left out, and described in `skipped` when a list is given.
    """
    left_out: list[str] = [] if skipped is None else skipped
    with _transaction(conn, immediate=True):
        counts = _rebuild(conn, paths, left_out)
        conn.execute(f"PRAGMA user_version = {FILLED}")
    if skipped is None:
        for line in left_out:
            log.warning("left out of the index: %s", line)
    return counts


def input_already_run(conn: sqlite3.Connection, sha256: str, kind: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM analyses a JOIN runs r ON r.id = a.run_id"
        " WHERE a.sha256 = ? AND a.role = 'mix' AND r.kind = ? LIMIT 1",
        (sha256, kind),
    ).fetchone()
    return row is not None


def recent_runs(
    conn: sqlite3.Connection, limit: int = 50, kind: str | None = None, track: str | None = None
) -> list[sqlite3.Row]:
    """The newest runs, optionally of one kind and of one track (by its slug).

    The limit counts what is asked for: the newest runs of a track, however many runs of
    other tracks came after them.
    """
    wanted = {"r.kind = ?": kind, "t.slug = ?": track}
    wanted = {test: value for test, value in wanted.items() if value is not None}
    where = f"WHERE {' AND '.join(wanted)}" if wanted else ""
    return conn.execute(
        "SELECT r.id, r.kind, r.path, r.created_at, t.slug, t.title, t.genre"
        f" FROM runs r JOIN tracks t ON t.id = r.track_id {where}"
        " ORDER BY r.created_at DESC, r.id DESC LIMIT ?",
        [*wanted.values(), limit],
    ).fetchall()
