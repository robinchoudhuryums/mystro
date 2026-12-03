"""The index heals itself: it is a copy of the files, and must never stay behind them."""

from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import threading
from pathlib import Path

import pytest

from masterbench import index, projects
from masterbench.config import Paths, Settings
from masterbench.master import pipeline


def runs_indexed(paths: Paths) -> list[str]:
    with index.open_index(paths) as conn:
        return [row[0] for row in conn.execute("SELECT id FROM runs ORDER BY id")]


def forget(paths: Paths) -> None:
    """Delete the database, as when the index is lost or the data root is on a new machine."""
    for file in paths.db.parent.glob(f"{paths.db.name}*"):
        file.unlink()


@pytest.fixture
def two_runs(paths: Paths, settings: Settings, fx: dict[str, Path]) -> list[str]:
    first = pipeline.analyze(fx["loop"], paths, settings, genre="hip-hop")
    second = pipeline.analyze(fx["clipped"], paths, settings, genre="hip-hop")
    return sorted([first.manifest.id, second.manifest.id])


def test_a_tracks_runs_are_counted_apart_from_every_other_tracks(
    paths: Paths, settings: Settings, fx: dict[str, Path]
) -> None:
    older = pipeline.analyze(fx["loop"], paths, settings, genre="hip-hop")
    for _ in range(3):
        newer = pipeline.analyze(fx["clipped"], paths, settings, genre="hip-hop")
    slug = older.manifest.track.slug
    with index.open_index(paths) as conn:
        # The newest run overall is another track's; the limit must not count it.
        assert [row["id"] for row in index.recent_runs(conn, limit=1)] == [newer.manifest.id]
        mine = index.recent_runs(conn, limit=1, track=slug)
        assert [row["id"] for row in mine] == [older.manifest.id]
        assert index.recent_runs(conn, limit=1, kind="master", track=slug) == []
        both = index.recent_runs(conn, kind="analysis_only", track=newer.manifest.track.slug)
        assert {row["slug"] for row in both} == {newer.manifest.track.slug}
        assert index.recent_runs(conn, track="no-such-track") == []


def test_a_fill_that_does_not_finish_is_done_again(
    paths: Paths, two_runs: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    forget(paths)
    rebuild = index._rebuild

    def interrupted(conn: sqlite3.Connection, where: Paths, skipped: list[str]) -> dict[str, int]:
        rebuild(conn, where, skipped)
        raise KeyboardInterrupt

    monkeypatch.setattr(index, "_rebuild", interrupted)
    with pytest.raises(KeyboardInterrupt), index.open_index(paths):
        pass
    monkeypatch.setattr(index, "_rebuild", rebuild)
    assert runs_indexed(paths) == two_runs, "an index left empty by a failed fill is filled"


def test_an_unreadable_run_is_left_out_named_and_found_later(
    paths: Paths,
    two_runs: list[str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    forget(paths)
    broken = next(paths.projects.glob(f"*/runs/{two_runs[0]}"))
    hidden = broken / "analysis.json.not-yet-synced"
    (broken / "analysis.json").rename(hidden)
    with caplog.at_level(logging.WARNING, logger="masterbench.index"):
        assert runs_indexed(paths) == two_runs[1:], "the readable run is not held back"
        assert runs_indexed(paths) == two_runs[1:]
    said = [record.getMessage() for record in caplog.records]
    assert len(said) == 1 and str(broken) in said[0] and "FileNotFoundError" in said[0]

    hidden.rename(broken / "analysis.json")
    assert runs_indexed(paths) == two_runs[1:], "it is not tried again on every open"
    monkeypatch.setattr(index, "RETRY_S", 0.0)
    assert runs_indexed(paths) == two_runs


def test_a_run_that_was_saved_but_not_indexed_is_caught_up(
    paths: Paths,
    settings: Settings,
    fx: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def locked(*args: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patch, caplog.at_level(logging.WARNING):
        patch.setattr(index, "index_run", locked)
        run = pipeline.analyze(fx["loop"], paths, settings)
    assert (run.run_dir / "run.json").is_file(), "the run is whole on disk"
    assert "saved but not yet indexed: database is locked" in caplog.text
    assert runs_indexed(paths) == [run.manifest.id], "the next open reads it in"

    shutil.rmtree(run.run_dir)
    assert runs_indexed(paths) == [], "a run whose folder is gone is not listed"


def test_reindex_says_what_it_could_not_read(paths: Paths, two_runs: list[str]) -> None:
    track_file = paths.projects / "clipped" / "track.json"
    track_file.write_text("{ not json", encoding="utf-8")
    run_dir = next(paths.projects.glob(f"*/runs/{two_runs[0]}"))
    (run_dir / "notes.json").write_text(json.dumps({"model": "x"}), encoding="utf-8")
    skipped: list[str] = []
    with index.open_index(paths) as conn:
        counts = index.reindex(conn, paths, skipped)
        slugs = [row[0] for row in conn.execute("SELECT slug FROM tracks ORDER BY slug")]
    assert counts["runs"] == 2 and counts["notes"] == 0
    assert slugs == ["clipped", "loop"], "a track is still known from its runs"
    assert len(skipped) == 2
    assert str(track_file) in skipped[0] and "JSONDecodeError" in skipped[0]
    assert skipped[1].startswith("the notes (KeyError")


def test_two_openers_of_a_new_index_fill_it_once(paths: Paths, two_runs: list[str]) -> None:
    forget(paths)
    start, errors = threading.Barrier(6), []

    def open_it() -> None:
        try:
            start.wait()
            with index.open_index(paths) as conn:
                found = [row[0] for row in conn.execute("SELECT id FROM runs ORDER BY id")]
            assert found == two_runs
        except BaseException as exc:
            errors.append(exc)

    workers = [threading.Thread(target=open_it) for _ in range(6)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    assert errors == []
    assert runs_indexed(paths) == two_runs


def test_two_writers_of_one_file_do_not_take_each_others(tmp_path: Path) -> None:
    target = tmp_path / "track.json"
    start, errors = threading.Barrier(8), []

    def write(number: int) -> None:
        try:
            start.wait()
            for _ in range(50):
                projects.write_json(target, {"writer": number, "padding": "x" * 2000})
        except BaseException as exc:
            errors.append(exc)

    workers = [threading.Thread(target=write, args=(n,)) for n in range(8)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    assert errors == []
    assert json.loads(target.read_text())["padding"] == "x" * 2000
    assert [file.name for file in tmp_path.iterdir()] == ["track.json"], "no temp file is left"
