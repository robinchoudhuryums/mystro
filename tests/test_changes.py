"""What a bounce did to the findings of the one before it (`progress.changes`)."""

from __future__ import annotations

from dataclasses import replace
from itertools import count
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from conftest import Shared
from masterbench import audio_io, fixtures, progress, projects, summary
from masterbench.analysis.flags import Flag
from masterbench.config import Paths, Settings
from masterbench.master import pipeline
from masterbench.master.pipeline import RunResult
from masterbench.references import library

_numbers = count(1)


@pytest.fixture(scope="module")
def made(shared: Shared, fx: dict[str, Path]) -> dict[str, str]:
    """A song bounced clipped and then clean, and a track analyzed twice from one file."""
    paths, settings = shared.paths, Settings()
    library.add(paths, fx["reference"], "hip-hop", settings)
    runs = {
        "clipped": pipeline.analyze(fx["clipped"], paths, settings, "hip-hop", "song"),
        "clean": pipeline.analyze(fx["loop"], paths, settings, "hip-hop", "song"),
        "once": pipeline.analyze(fx["pink_noise"], paths, settings, "hip-hop"),
        "twice": pipeline.analyze(fx["pink_noise"], paths, settings, "hip-hop"),
    }
    shared.keep()
    return {name: run.manifest.id for name, run in runs.items()}


@pytest.fixture
def song(made: dict[str, str], paths: Paths) -> RunResult:
    """The clean bounce of the song, in a data folder put back as it was made."""
    return pipeline.load_run(paths, made["clean"])


def rebounce(
    paths: Paths,
    run: RunResult,
    flags: list[Flag] | None = None,
    settings: dict[str, Any] | None = None,
    **measured: Any,
) -> RunResult:
    """A later bounce of the run's track, written by hand: the same analysis with the
    findings, the settings and whatever else is named changed. Each is another file."""
    number = next(_numbers)
    mix = replace(run.reports["mix"], **measured)
    if flags is not None:
        mix = replace(mix, flags=flags)
    manifest = replace(
        run.manifest,
        id=f"20990101-0000{number:02d}-abcdef",
        created_at=f"2099-01-01T00:00:{number:02d}.000Z",
        input_file=f"input/bounce {number}.wav",
        input_sha256=f"{number:064d}",
        settings={**run.manifest.settings, **(settings or {})},
    )
    projects.write_run(run.run_dir.parent / manifest.id, manifest, {**run.reports, "mix": mix})
    return pipeline.load_run(paths, manifest.id)


def states(found: progress.Changes) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for change in found.findings:
        out.setdefault(change.state, []).append(change.code)
    return out


def test_a_clean_bounce_after_a_clipped_one_says_the_clipping_is_cleared(
    made: dict[str, str], paths: Paths
) -> None:
    found = progress.changes(paths, pipeline.load_run(paths, made["clean"]))
    assert found.against is not None and found.against.run_id == made["clipped"]
    assert found.against.file == "clipped.wav" and found.run.file == "loop.wav"
    cleared = [change for change in found.findings if change.state == "cleared"]
    assert "clipping" in {change.code for change in cleared}
    # The one detuned bass note is in both bounces, and is one finding.
    assert states(found)["same"] == ["bass_detuned"] and "new" not in states(found)
    assert found.counts()["cleared"] == len(cleared) == 3
    assert found.headline() == "Since the last bounce: 3 cleared, 1 as before."
    # The clean bounce is far quieter, and the comparison is with the same reference.
    assert found.loudness["lufs_i"] == pytest.approx(-16.1, abs=0.2)
    assert found.bands_against == "the reference" and len(found.bands) == 7
    assert found.warnings == []
    text = summary.changes_text(found)
    assert "Cleared (3)" in text and "Clipping:" in text and "against clipped.wav" in text


def test_a_fault_added_to_the_mix_shows_as_new_where_it_is(
    song: RunResult, paths: Paths, tmp_path: Path
) -> None:
    audio, info = audio_io.load(song.mix_path)
    rate = info.sample_rate
    seconds = np.arange(rate) / rate
    audio[10 * rate : 11 * rate] += 0.08 * np.sin(2 * np.pi * 3000 * seconds)[:, None]
    bounce = fixtures.write_wav(tmp_path / "song v2.wav", audio, rate)
    later = pipeline.analyze(bounce, paths, Settings(), "hip-hop", "song")
    found = progress.changes(paths, later)
    assert found.against is not None and found.against.run_id == song.manifest.id
    new = {change.code: change for change in found.findings if change.state == "new"}
    assert new["harsh_at"].at_s == pytest.approx(10.0, abs=0.3)
    assert "cleared" not in states(found) and states(found)["same"] == ["bass_detuned"]
    moved = {band.band: band.moved for band in found.bands}
    assert moved["upper_mids"] == "away"
    # The summary a command prints ends with the line, and how to see the rest.
    assert f"new, 1 as before. (masterbench changes {later.manifest.id})" in summary.as_text(
        later, found
    )


def test_the_same_file_analyzed_twice_has_nothing_to_compare(
    made: dict[str, str], paths: Paths
) -> None:
    first = progress.changes(paths, pipeline.load_run(paths, made["once"]))
    assert first.against is None and "first bounce" in (first.reason or "")
    again = progress.changes(paths, pipeline.load_run(paths, made["twice"]))
    assert again.against is None and "same file" in (again.reason or "")
    assert again.headline() is None and again.findings == []
    assert summary.changes_text(again) == again.reason
    # A run's summary says nothing about it.
    run = pipeline.load_run(paths, made["twice"])
    assert "Since the last bounce" not in summary.as_text(run, again)
    assert summary.as_text(run, again) == summary.as_text(run)


def test_the_bounce_before_is_the_newest_one_of_another_file(song: RunResult, paths: Paths) -> None:
    second = rebounce(paths, song)
    again = rebounce(paths, second)
    again = pipeline.load_run(paths, again.manifest.id)
    # The same file as `second`, analyzed once more, is still compared with the first.
    manifest = replace(second.manifest, id="20990101-000050-abcdef", created_at="2099-01-02")
    projects.write_run(second.run_dir.parent / manifest.id, manifest, second.reports)
    repeat = pipeline.load_run(paths, manifest.id)
    assert progress.changes(paths, again).against.run_id == second.manifest.id  # type: ignore[union-attr]
    assert progress.changes(paths, repeat).against.run_id == again.manifest.id  # type: ignore[union-attr]
    listed = progress.bounces(repeat)
    assert [b.run_id for b in listed][:2] == [again.manifest.id, second.manifest.id]
    assert [b.same_file for b in listed][:2] == [False, True]


def test_a_mix_built_from_stems_is_not_taken_for_the_last_bounce(
    song: RunResult, paths: Paths
) -> None:
    rebalanced = rebounce(paths, song, settings={"made_from": {"kind": "rebalance"}})
    later = rebounce(paths, song)
    assert progress.changes(paths, later).against.run_id == song.manifest.id  # type: ignore[union-attr]
    # The rebalance itself is compared with the bounce it came after.
    assert progress.changes(paths, rebalanced).against.run_id == song.manifest.id  # type: ignore[union-attr]


def test_another_run_can_be_named_to_compare_with(
    made: dict[str, str], song: RunResult, paths: Paths
) -> None:
    later = rebounce(paths, song)
    found = progress.changes(paths, later, against=made["clipped"])
    assert found.against is not None and found.against.run_id == made["clipped"]
    assert "clipping" in states(found)["cleared"]
    assert "itself" in (progress.changes(paths, later, later.manifest.id).reason or "")
    other = progress.changes(paths, later, against=made["once"])
    assert any("two tracks" in warning for warning in other.warnings)
    with pytest.raises(LookupError):
        progress.changes(paths, later, against="20000101-000000-000000")


def test_findings_at_a_moment_are_one_finding_when_they_are_close_in_time(
    song: RunResult, paths: Paths
) -> None:
    def harsh(at: float) -> Flag:
        return Flag("harsh_at", "warn", f"Harsh moment at {at:.0f} s.", 0.6, at, at + 0.4)

    first = rebounce(paths, song, flags=[harsh(30.0), harsh(72.0)])
    second = rebounce(paths, first, flags=[harsh(73.0), harsh(160.0)])
    found = progress.changes(paths, second)
    by_state = {change.state: change for change in found.findings}
    assert set(by_state) == {"same", "cleared", "new"} and len(found.findings) == 3
    assert by_state["same"].at_s == 73.0
    assert by_state["cleared"].at_s == 30.0 and by_state["new"].at_s == 160.0
    assert found.headline() == "Since the last bounce: 1 cleared, 1 new, 1 as before."


def test_a_long_finding_is_matched_by_the_stretch_it_covers(song: RunResult, paths: Paths) -> None:
    def cancels(start: float, end: float) -> Flag:
        return Flag("phase_at", "warn", f"Cancels from {start:.0f} s.", -0.5, start, end)

    first = rebounce(paths, song, flags=[cancels(20.0, 40.0)])
    # It starts five seconds later now, but is the same stretch.
    second = rebounce(paths, first, flags=[cancels(25.0, 38.0)])
    assert states(progress.changes(paths, second)) == {"same": ["phase_at"]}


def test_a_finding_is_better_or_worse_by_the_figure_it_carries(
    song: RunResult, paths: Paths
) -> None:
    def flag(code: str, value: float | None, words: str = "") -> Flag:
        return Flag(code, "warn", f"{code} {words or value}", value)

    first = rebounce(
        paths,
        song,
        flags=[
            flag("band_low_mids_over", 4.6),
            flag("band_air_under", -3.0),
            flag("phase_negative", -0.4),
            flag("mud", 3.0),
            flag("lossy_target", None, "lossy"),
            flag("weak_hook_contrast", 1.0),
        ],
    )
    second = rebounce(
        paths,
        first,
        flags=[
            flag("band_low_mids_over", 3.1),
            flag("band_air_under", -5.0),
            flag("phase_negative", -0.1),
            flag("mud", 3.2),
            flag("lossy_target", None, "lossy"),
            flag("weak_hook_contrast", 0.2),
        ],
    )
    found = progress.changes(paths, second)
    state = {change.code: change for change in found.findings}
    assert state["band_low_mids_over"].state == "better"
    assert (state["band_low_mids_over"].was, state["band_low_mids_over"].now) == (4.6, 3.1)
    # Further under is worse, though the figure went down.
    assert state["band_air_under"].state == "worse"
    # A correlation is better the higher it is; a hook's lift too, and this one fell.
    assert state["phase_negative"].state == "better"
    assert state["weak_hook_contrast"].state == "worse"
    # Too small a move to call, and a finding with no figure at all.
    assert state["mud"].state == "same" and state["lossy_target"].state == "same"
    # The earlier wording is kept where the figure moved, and only there.
    assert state["band_low_mids_over"].before == "band_low_mids_over 4.6"
    assert state["mud"].before is None
    assert found.headline() == "Since the last bounce: 2 better, 2 worse, 2 as before."
    text = summary.changes_text(found)
    assert "Still there, better (2)" in text and "before: band_low_mids_over 4.6" in text
    # What got worse is listed before what got better, and that before what is cleared.
    assert [change.state for change in found.findings] == ["worse"] * 2 + ["same"] * 2 + [
        "better"
    ] * 2


def test_resonances_are_told_apart_by_their_frequency(song: RunResult, paths: Paths) -> None:
    def peak(hz: float) -> Flag:
        return Flag("resonance", "info", f"A narrow peak at {hz:.0f} Hz.", hz)

    first = rebounce(paths, song, flags=[peak(800.0), peak(3000.0)])
    second = rebounce(paths, first, flags=[peak(3050.0), peak(6000.0)])
    found = progress.changes(paths, second)
    assert {(change.state, change.was, change.now) for change in found.findings} == {
        ("same", 3000.0, 3050.0),
        ("cleared", 800.0, None),
        ("new", None, 6000.0),
    }


def test_a_finding_about_the_song_and_the_same_one_about_its_hook_are_one(
    song: RunResult, paths: Paths
) -> None:
    whole = Flag("mud", "warn", "Mud: 4.0 dB above the reference.", 4.0)
    hook = Flag("mud", "warn", "Mud in the hook: 2.5 dB above the reference.", 2.5, 20.0, 40.0)
    first = rebounce(paths, song, flags=[whole])
    second = rebounce(paths, first, flags=[hook])
    found = progress.changes(paths, second)
    assert [(change.state, change.message) for change in found.findings] == [
        ("better", hook.message)
    ]


def test_bands_are_said_to_move_toward_or_away_from_the_curve_both_were_judged_by(
    song: RunResult, paths: Paths
) -> None:
    curve = {"curve": {"genre": "hip-hop", "created_at": "2026-01-01", "references": ["a", "b"]}}
    flat = dict.fromkeys(song.reports["mix"].bands or {}, 0.0)
    first = rebounce(
        paths, song, settings=curve, curve_deltas={**flat, "low_mids": 4.0, "air": -1.0}
    )
    second = rebounce(
        paths,
        first,
        settings=curve,
        curve_deltas={**flat, "low_mids": 2.5, "air": -3.0, "mids": 0.3},
    )
    found = progress.changes(paths, second)
    assert found.bands_against == "your genre curve"
    moved = {band.band: (band.before_db, band.after_db, band.moved) for band in found.bands}
    assert moved["low_mids"] == (4.0, 2.5, "toward")
    assert moved["air"] == (-1.0, -3.0, "away")
    assert moved["mids"] == (0.0, 0.3, "same")
    text = summary.changes_text(found)
    assert "Low-mids is closer to it: +4.0 dB then, +2.5 dB now." in text
    assert "Air is further from it" in text and "Mids is" not in text


def test_a_comparison_that_would_mislead_says_so(song: RunResult, paths: Paths) -> None:
    assert progress.changes(paths, rebounce(paths, song)).warnings == []

    # Another reference: nothing both were measured against, so no band is called closer.
    other = {"reference": {"spec": "hip-hop/other", "path": "x", "sha256": "f" * 64}}
    found = progress.changes(paths, rebounce(paths, song, settings=other))
    assert len(found.warnings) == 1 and "The reference changed (hip-hop/" in found.warnings[0]
    assert "hip-hop/other now" in found.warnings[0]
    assert found.bands == [] and found.bands_against is None
    # How far each band's level moved at equal loudness is still there.
    assert set(found.band_levels_db) == set(song.reports["mix"].bands or {})

    rebuilt = {"curve": {"genre": "hip-hop", "created_at": "2027-01-01", "references": ["a"]}}
    found = progress.changes(paths, rebounce(paths, song, settings=rebuilt), song.manifest.id)
    assert ["genre curve was built again" in warning for warning in found.warnings] == [True]

    country = replace(
        song, manifest=replace(song.manifest, track=replace(song.manifest.track, genre="country"))
    )
    found = progress.changes(paths, rebounce(paths, country), against=song.manifest.id)
    assert ["genre changed from hip-hop to country" in warning for warning in found.warnings] == [
        True
    ]


def test_sections_that_no_longer_line_up_are_said_and_their_loudness_left_out(
    song: RunResult, paths: Paths
) -> None:
    parts = song.reports["mix"].sections
    assert parts is not None and parts.items
    assert progress.changes(paths, rebounce(paths, song)).sections_lu != {}
    moved = replace(
        parts, items=[replace(item, start_s=item.start_s + 3.0) for item in parts.items]
    )
    found = progress.changes(paths, rebounce(paths, song, sections=moved))
    assert ["sections no longer line up" in warning for warning in found.warnings] == [True]
    assert found.sections_lu == {}
    # A second of drift in where a section was found is not a different arrangement.
    close = replace(
        parts, items=[replace(item, start_s=item.start_s + 1.0) for item in parts.items]
    )
    assert progress.changes(paths, rebounce(paths, song, sections=close)).warnings == []


def _curve(seconds: int) -> list[float]:
    """A loudness curve with a shape of its own: a quiet intro, a build, a loud hook."""
    return [
        round(-30.0 + 12.0 * np.tanh((t - 20) / 6) + 2.0 * np.sin(t / 3), 2) for t in range(seconds)
    ]


def test_a_shorter_bounce_is_compared_and_the_change_of_length_is_said(
    song: RunResult, paths: Paths
) -> None:
    def at(start: float) -> list[Flag]:
        return [
            Flag("harsh_at", "warn", f"Harsh moment at {start:.0f} s.", 0.6, start, start + 0.5)
        ]

    info = song.reports["mix"].info
    full = rebounce(
        paths, song, flags=at(40.0), info=replace(info, duration_s=60.0), short_term_lufs=_curve(60)
    )
    # The end was cut: the moment is where it was.
    tail_cut = rebounce(
        paths,
        full,
        flags=at(40.0),
        info=replace(info, duration_s=52.0),
        short_term_lufs=_curve(60)[:52],
    )
    found = progress.changes(paths, tail_cut, against=full.manifest.id)
    assert states(found) == {"same": ["harsh_at"]}
    assert len(found.warnings) == 1 and "8 s shorter than the one before" in found.warnings[0]
    assert "near the end" in found.warnings[0]

    # The start was cut: the same moment is eight seconds earlier in the file.
    head_cut = rebounce(
        paths,
        full,
        flags=at(32.0),
        info=replace(info, duration_s=52.0),
        short_term_lufs=_curve(60)[8:],
    )
    found = progress.changes(paths, head_cut, against=full.manifest.id)
    assert states(found) == {"same": ["harsh_at"]}
    assert "start 8 s later in the song" in found.warnings[0]

    # Without the curves to tell which end moved, the times are taken as they are.
    blind = rebounce(paths, full, flags=at(32.0), info=replace(info, duration_s=52.0))
    found = progress.changes(paths, blind, against=full.manifest.id)
    assert states(found) == {"new": ["harsh_at"], "cleared": ["harsh_at"]}


def test_a_comparison_that_fails_costs_the_line_and_not_the_summary(
    song: RunResult, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert progress.since(paths, song) == progress.changes(paths, song)

    def broken(*_: Any) -> None:
        raise RuntimeError("no")

    monkeypatch.setattr(progress, "_findings", broken)
    with pytest.raises(RuntimeError):
        progress.changes(paths, song)
    assert progress.since(paths, song) is None
    assert "Since the last bounce" not in summary.as_text(song, progress.since(paths, song))
    assert song.manifest.track.title in summary.as_text(song, None)
