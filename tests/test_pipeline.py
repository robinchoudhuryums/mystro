from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import soundfile as sf

from masterbench import audio_io, fixtures, index, summary
from masterbench.analysis import loudness
from masterbench.audio_io import AudioError
from masterbench.config import Paths, Settings
from masterbench.master import limiter, matchering_engine, pipeline
from masterbench.master.matchering_engine import MasteringError
from masterbench.master.pipeline import MasterOptions
from masterbench.references.library import Reference
from test_loudness import ffmpeg_ebur128


def options(settings: Settings, **overrides) -> MasterOptions:
    return MasterOptions.from_settings(settings, "hip-hop/default", **overrides)


def dump(paths: Paths) -> dict[str, list[tuple]]:
    """Index contents without surrogate ids, for before/after comparison."""
    queries = {
        "tracks": "SELECT slug, title, genre, created_at FROM tracks ORDER BY slug",
        "runs": "SELECT r.id, t.slug, r.kind, r.settings_json, r.path, r.lib_versions_json,"
        " r.created_at FROM runs r JOIN tracks t ON t.id = r.track_id ORDER BY r.id",
        "analyses": "SELECT run_id, source_path, role, sha256, sample_rate, lufs_i, true_peak_dbtp,"
        " lra, crest_db, correlation, low_mono_corr FROM analyses"
        " ORDER BY source_path, role, run_id",
        "band_deltas": "SELECT a.source_path, a.role, a.run_id, d.band, d.delta_db, d.vs, d.section"
        " FROM band_deltas d JOIN analyses a ON a.id = d.analysis_id"
        " ORDER BY a.source_path, a.role, a.run_id, d.band",
        "flags": "SELECT a.source_path, f.code, f.severity, f.message, f.value FROM flags f"
        " JOIN analyses a ON a.id = f.analysis_id ORDER BY a.source_path, f.code",
        "references": "SELECT genre, name, path, is_default, notes FROM reference_tracks"
        " ORDER BY path",
    }
    with index.open_index(paths) as conn:
        return {name: [tuple(row) for row in conn.execute(sql)] for name, sql in queries.items()}


def test_master_hits_the_streaming_target(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path]
) -> None:
    source_hash = audio_io.file_sha256(fx["loop"])
    stages: list[tuple[str, float]] = []
    result = pipeline.master(
        fx["loop"], options(settings), paths, settings, lambda s, f: stages.append((s, f))
    )

    master_24, master_16 = result.output("master_24"), result.output("master_16")
    audio, info = audio_io.load(master_24)
    measured = loudness.measure(audio, info.sample_rate)
    assert measured.lufs_i == pytest.approx(-14.0, abs=0.2)
    assert measured.true_peak_dbtp <= -1.0
    assert (info.subtype, info.sample_rate, info.channels) == ("PCM_24", 44100, 2)
    assert info.frames == sf.info(fx["loop"]).frames
    assert sf.info(master_16).subtype == "PCM_16"
    # Both files as shipped, on a meter that is not this project's (ffmpeg prints one
    # decimal), and the 16-bit one, which is dithered after the limiter, on ours too.
    assert ffmpeg_ebur128(master_24)["peak"] <= -1.0
    assert ffmpeg_ebur128(master_16)["peak"] <= -1.0
    sixteen, _ = audio_io.load(master_16)
    assert loudness.measure(sixteen, info.sample_rate).true_peak_dbtp <= -1.0
    assert ffmpeg_ebur128(master_24)["i"] == pytest.approx(-14.0, abs=0.2)

    assert audio_io.file_sha256(fx["loop"]) == source_hash, "the input file is never modified"
    assert audio_io.file_sha256(result.mix_path) == source_hash
    assert [f.code for f in result.flags] == ["bass_detuned"], "the planted detuned 808 note"
    assert [f for _, f in stages] == sorted(f for _, f in stages) and stages[-1] == ("Done", 1.0)


def test_run_manifest_records_what_is_needed_to_reproduce(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path]
) -> None:
    result = pipeline.master(fx["loop"], options(settings), paths, settings)
    manifest = json.loads((result.run_dir / "run.json").read_text())
    assert manifest["kind"] == "master" and manifest["id"] == result.run_dir.name
    assert manifest["track"] == {**manifest["track"], "slug": "loop", "genre": "hip-hop"}
    assert manifest["input_file"] == "input/loop.wav"
    assert manifest["input_sha256"] == audio_io.file_sha256(fx["loop"])
    assert manifest["settings"] == {
        "mode": "matchering",
        "reference": {
            "spec": "hip-hop/reference",
            "path": str(reference.path),
            "sha256": reference.report.sha256,
        },
        "target_lufs": -14.0,
        "ceiling_dbtp": -1.0,
        "pre_chain": None,
        "post_chain": None,
    }
    assert {"masterbench", "matchering", "numpy", "scipy"} <= set(manifest["lib_versions"])
    analysis = json.loads((result.run_dir / "analysis.json").read_text())
    assert set(analysis) == {"mix", "master", "reference"}
    loaded = pipeline.load_run(paths, result.manifest.id)
    assert loaded.manifest == result.manifest and loaded.reports == result.reports


def test_same_input_and_settings_give_the_same_master(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path]
) -> None:
    first = pipeline.master(fx["loop"], options(settings), paths, settings)
    second = pipeline.master(fx["loop"], options(settings), paths, settings)
    assert first.run_dir != second.run_dir, "every master is a new run"
    for name in ("master_24", "master_16"):
        assert first.output(name).read_bytes() == second.output(name).read_bytes()


def test_sample_rate_and_mono_input_are_handled(
    paths: Paths, settings: Settings, reference: Reference, tmp_path: Path
) -> None:
    loop, _ = fixtures.drum_808_loop(sr=48000)
    mono = fixtures.write_wav(tmp_path / "mono48.wav", loop.mean(axis=1), 48000)
    result = pipeline.master(mono, options(settings, genre="house"), paths, settings)
    info = sf.info(result.output("master_24"))
    assert (info.samplerate, info.channels, info.frames) == (48000, 2, len(loop))
    assert result.manifest.track.genre == "house"
    assert "mono" in {flag.code for flag in result.reports["mix"].flags}
    assert result.reports["master"].loudness.lufs_i == pytest.approx(-14.0, abs=0.2)


def test_louder_target_is_reported_honestly(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path]
) -> None:
    loud = MasterOptions("hip-hop/default", -8.0, -1.0)
    result = pipeline.master(fx["loop"], loud, paths, settings)
    master = result.reports["master"]
    assert master.loudness.true_peak_dbtp <= -1.0
    codes = {flag.code for flag in master.flags}
    assert {"heavy_limiting", "loud_for_spotify"} <= codes
    # -8 is out of reach within the cap: the master stops short, and says by how much.
    stats = result.manifest.stats
    assert stats["max_reduction_db"] <= limiter.MAX_REDUCTION_DB + 0.5
    shortfall = master.loudness.lufs_i - -8.0
    assert shortfall < -1.0, "quieter than asked, not limited harder"
    missed = next(flag for flag in master.flags if flag.code == "off_target")
    assert missed.severity == "warn" and missed.value == pytest.approx(shortfall, abs=0.01)
    assert f"{master.loudness.lufs_i:.1f} LUFS missed the -8.0 target" in missed.message
    assert not summary.release_checklist(result, -14.0, -1.0)[0][0], "the checklist fails it too"
    further = pipeline.master(
        fx["loop"], MasterOptions("hip-hop/default", -4.0, -1.0), paths, settings
    )
    assert further.reports["master"].loudness.lufs_i == pytest.approx(
        master.loudness.lufs_i, abs=0.05
    ), "asking for still more gives the same master, not a harder-limited one"
    assert further.manifest.stats["max_reduction_db"] == pytest.approx(
        stats["max_reduction_db"], abs=0.05
    )
    quieter = pipeline.master(
        fx["loop"], MasterOptions("hip-hop/default", -10.0, -2.0), paths, settings
    )
    assert "loud_for_spotify" not in {f.code for f in quieter.reports["master"].flags}
    assert result.manifest.stats["max_reduction_db"] > pipeline.HEAVY_LIMITING_DB


def test_reference_loudness_can_be_kept(
    paths: Paths,
    settings: Settings,
    reference: Reference,
    fx: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    match = matchering_engine.match
    # This loop matched to this reference needs more limiting than is allowed (the test
    # below), so the match is taken down a little here to see the plain case.
    monkeypatch.setattr(matchering_engine, "match", lambda *args: match(*args) * 10 ** (-3 / 20))
    result = pipeline.master(
        fx["loop"], MasterOptions("hip-hop/default", None, -1.0), paths, settings
    )
    assert result.manifest.stats["gain_db"] == 0.0
    assert 0 < result.manifest.stats["max_reduction_db"] <= limiter.MAX_REDUCTION_DB
    master = result.reports["master"]
    assert master.loudness.true_peak_dbtp <= -1.0 and master.loudness.lufs_i > -13.0
    assert "loudness_held_back" not in {f.code for f in master.flags}
    # The run had no target, so the release checklist has none to hold it to.
    passed, text = summary.release_checklist(result, -14.0, -1.0)[0]
    assert passed and "as matched (no target)" in text


def test_keeping_the_reference_loudness_stops_at_the_limiting_cap(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path]
) -> None:
    result = pipeline.master(
        fx["loop"], MasterOptions("hip-hop/default", None, -1.0), paths, settings
    )
    stats = result.manifest.stats
    assert stats["max_reduction_db"] <= limiter.MAX_REDUCTION_DB + 0.5
    assert stats["gain_db"] < -1, "turned down by what the cap would not allow"
    master = result.reports["master"]
    assert master.loudness.true_peak_dbtp <= -1.0
    flags = {f.code: f for f in master.flags}
    assert flags["loudness_held_back"].value == pytest.approx(stats["gain_db"], abs=0.01)
    assert f"turned down {-stats['gain_db']:.1f} dB" in flags["loudness_held_back"].message
    passed, text = summary.release_checklist(result, -14.0, -1.0)[0]
    assert not passed and "turned down to stay within the limiting cap (no target)" in text


def test_engine_errors_are_clear(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path]
) -> None:
    with pytest.raises(MasteringError, match="same file"):
        pipeline.master(fx["reference"], options(settings), paths, settings)
    with pytest.raises(LookupError):
        pipeline.load_run(paths, "20260101-000000-abcdef")
    with pytest.raises(LookupError):
        pipeline.load_run(paths, "*")


def test_analyze_only_run_carries_validation_flags(
    paths: Paths, settings: Settings, fx: dict[str, Path]
) -> None:
    result = pipeline.analyze(fx["clipped"], paths, settings, genre="hip-hop")
    assert result.manifest.kind == "analysis_only" and result.manifest.outputs == {}
    assert set(result.reports) == {"mix"}
    assert {"clipping", "already_mastered"} <= {flag.code for flag in result.flags}
    assert not list(result.run_dir.glob("*.wav"))


def test_runs_are_indexed(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path]
) -> None:
    mastered = pipeline.master(fx["loop"], options(settings), paths, settings)
    pipeline.analyze(fx["clipped"], paths, settings)
    with index.open_index(paths) as conn:
        runs = index.recent_runs(conn)
        assert {(r["slug"], r["kind"]) for r in runs} == {
            ("loop", "master"),
            ("clipped", "analysis_only"),
        }
        assert [r["id"] for r in index.recent_runs(conn, kind="master")] == [mastered.manifest.id]
        row = conn.execute(
            "SELECT lufs_i, true_peak_dbtp FROM analyses WHERE run_id = ? AND role = 'master'",
            (mastered.manifest.id,),
        ).fetchone()
        assert row["lufs_i"] == pytest.approx(-14.0, abs=0.2) and row["true_peak_dbtp"] <= -1.0
        flagged = conn.execute("SELECT DISTINCT code FROM flags").fetchall()
        assert "clipping" in {r["code"] for r in flagged}
        assert index.input_already_run(conn, audio_io.file_sha256(fx["clipped"]), "analysis_only")
        assert not index.input_already_run(conn, audio_io.file_sha256(fx["loop"]), "analysis_only")


def test_deleting_the_database_and_reindexing_restores_it(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path]
) -> None:
    pipeline.master(fx["loop"], options(settings), paths, settings)
    pipeline.master(fx["loop"], MasterOptions("hip-hop/default", -11.0, -1.5), paths, settings)
    pipeline.analyze(fx["clipped"], paths, settings, genre="hip-hop")
    with index.open_index(paths) as conn:
        index.sync_references(conn, paths)
    before = dump(paths)
    assert len(before["runs"]) == 3 and len(before["references"]) == 1 and before["flags"]
    full = [row for row in before["band_deltas"] if row[6] == "full"]
    assert len(full) == 7 * 5, "mix and master of two runs, mix of the third"
    assert len(before["band_deltas"]) == 2 * len(full), "and the same again per section"

    for leftover in paths.root.glob("masterbench.db*"):
        leftover.unlink()
    with index.open_index(paths) as conn:
        counts = index.reindex(conn, paths)
    assert counts == {
        "tracks": 2,
        "runs": 3,
        "references": 1,
        "blind tests": 0,
        "notes": 0,
        "sessions": 0,
        "vocal reports": 0,
    }
    assert dump(paths) == before

    with index.open_index(paths) as conn:
        assert index.reindex(conn, paths) == counts, "reindex is repeatable"
    assert dump(paths) == before


def test_reindex_drops_tracks_whose_folder_is_gone(
    paths: Paths, settings: Settings, fx: dict[str, Path]
) -> None:
    pipeline.analyze(fx["loop"], paths, settings)
    doomed = pipeline.analyze(fx["clipped"], paths, settings)
    shutil.rmtree(doomed.run_dir.parent.parent)
    with index.open_index(paths) as conn:
        counts = index.reindex(conn, paths)
        assert counts == {
            "tracks": 1,
            "runs": 1,
            "references": 0,
            "blind tests": 0,
            "notes": 0,
            "sessions": 0,
            "vocal reports": 0,
        }
        assert [r["slug"] for r in conn.execute("SELECT slug FROM tracks")] == ["loop"]


def test_reports_compare_frequency_balance_with_the_reference(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path]
) -> None:
    result = pipeline.master(fx["loop"], options(settings), paths, settings)
    mix, master = result.reports["mix"], result.reports["master"]
    assert mix.band_deltas is not None and master.band_deltas is not None
    assert set(mix.band_deltas) == {
        "sub",
        "bass",
        "low_mids",
        "mids",
        "upper_mids",
        "presence",
        "air",
    }
    worst = lambda deltas: max(abs(v) for v in deltas.values())  # noqa: E731
    assert worst(master.band_deltas) < worst(mix.band_deltas), "matching moves toward the reference"
    assert result.reports["reference"].band_deltas is None
    assert mix.spectrum is not None and mix.stereo is not None and mix.short_term_lufs

    analyzed = pipeline.analyze(fx["pink_noise"], paths, settings, genre="hip-hop")
    assert set(analyzed.reports) == {"mix", "reference"}, "compared with the genre default"
    assert analyzed.manifest.settings["reference"]["spec"] == "hip-hop/reference"
    codes = {flag.code for flag in analyzed.flags}
    assert {"band_sub_under", "band_mids_over"} <= codes
    assert pipeline.analyze(fx["pink_noise"], paths, settings, genre="house").reports.keys() == {
        "mix"
    }


def test_a_run_that_fails_leaves_nothing_behind(
    paths: Paths,
    settings: Settings,
    reference: Reference,
    fx: dict[str, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def stored() -> list[str]:
        found = paths.projects.rglob("*") if paths.projects.is_dir() else []
        return sorted(str(path.relative_to(paths.projects)) for path in found)

    # A bounce that is refused is not kept: no copy, and no project made for it.
    short = audio_io.save_wav(tmp_path / "short.wav", fixtures.pink_noise(1.5), fixtures.SR)
    with pytest.raises(AudioError, match="at least 3 s"):
        pipeline.analyze(short, paths, settings)
    with pytest.raises(AudioError, match="at least 3 s"):
        pipeline.master(short, options(settings), paths, settings)
    with pytest.raises(MasteringError, match="the same file"):
        pipeline.master(reference.path, options(settings), paths, settings)
    assert stored() == []

    analyzed = pipeline.analyze(fx["loop"], paths, settings)
    title = analyzed.manifest.track.title
    before, indexed = stored(), dump(paths)
    assert any(name.endswith("run.json") for name in before)

    # A master that breaks after its files are written: the run folder goes, since nothing
    # would ever find it, and what the project held before stays.
    def broken(*args: object, **kwargs: object) -> list:
        raise RuntimeError("the analysis of the master broke")

    monkeypatch.setattr(pipeline.analysis, "master_flags", broken)
    with pytest.raises(RuntimeError):
        pipeline.master(fx["loop"], options(settings), paths, settings)
    assert stored() == before

    # A second bounce of the same track that fails: its copy goes, the first stays.
    with pytest.raises(RuntimeError):
        pipeline.master(fx["pink_noise"], options(settings, title=title), paths, settings)
    assert stored() == before
    # And as a track of its own, the project made for it goes too.
    with pytest.raises(RuntimeError):
        pipeline.master(fx["pink_noise"], options(settings), paths, settings)
    assert stored() == before and dump(paths) == indexed

    # Once the run is whole, something failing afterwards takes nothing away.
    monkeypatch.undo()

    def late(stage: str, fraction: float) -> None:
        if stage == "Done":
            raise RuntimeError("the page went away")

    with pytest.raises(RuntimeError):
        pipeline.master(fx["pink_noise"], options(settings), paths, settings, late)
    kept = [name for name in stored() if name not in before]
    assert any(name.endswith("run.json") for name in kept)
    assert any(name.endswith("input/pink_noise.wav") for name in kept)
