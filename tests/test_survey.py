"""A folder of songs held against the thresholds, with nothing stored (`survey.run`, R7)."""

from __future__ import annotations

import json
import shutil
import statistics
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import Shared
from masterbench import fixtures, summary, survey
from masterbench.cli import app
from masterbench.config import Paths, Settings
from masterbench.master import pipeline
from masterbench.references import library

runner = CliRunner()
# Names no key or word of the file could hold by chance.
SONGS = {"Night Drive v2": "loop", "EP/Rough Mix": "clipped", "EP/Zebra Sketch": "pink_noise"}


def _folder(root: Path, fx: dict[str, Path]) -> Path:
    """Three songs, one of them in a folder of its own, and three things that are not
    songs: a file too short to measure, what macOS leaves on a drive, and a text file."""
    folder = root / "Quartz Sessions"
    for title, source in SONGS.items():
        target = folder / f"{title}.wav"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(fx[source], target)
    fixtures.write_wav(folder / "Yak Snippet.wav", fixtures.pink_noise(duration_s=1.0))
    (folder / "._Night Drive v2.wav").write_bytes(b"\x00\x05\x16\x07 not audio")
    (folder / "notes.txt").write_text("not audio either")
    return folder


def _listing(root: Path) -> list[tuple[str, int]]:
    return sorted((str(p.relative_to(root)), p.stat().st_size) for p in root.rglob("*"))


@dataclass(frozen=True)
class Made:
    found: survey.Survey
    paths: Paths
    before: list[tuple[str, int]]
    after: list[tuple[str, int]]


@pytest.fixture(scope="module")
def made(shared: Shared, fx: dict[str, Path]) -> Made:
    """The folder surveyed once against a hip-hop reference; every test reads the result."""
    paths, settings = shared.paths, Settings()
    library.add(paths, fx["reference"], "hip-hop", settings)
    folder = _folder(shared.work, fx)
    before = _listing(paths.root)
    found = survey.run(folder, paths, settings, "hip-hop")
    after = _listing(paths.root)
    shared.keep()
    return Made(found, paths, before, after)


def test_every_song_is_measured_and_nothing_is_stored(made: Made) -> None:
    found = made.found
    assert [track.title for track in found.tracks] == sorted(SONGS)
    assert all(track.compared for track in found.tracks)
    assert found.folder == "Quartz Sessions" and found.genre == "hip-hop" and not found.curve
    assert made.after == made.before, "a survey leaves the data folder as it found it"
    assert not any("projects/" in name and "run.json" in name for name, _ in made.after)


def test_what_cannot_be_measured_is_listed_and_the_rest_go_on(made: Made) -> None:
    (skip,) = made.found.skipped
    assert skip.title == "Yak Snippet" and skip.kind == "AudioError"
    assert "at least 3 s" in skip.reason
    titles = [track.title for track in made.found.tracks] + [skip.title]
    assert not any("._" in title or "notes" in title for title in titles)
    assert "✖ Yak Snippet was left out" in summary.survey_text(made.found)


def test_a_warning_is_counted_by_the_songs_that_raise_it(made: Made, fx: dict[str, Path]) -> None:
    rows = {row["code"]: row for row in made.found.warnings()}
    clipping = rows["clipping"]
    assert clipping["tracks"] == 1 and clipping["share"] == pytest.approx(1 / 3, abs=0.001)
    assert clipping["severity"] == "problem"
    # The one value is the clipped file's own count of runs, read apart from the survey.
    alone = pipeline.measure(fx["clipped"], made.paths, Settings(), "hip-hop")["mix"]
    runs = next(flag.value for flag in alone.flags if flag.code == "clipping")
    assert clipping["value"] == {"min": runs, "p10": runs, "p50": runs, "p90": runs, "max": runs}
    counts = [row["tracks"] for row in made.found.warnings()]
    assert counts == sorted(counts, reverse=True), "the commonest warning comes first"


def test_figures_lie_where_the_songs_do_and_a_threshold_moves_the_share(
    made: Made, fx: dict[str, Path]
) -> None:
    found = made.found
    rows = {row["threshold"]: row for row in found.figures()}
    loud = rows["already_mastered_lufs"]
    own = [
        pipeline.measure(fx[source], made.paths, Settings(), "hip-hop")["mix"].loudness.lufs_i
        for source in SONGS.values()
    ]
    assert loud["tracks"] == 3 and loud["raised"] == "above" and loud["limit"] == -12.0
    assert loud["spread"]["p50"] == pytest.approx(statistics.median(own), abs=0.001)
    assert loud["spread"]["min"] == pytest.approx(min(own), abs=0.001)
    assert loud["beyond"] == pytest.approx(sum(v > -12.0 for v in own) / 3, abs=0.001)
    assert rows["band_delta_db"]["tracks"] == 3, "each was compared with the reference"

    def share(threshold: str, limit: float) -> float:
        moved = replace(found, thresholds={**found.thresholds, threshold: limit})
        return {row["threshold"]: row for row in moved.figures()}[threshold]["beyond"]

    # A figure that warns above its threshold, then one that warns below.
    assert share("already_mastered_lufs", -100.0) == 1.0
    assert share("already_mastered_lufs", 100.0) == 0.0
    assert share("low_crest_db", 100.0) == 1.0
    assert share("low_crest_db", -100.0) == 0.0


def test_the_anonymous_file_names_no_song_and_no_folder(made: Made) -> None:
    named = made.found.to_dict()
    assert [track["track"] for track in named["tracks"]] == sorted(SONGS)
    assert named["folder"] == "Quartz Sessions" and named["skipped"][0]["track"] == "Yak Snippet"
    assert named["thresholds"]["band_delta_db"] == 3.0 and named["measured"] == 3

    bare = made.found.to_dict(anonymous=True)
    text = json.dumps(bare).casefold()
    for word in ("night", "drive", "rough", "zebra", "sketch", "yak", "snippet", "quartz", "ep/"):
        assert word not in text, word
    assert [track["track"] for track in bare["tracks"]] == ["1", "2", "3"]
    assert bare["skipped"] == [{"track": None, "kind": "AudioError", "reason": None}]
    # Numbering leaves the numbers as they were.
    assert bare["warnings"] == named["warnings"] and bare["figures"] == named["figures"]
    assert [t["figures"] for t in bare["tracks"]] == [t["figures"] for t in named["tracks"]]


def test_survey_from_the_command_line(
    data_root: Path, tmp_path: Path, fx: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "Quartz Sessions"
    folder.mkdir()
    shutil.copy(fx["clipped"], folder / "Rough Mix.wav")
    shutil.copy(fx["loop"], folder / "Night Drive.wav")
    monkeypatch.chdir(tmp_path)

    first = runner.invoke(app, ["survey", str(folder), "--anonymous"])
    assert first.exit_code == 0, first.output
    assert "2 songs measured in Quartz Sessions, with no genre to compare with." in first.output
    assert "clipping" in first.output and "1 of 2" in first.output
    written = tmp_path / "survey-quartz-sessions.json"
    assert f"survey: {written.name}" in first.output
    data = json.loads(written.read_text(encoding="utf-8"))
    assert data["measured"] == 2 and data["folder"] is None and data["genre"] is None
    assert "rough" not in written.read_text(encoding="utf-8").casefold()
    assert not (data_root / "projects").exists() or not any((data_root / "projects").iterdir())

    # A second survey does not write over the first: it says so before it measures.
    again = runner.invoke(app, ["survey", str(folder)])
    assert again.exit_code == 1 and "already there; name another with --out" in again.output
    assert "measured" not in again.output
    named = runner.invoke(app, ["survey", str(folder), "--out", str(tmp_path / "second.json")])
    assert named.exit_code == 0, named.output
    assert json.loads((tmp_path / "second.json").read_text())["tracks"][0]["track"] == "Night Drive"

    empty = tmp_path / "empty"
    empty.mkdir()
    nothing = runner.invoke(app, ["survey", str(empty)])
    assert nothing.exit_code == 1 and "no audio files under" in nothing.output
    assert not (tmp_path / "survey-empty.json").exists()
