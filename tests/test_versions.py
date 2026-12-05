from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from conftest import Shared
from masterbench import audio_io, fixtures
from masterbench.analysis import loudness
from masterbench.config import Paths, Settings
from masterbench.master import pipeline
from masterbench.master.pipeline import MasterOptions, RunResult
from masterbench.references import library, target_curve
from masterbench.release import versions
from masterbench.release.versions import VersionError
from masterbench.stems import separate, workflow

SR = fixtures.SR
NAMES = {"drums": "Drums", "bass": "808 Bass", "other": "Pads", "vocals": "Lead Vox"}


@pytest.fixture(scope="module")
def made(shared: Shared, fx: dict[str, Path]):
    """A track with stems from 'Logic', a hip-hop reference, and a two-reference curve.

    Made once for the tests that take `song`.
    """
    paths, settings = shared.paths, Settings()
    stems, _ = fixtures.song_stems()
    for role, audio in stems.items():
        fixtures.write_wav(shared.work / "stems" / f"{NAMES[role]}.wav", audio)
    library.add(paths, fx["reference"], "hip-hop", settings)
    second = fixtures.write_wav(shared.work / "ref2.wav", fixtures.arranged_song(seed=4)[0])
    library.add(paths, second, "hip-hop", settings)
    target_curve.build(paths, "hip-hop")
    project, stem_set = workflow.import_logic_stems(
        paths, shared.work / "stems", "Night Drive", "hip-hop"
    )
    shared.keep()
    return project, stem_set


@pytest.fixture
def song(made, paths: Paths):
    """That track, in a data folder put back as it was when the track was made."""
    return copy.deepcopy(made)


def master(song, paths: Paths, settings: Settings, **options) -> RunResult:
    project, _ = song
    chosen = MasterOptions.from_settings(
        settings, options.pop("reference", "hip-hop/default"), title="Night Drive", **options
    )
    return pipeline.master(project.input_path, chosen, paths, settings)


def parts(run: RunResult) -> dict[str, np.ndarray]:
    folder = versions.versions_dir(run)
    return {
        name: audio_io.load(folder / f"{name}_24.wav")[0] for name in ("instrumental", "acapella")
    }


def test_matchering_master_is_reproduced_on_the_parts(
    song, paths: Paths, settings: Settings
) -> None:
    """Phase 7 criterion: instrumental + a cappella, before limiting, is the master."""
    run = master(song, paths, settings)
    made = versions.make(run, paths, settings)
    assert made.method == "fitted" and not made.separated
    assert made.sum_error_db < versions.GOOD_SUM_DB, "within the set error of -25 dB"
    assert made.sum_error_db < -30, "in fact about -35 dB on the fixture"
    assert made.stems_vs_mix_db < -90, "Logic stems add up to the mix"
    assert [f.code for f in made.flags] == ["fitted_processing"]

    main, _ = audio_io.load(run.output("master_24"))
    written = parts(run)
    assert written["instrumental"].shape == written["acapella"].shape == main.shape
    assert versions.error_db(written["instrumental"] + written["acapella"], main) < -25
    for version in made.versions:
        assert version.true_peak_dbtp <= -1.0 + 0.05
        measured = loudness.integrated(written[version.name], SR)
        assert version.lufs_i == pytest.approx(measured, abs=0.05)
    by_name = {v.name: v for v in made.versions}
    assert by_name["instrumental"].lufs_i > by_name["acapella"].lufs_i
    assert by_name["acapella"].limiter_reduction_db == 0.0, "an a cappella is not limited hard"


def test_curve_master_is_reproduced_exactly(song, paths: Paths, settings: Settings) -> None:
    run = master(song, paths, settings, reference="", mode="curve", genre="hip-hop")
    made = versions.make(run, paths, settings)
    assert made.method == "exact" and made.flags == []
    assert made.sum_error_db < -30, "what remains is the limiter's own work on the master"

    # With the limiter put back, the summed parts are the master to within the file's precision.
    _, stem_set = song
    eq_gain, _ = versions.locked_process(
        run, audio_io.load(run.mix_path)[0], audio_io.load(run.output("master_24"))[0], SR
    )
    from masterbench.master import limiter

    total = eq_gain(separate.mixdown(stem_set))
    limited = limiter.true_peak_limit(total, SR, -1.0).audio
    assert versions.error_db(limited, audio_io.load(run.output("master_24"))[0]) < -70


def test_locked_processing_is_linear(song, paths: Paths, settings: Settings) -> None:
    _, stem_set = song
    for options in ({}, {"reference": "", "mode": "curve", "genre": "hip-hop"}):
        run = master(song, paths, settings, **options)
        mix, master_audio = (
            audio_io.load(run.mix_path)[0],
            audio_io.load(run.output("master_24"))[0],
        )
        process, _ = versions.locked_process(run, mix, master_audio, SR)
        vocal = stem_set.load("lead-vox")
        rest = separate.mixdown(stem_set) - vocal
        assert versions.error_db(process(vocal) + process(rest), process(vocal + rest)) < -100


def test_chains_decide_between_exact_and_fitted(song, paths: Paths, settings: Settings) -> None:
    curve = {"reference": "", "mode": "curve", "genre": "hip-hop"}
    filtered = master(song, paths, settings, **curve, pre_chain="streaming-safe")
    made = versions.make(filtered, paths, settings)
    assert made.method == "exact" and made.sum_error_db < -30, "a high-pass is linear"

    saturated = master(song, paths, settings, **curve, post_chain="warm")
    made = versions.make(saturated, paths, settings)
    assert made.method == "fitted", "saturation depends on the level, so it cannot be split"
    assert made.sum_error_db < versions.GOOD_SUM_DB


def test_versions_are_stored_beside_the_project(song, paths: Paths, settings: Settings) -> None:
    run = master(song, paths, settings)
    assert versions.load(run) is None
    made = versions.make(run, paths, settings)
    folder = paths.projects / "night-drive" / "versions" / run.manifest.id
    assert versions.versions_dir(run) == folder
    assert {f.name for f in folder.iterdir()} == {
        "instrumental_24.wav",
        "acapella_24.wav",
        "versions.json",
    }
    assert json.loads((folder / "versions.json").read_text())["run_id"] == run.manifest.id
    assert versions.load(run) == made
    (folder / "acapella_24.wav").unlink()
    assert versions.load(run) is None


def test_separated_stems_are_flagged(song, paths: Paths, settings: Settings) -> None:
    project, real = song
    run = master(song, paths, settings)

    def fake(source: Path, model_file: str, out_dir: Path) -> list[Path]:
        audio, info = audio_io.load(source)
        return [
            audio_io.save_wav(out_dir / f"x_({stem})_m.wav", audio * share, info.sample_rate, 32)
            for stem, share in (("Vocals", 0.3), ("Instrumental", 0.7))
        ]

    separated = workflow.separate_mix(project, "mdx-2", fake)
    made = versions.make(run, paths, settings, stem_set_name=separated.name)
    assert made.separated and made.stem_set == separated.name
    assert "separated_stems" in {f.code for f in made.flags}
    assert versions.make(run, paths, settings).stem_set == real.name, "Logic stems are preferred"


def test_stems_that_miss_part_of_the_mix_are_called_out(
    song, paths: Paths, settings: Settings
) -> None:
    _, stem_set = song
    run = master(song, paths, settings)
    fixtures.write_wav(stem_set.path("pads"), np.zeros((stem_set.frames, 2)), SR, "FLOAT")
    made = versions.make(run, paths, settings)
    flagged = {f.code: f for f in made.flags}
    assert (
        "stems_differ_from_mix" in flagged
        and "missing from the stems" in flagged["stems_differ_from_mix"].message
    )
    assert made.stems_vs_mix_db > versions.GOOD_SUM_DB


def test_the_sum_and_the_stems_are_each_graded_good_warning_or_problem() -> None:
    """INV-11: -25 dB or better is good, to -15 dB a warning, above that a problem."""

    def grades(sum_error: float, stems_error: float) -> dict[str, str]:
        return {f.code: f.severity for f in versions._flags(False, "exact", sum_error, stems_error)}

    assert grades(-25.0, -25.0) == {}
    assert grades(-20.0, -90.0) == {"versions_sum_loosely": "warn"}
    assert grades(-15.0, -90.0) == {"versions_sum_loosely": "warn"}
    assert grades(-14.9, -90.0) == {"versions_do_not_sum": "problem"}
    assert grades(-30.0, -20.0) == {"stems_differ_from_mix": "warn"}
    both = versions._flags(False, "exact", -8.0, -8.0)
    assert [(f.code, f.severity) for f in both] == [
        ("stems_differ_from_mix", "problem"),
        ("versions_do_not_sum", "problem"),
    ], "stems that are far off no longer hide the versions' own grade"
    assert "stems do not add up" in both[1].message and "fixed filter" not in both[1].message
    alone = versions._flags(False, "exact", -8.0, -90.0)
    assert "fixed filter" in alone[0].message


def test_a_missing_part_is_a_problem_and_a_small_difference_a_warning(
    song, paths: Paths, settings: Settings
) -> None:
    _, stem_set = song
    run = master(song, paths, settings)
    pads = stem_set.load("pads")
    fixtures.write_wav(stem_set.path("pads"), pads * 0.5, SR, "FLOAT")
    slightly = versions.make(run, paths, settings)
    assert versions.POOR_SUM_DB >= slightly.stems_vs_mix_db > versions.GOOD_SUM_DB
    assert {f.code: f.severity for f in slightly.flags}["stems_differ_from_mix"] == "warn"

    fixtures.write_wav(stem_set.path("drums"), np.zeros((stem_set.frames, 2)), SR, "FLOAT")
    badly = {f.code: f.severity for f in versions.make(run, paths, settings).flags}
    assert badly["stems_differ_from_mix"] == "problem"
    assert badly["versions_do_not_sum"] == "problem"


def test_the_newest_stems_are_used_and_an_older_set_can_be_named(
    song, paths: Paths, settings: Settings, tmp_path: Path
) -> None:
    project, first = song
    run = master(song, paths, settings)
    stems, _ = fixtures.song_stems()
    for role, audio in stems.items():
        changed = audio * (0.0 if role == "other" else 1.0)
        fixtures.write_wav(tmp_path / "later" / f"{NAMES[role]}.wav", changed)
    later = separate.import_stems(tmp_path / "later", project.dir / "stems")
    assert later.name != first.name and later.created_at > first.created_at

    assert [s.name for s in versions.usable_sets(run)] == [later.name, first.name]
    assert versions.make(run, paths, settings).stem_set == later.name, "the newest import"
    named = versions.make(run, paths, settings, stem_set_name=first.name)
    assert named.stem_set == first.name and named.stems_vs_mix_db < -90
    assert workflow.find_set(paths, "night-drive") == later, "the same choice everywhere"


def test_versions_of_a_rebalanced_master_come_from_the_stems_as_rebalanced(
    song, paths: Paths, settings: Settings
) -> None:
    project, stem_set = song
    options = MasterOptions.from_settings(
        settings, "hip-hop/default", title="Night Drive", genre="hip-hop"
    )
    gains = {"lead-vox": 4.0, "drums": -3.0}
    _, run = workflow.rebalance_and_master(
        paths, settings, stem_set, gains, options, chains={"808-bass": "warm"}
    )
    made_from = run.manifest.settings["made_from"]
    assert made_from["kind"] == "rebalance" and made_from["stem_set"] == stem_set.name
    assert made_from["gains_db"] == gains and made_from["chains"] == {"808-bass": "warm"}

    mix, _ = audio_io.load(run.mix_path)
    plain = versions.error_db(separate.mixdown(stem_set), mix)
    assert plain > versions.POOR_SUM_DB, "the stems as imported are not this run's mix"
    made = versions.make(run, paths, settings)
    assert made.stem_set == stem_set.name and made.stems_vs_mix_db < -90
    assert "stems_differ_from_mix" not in {f.code for f in made.flags}
    assert made.sum_error_db < versions.GOOD_SUM_DB
    assert versions.usable_sets(run) == [], "its parts are its own: there is nothing to choose"
    with pytest.raises(VersionError, match="built from its own parts"):
        versions.make(run, paths, settings, stem_set_name="logic-other")


def test_a_rebalance_that_cannot_be_repeated_says_so(
    song, paths: Paths, settings: Settings
) -> None:
    _, stem_set = song
    options = MasterOptions.from_settings(
        settings, "hip-hop/default", title="Night Drive", genre="hip-hop"
    )
    _, run = workflow.rebalance_and_master(paths, settings, stem_set, {"drums": -2.0}, options)
    for file in stem_set.dir.iterdir():
        file.unlink()
    with pytest.raises(VersionError, match="no longer with the track"):
        versions.make(run, paths, settings)


def test_versions_need_a_master_and_usable_stems(
    paths: Paths, settings: Settings, reference, fx: dict[str, Path], tmp_path: Path
) -> None:
    analyzed = pipeline.analyze(fx["loop"], paths, settings)
    with pytest.raises(VersionError, match="made from a master"):
        versions.make(analyzed, paths, settings)
    mastered = pipeline.master(
        fx["loop"], MasterOptions.from_settings(settings, "hip-hop/default"), paths, settings
    )
    with pytest.raises(VersionError, match="need stems with a vocal"):
        versions.make(mastered, paths, settings)
