from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import FakeAPI
from masterbench import config, db
from masterbench.cli import app
from masterbench.notes import mix_notes

runner = CliRunner()
NOTES_REPLY = {
    "summary": "The low end is doing the work.",
    "issues": [],
    "already_good": ["Punchy kick."],
    "caveats": [],
}


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0 and result.stdout.strip() == "0.1.0"


def test_init_creates_data_root_and_database(data_root: Path) -> None:
    first = runner.invoke(app, ["init"])
    assert first.exit_code == 0, first.output
    assert f"schema version {len(db.load_migrations())}" in first.stdout
    assert (data_root / "Inbox" / "electronic").is_dir()

    conn = db.connect(data_root / "masterbench.db")
    assert db.applied_versions(conn) == [m.version for m in db.load_migrations()]
    conn.close()

    second = runner.invoke(app, ["init"])
    assert second.exit_code == 0 and second.stdout == first.stdout


def test_fixtures_command(tmp_path: Path) -> None:
    result = runner.invoke(app, ["fixtures", str(tmp_path / "fx")])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "fx" / "loop.wav").is_file()
    assert (tmp_path / "fx" / "truth.json").is_file()
    assert not (tmp_path / "fx" / "extra").exists(), "the extra files are asked for"

    more = runner.invoke(app, ["fixtures", str(tmp_path / "fx"), "--extra"])
    assert more.exit_code == 0, more.output
    extra = tmp_path / "fx" / "extra"
    assert f"extra stems: {extra / 'stems'}" in more.output
    assert sorted(path.name for path in extra.iterdir()) == [
        "bright reference.wav",
        "fast loop.wav",
        "stems",
    ]


def test_master_workflow(data_root: Path, fx: dict[str, Path]) -> None:
    added = runner.invoke(app, ["ref", "add", str(fx["reference"]), "--genre", "hip-hop"])
    assert added.exit_code == 0, added.output
    assert added.stdout.startswith("hip-hop/reference (default): -8.7 LUFS")
    listed = runner.invoke(app, ["ref", "list"])
    assert listed.stdout.startswith("* hip-hop/reference")

    mastered = runner.invoke(app, ["master", str(fx["loop"])])
    assert mastered.exit_code == 0, mastered.output
    rows = {line.split()[0]: line.split() for line in mastered.stdout.splitlines() if line.strip()}
    assert rows["Master"][1] == "-14.0" and rows["Mix"][1] == "-19.7"
    assert "35 cents sharp of C2" in mastered.stdout, "the loop's planted detuned 808 note"
    assert "Key F minor" in mastered.stdout and "master_24.wav" in mastered.stdout
    assert len(list(data_root.glob("projects/loop/runs/*/master_16.wav"))) == 1

    louder = runner.invoke(app, ["master", str(fx["loop"]), "--lufs", "-11", "--ceiling", "-1.5"])
    assert louder.exit_code == 0 and " -11.0 " in louder.stdout

    analyzed = runner.invoke(app, ["analyze", str(fx["clipped"]), "--genre", "hip-hop"])
    assert analyzed.exit_code == 0 and "Clipping" in analyzed.stdout

    (data_root / "masterbench.db").unlink()
    reindexed = runner.invoke(app, ["reindex"])
    assert (
        reindexed.stdout.strip()
        == "2 tracks, 3 runs, 1 references, 0 blind tests, 0 notes, 0 sessions, 0 vocal reports"
    )

    run_id = min(p.parent.name for p in data_root.glob("projects/loop/runs/*/master_24.wav"))
    previewed = runner.invoke(app, ["preview", run_id])
    assert previewed.exit_code == 0, previewed.output
    assert "Ogg Vorbis" in previewed.stdout
    assert "Spotify (Normal) plays this unchanged." in previewed.stdout
    assert runner.invoke(app, ["preview", "20260101-000000-abcdef"]).exit_code == 1


def test_changes_since_the_last_bounce_from_the_command_line(
    data_root: Path, fx: dict[str, Path]
) -> None:
    first = runner.invoke(app, ["analyze", str(fx["clipped"]), "--title", "song"])
    assert first.exit_code == 0, first.output
    assert "Since the last bounce" not in first.stdout, "a first bounce has none before it"

    second = runner.invoke(app, ["analyze", str(fx["loop"]), "--title", "song"])
    assert second.exit_code == 0, second.output
    line = next(
        row for row in second.stdout.splitlines() if row.startswith("Since the last bounce")
    )
    assert "cleared" in line and "new" not in line
    older, newer = sorted(path.name for path in data_root.glob("projects/song/runs/*"))
    assert line.endswith(f"(masterbench changes {newer})")

    shown = runner.invoke(app, ["changes", newer])
    assert shown.exit_code == 0, shown.output
    assert shown.stdout.startswith(f"loop.wav ({newer}) against clipped.wav ({older}, ")
    assert "Cleared (" in shown.stdout and "✖ Clipping:" in shown.stdout
    assert "Loudness -16." in shown.stdout

    alone = runner.invoke(app, ["changes", older])
    assert alone.exit_code == 0 and "first bounce of this track" in alone.stdout

    named = runner.invoke(app, ["changes", older, "--against", newer, "--json"])
    assert named.exit_code == 0, named.output
    found = json.loads(named.stdout)
    assert found["against"]["run_id"] == newer
    assert "clipping" in {f["code"] for f in found["findings"] if f["state"] == "new"}

    missing = runner.invoke(app, ["changes", newer, "--against", "20000101-000000-000000"])
    assert missing.exit_code == 1 and "error: no run with id" in missing.stderr


def test_errors_exit_nonzero_with_a_message(data_root: Path, fx: dict[str, Path]) -> None:
    no_reference = runner.invoke(app, ["master", str(fx["loop"]), "--genre", "house"])
    assert no_reference.exit_code == 1
    assert "no reference 'default' in genre 'house'" in no_reference.output
    missing = runner.invoke(app, ["master", str(data_root / "nope.wav")])
    assert missing.exit_code == 2
    assert runner.invoke(app, ["ref", "default", "house", "nope"]).exit_code == 1
    assert runner.invoke(app, ["ref", "remove", "house", "nope"]).exit_code == 1


def test_a_typo_in_the_settings_file_is_one_line_that_names_it(data_root: Path) -> None:
    runner.invoke(app, ["init"])
    (data_root / "settings.toml").write_text("watch_stabel_s = 0.2\n", encoding="utf-8")
    for command in (["habits"], ["watch", "--once"], ["ref", "refresh"]):
        result = runner.invoke(app, command)
        assert result.exit_code == 1, command
        assert isinstance(result.exception, SystemExit), "a refusal, not a crash"
        said = " ".join(result.output.split())
        assert "settings.toml: unknown setting watch_stabel_s" in said, command
        assert "did you mean watch_stable_s?" in said
        assert "Traceback" not in result.output


def test_watch_once_processes_the_inbox(data_root: Path, fx: dict[str, Path], monkeypatch) -> None:
    runner.invoke(app, ["init"])
    (data_root / "settings.toml").write_text("watch_stable_s = 0.2\n", encoding="utf-8")
    shutil.copy(fx["vocal"], data_root / "Inbox" / "house" / "Hook idea.wav")
    result = runner.invoke(app, ["watch", "--once"])
    assert result.exit_code == 0, result.output
    assert "Analyzed: Hook idea: Mix: -17.1 LUFS" in result.stdout
    assert len(list(data_root.glob("projects/hook-idea/runs/*/run.json"))) == 1


def test_presets_and_chains_from_the_command_line(data_root: Path, fx: dict[str, Path]) -> None:
    listed = runner.invoke(app, ["preset", "list"])
    assert (
        listed.exit_code == 0
        and "gentle-glue        highpass > compressor > high_shelf" in listed.stdout
    )
    shown = runner.invoke(app, ["preset", "show", "warm"])
    assert 'type = "saturation"' in shown.stdout
    assert runner.invoke(app, ["preset", "show", "nope"]).exit_code == 1

    runner.invoke(app, ["ref", "add", str(fx["reference"]), "--genre", "hip-hop"])
    mastered = runner.invoke(
        app, ["master", str(fx["loop"]), "--pre", "streaming-safe", "--preset", "warm"]
    )
    assert mastered.exit_code == 0, mastered.output
    assert "Running the post-chain (warm)" in mastered.output
    broken = runner.invoke(app, ["master", str(fx["loop"]), "--post", "nope"])
    assert broken.exit_code == 1 and "no chain preset named 'nope'" in broken.output
    assert runner.invoke(app, ["plugins"]).exit_code == 0


def test_init_home_is_remembered_and_a_new_index_fills_itself(
    tmp_path: Path, fx: dict[str, Path]
) -> None:
    synced = tmp_path / "Mobile Documents" / "com~apple~CloudDocs" / "MasterBench"
    first = runner.invoke(app, ["init", "--home", str(synced)])
    assert first.exit_code == 0, first.output
    assert "index is kept on this machine only" in first.stdout
    assert not list(synced.glob("*.db*")), "no database inside the synced folder"

    analyzed = runner.invoke(app, ["analyze", str(fx["loop"])])
    assert analyzed.exit_code == 0 and list(synced.glob("projects/loop/runs/*/run.json"))

    for database in (tmp_path / "state").glob("index-*.db*"):
        database.unlink()
    again = runner.invoke(app, ["init"])
    assert "1 runs indexed" in again.stdout, "a missing index is rebuilt from the files"
    refused = runner.invoke(app, ["init", "--icloud"])
    assert refused.exit_code == 1 and str(Path.home()) in refused.output, (
        "no iCloud Drive in the test home, which is the only home it looks in"
    )
    config.icloud_drive().mkdir(parents=True)
    moved = runner.invoke(app, ["init", "--icloud"])
    assert moved.exit_code == 0 and (config.icloud_drive() / "MasterBench" / "Inbox").is_dir()
    assert config.data_root() == config.icloud_drive() / "MasterBench"
    assert config.data_root().is_relative_to(tmp_path), "and it is inside the test's own folders"


def test_stems_from_the_command_line(data_root: Path, tmp_path: Path, fx: dict[str, Path]) -> None:
    from masterbench import fixtures

    stems, _ = fixtures.song_stems()
    names = {"drums": "Drums", "bass": "808 Bass", "other": "Pads", "vocals": "Lead Vox"}
    for role, audio in stems.items():
        fixtures.write_wav(tmp_path / "stems" / f"{names[role]}.wav", audio)
    runner.invoke(app, ["ref", "add", str(fx["reference"]), "--genre", "hip-hop"])

    imported = runner.invoke(
        app,
        [
            "stems",
            "import",
            str(tmp_path / "stems"),
            "--title",
            "Night Drive",
            "--genre",
            "hip-hop",
        ],
    )
    assert imported.exit_code == 0, imported.output
    assert (
        "lead-vox                 vocals" in imported.stdout and "Vocal vs beat" in imported.stdout
    )
    listed = runner.invoke(app, ["stems", "list", "night-drive"])
    assert "from Logic" in listed.stdout and "808-bass" in listed.stdout
    assert runner.invoke(app, ["stems", "list", "nope"]).stdout.strip() == "no stem sets"

    mastered = runner.invoke(app, ["rebalance", "night-drive", "--gain", "lead-vox=+2"])
    assert mastered.exit_code == 0, mastered.output
    assert "Master     -14.0" in mastered.stdout
    too_much = runner.invoke(app, ["rebalance", "night-drive", "--gain", "drums=-9"])
    assert too_much.exit_code == 1 and "limited to ±6 dB" in too_much.output
    assert runner.invoke(app, ["rebalance", "night-drive", "--gain", "drums"]).exit_code == 2
    assert runner.invoke(app, ["rebalance", "nope", "--gain", "drums=1"]).exit_code == 1


def test_batch_and_notes_from_the_command_line(
    data_root: Path, tmp_path: Path, fx: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    runner.invoke(app, ["ref", "add", str(fx["reference"]), "--genre", "hip-hop"])
    broken = tmp_path / "broken.wav"
    broken.write_bytes(b"RIFF nope")
    done = runner.invoke(app, ["batch", str(fx["loop"]), str(fx["sine_sweep"]), "--name", "EP"])
    assert done.exit_code == 0, done.output
    assert "Loudness spread" in done.stdout and "sine_sweep" in done.stdout
    failed = runner.invoke(app, ["batch", str(fx["loop"]), str(broken)])
    assert failed.exit_code == 1 and "broken.wav failed" in failed.stdout

    run_id = min(p.parent.name for p in data_root.glob("projects/loop/runs/*/master_24.wav"))
    shown = runner.invoke(app, ["notes", run_id, "--payload", "--intent", "Punchy."])
    assert shown.exit_code == 0, shown.output
    assert '"intent": "Punchy."' in shown.stdout and "claude-sonnet-5-5" in shown.output
    assert runner.invoke(app, ["notes", "20260101-000000-abcdef", "--payload"]).exit_code == 1

    # Sending is asked about first, with the cost; no answer and "n" both send nothing.
    api = FakeAPI(NOTES_REPLY)
    monkeypatch.setattr(mix_notes, "make_client", api.client)
    question = "Send these numbers to Claude?"
    unanswered = runner.invoke(app, ["notes", run_id])
    assert unanswered.exit_code == 1 and "No answer, so nothing was sent" in unanswered.output
    assert "claude-sonnet-5-5: about" in unanswered.output and question in unanswered.output
    declined = runner.invoke(app, ["notes", run_id], input="n\n")
    assert declined.exit_code == 1 and "Nothing was sent." in declined.output
    assert api.requests == []
    agreed = runner.invoke(app, ["notes", run_id], input="y\n")
    assert agreed.exit_code == 0, agreed.output
    assert len(api.requests) == 1 and "The low end is doing the work." in agreed.stdout
    # The same question again is answered from what is stored: nothing to send or to ask.
    again = runner.invoke(app, ["notes", run_id])
    assert again.exit_code == 0 and question not in again.output and len(api.requests) == 1
    assert "The low end is doing the work." in again.stdout
    told = runner.invoke(app, ["notes", run_id, "--intent", "Punchy.", "--yes"])
    assert told.exit_code == 0 and question not in told.output and len(api.requests) == 2
    assert "roughly $" in told.output, "the cost is said either way"


def test_deep_analysis_from_the_command_line(data_root: Path, tmp_path: Path) -> None:
    from masterbench import fixtures

    refs = {"a": -7.0, "b": -5.0}
    for name, verse_db in refs.items():
        song = fixtures.arranged_song(verse_db=verse_db, seed=ord(name))[0]
        added = runner.invoke(
            app,
            [
                "ref",
                "add",
                str(fixtures.write_wav(tmp_path / f"{name}.wav", song)),
                "--genre",
                "hip-hop",
            ],
        )
        assert "quality: good" in added.stdout
    listed = runner.invoke(app, ["ref", "list"])
    assert "good" in listed.stdout and listed.stdout.startswith("* hip-hop/a")

    built = runner.invoke(app, ["curve", "build", "hip-hop"])
    assert built.exit_code == 0, built.output
    assert "hip-hop: built from 2 references" in built.stdout and "Hook minus verse" in built.stdout
    assert "sub" in runner.invoke(app, ["curve", "show", "hiphop"]).stdout
    assert runner.invoke(app, ["curve", "show", "house"]).exit_code == 1
    assert runner.invoke(app, ["curve", "build", "house"]).exit_code == 1

    weak = fixtures.write_wav(tmp_path / "Weak Hook.wav", fixtures.arranged_song(verse_db=-1.0)[0])
    suggested = runner.invoke(app, ["ref", "suggest", str(weak), "--genre", "hip-hop"])
    assert suggested.exit_code == 0 and suggested.stdout.count("hip-hop/") == 2

    mastered = runner.invoke(app, ["master", str(weak), "--curve", "--genre", "hip-hop"])
    assert mastered.exit_code == 0, mastered.output
    assert "Matching to the hip-hop curve" in mastered.output
    assert (
        "Key F minor" in mastered.stdout
        and "Sections (auto): intro 0:00, verse 1" in mastered.stdout
    )
    assert "It may not lift when it arrives." in mastered.stdout
    assert mastered.stdout.count("may not lift") == 1

    run_id = next(data_root.glob("projects/weak-hook/runs/*/master_24.wav")).parent.name
    shown = runner.invoke(app, ["sections", run_id])
    assert (
        "hook 1" in shown.stdout
        and "Hook minus verse: 1." in shown.stdout
        and "To edit: --set" in shown.stdout
    )
    saved = runner.invoke(app, ["sections", run_id, "--set", "0 intro, 6.9 verse, 20.6 hook"])
    assert saved.stdout.startswith("Saved: 0 intro, 6.9 verse, 20.6 hook")
    assert runner.invoke(app, ["sections", run_id, "--set", "5 solo"]).exit_code == 1
    assert "cleared" in runner.invoke(app, ["sections", run_id, "--clear"]).stdout

    assert "key set to F minor" in runner.invoke(app, ["key", "weak-hook", "f minor"]).stdout
    assert runner.invoke(app, ["key", "weak-hook", "H minor"]).exit_code == 1
    assert runner.invoke(app, ["key", "weak-hook"]).exit_code == 2
    assert "key cleared" in runner.invoke(app, ["key", "weak-hook", "--clear"]).stdout

    low = runner.invoke(app, ["lowend", run_id])
    assert low.exit_code == 0, low.output
    assert "C2" in low.stdout and "+35" in low.stdout and "35 cents sharp of C2" in low.stdout
    assert "needs drum and bass stems" in low.stdout

    sims = runner.invoke(app, ["speakers", run_id])
    assert sims.exit_code == 0, sims.output
    assert "Phone speaker: On this speaker the sub and bass are gone" in sims.stdout
    assert "approximations" in sims.stdout
    assert len(list(data_root.glob("projects/weak-hook/runs/*/previews/speaker_*.wav"))) == 6


def test_phase_seven_commands(data_root: Path, tmp_path: Path, fx: dict[str, Path]) -> None:
    from masterbench import fixtures

    stems, _ = fixtures.song_stems()
    names = {"drums": "Drums", "bass": "808 Bass", "other": "Pads", "vocals": "Lead Vox"}
    for role, audio in stems.items():
        fixtures.write_wav(tmp_path / "stems" / f"{names[role]}.wav", audio)
    runner.invoke(app, ["ref", "add", str(fx["reference"]), "--genre", "hip-hop"])
    runner.invoke(
        app,
        [
            "stems",
            "import",
            str(tmp_path / "stems"),
            "--title",
            "Night Drive",
            "--genre",
            "hip-hop",
        ],
    )
    bounce = next(data_root.glob("projects/night-drive/input/*.wav"))
    assert runner.invoke(app, ["master", str(bounce), "--title", "Night Drive"]).exit_code == 0
    run_id = next(data_root.glob("projects/night-drive/runs/*/master_24.wav")).parent.name

    made = runner.invoke(app, ["versions", run_id])
    assert made.exit_code == 0, made.output
    assert "instrumental" in made.stdout and "acapella" in made.stdout
    assert "Instrumental + a cappella is within -3" in made.stdout
    assert len(list(data_root.glob(f"projects/night-drive/versions/{run_id}/*_24.wav"))) == 2
    assert runner.invoke(app, ["analyze", str(fx["loop"])]).exit_code == 0
    analysis_only = next(data_root.glob("projects/loop/runs/*/run.json")).parent.name
    refused = runner.invoke(app, ["versions", analysis_only])
    assert refused.exit_code == 1 and "made from a master" in refused.output

    assert (
        "Habits need at least 3 analyzed tracks; there are 2."
        in runner.invoke(app, ["habits"]).stdout
    )
    shown = runner.invoke(app, ["trends", "--payload"])
    assert shown.exit_code == 0 and '"tracks_considered": 2' in shown.stdout
    unasked = runner.invoke(app, ["trends"])
    assert unasked.exit_code == 1 and "No answer, so nothing was sent" in unasked.output
    tone = runner.invoke(app, ["calibrate"])
    assert (
        "78 dB SPL" in tone.stdout
        and (data_root / "calibration" / "pink_noise_-20dBFS.wav").is_file()
    )


def test_vocal_commands(data_root: Path, tmp_path: Path, fx: dict[str, Path]) -> None:
    vocal = tmp_path / "Lead Vox.wav"
    shutil.copy(fx["vocal"], vocal)
    listed = runner.invoke(app, ["vocal", "presets"])
    assert "natural      retune 100 ms, humanize 100%, amount 90%" in listed.stdout
    assert "hard-tune    retune 0 ms, humanize 0%, amount 100%, world" in listed.stdout

    report = runner.invoke(app, ["vocal", "report", str(vocal), "--track", "Night Drive"])
    assert report.exit_code == 0, report.output
    assert "Scale: F minor (guessed from the sung notes, confidence" in report.stdout
    assert "8 notes in F minor, 75% of the time within ±20 cents" in report.stdout
    assert "3  0:02.1  0:02.9  C4    C4      +30    <" in report.stdout
    assert "1  0:00.2  0:01.0  F3    F3      +0" in report.stdout
    penta = runner.invoke(app, ["vocal", "report", str(vocal), "--scale", "minor pentatonic"])
    assert "out of key" in penta.stdout and "Phrases furthest out:" in penta.stdout

    options = ["--track", "Night Drive", "--engine", "world"]
    tuned = runner.invoke(app, ["vocal", "tune", str(vocal), *options, "--bypass", "6"])
    assert tuned.exit_code == 0, tuned.output
    assert "Tuned 1 of 8 notes with world; the largest move was 2" in tuned.stdout
    assert "Retune 100 ms, humanize 100%, amount 90%, scale F minor." in tuned.stdout
    assert "Within ±20 cents: 75% before, 88% after." in tuned.stdout
    (file,) = data_root.glob("projects/night-drive/vocal/*/tuned_*.wav")
    assert f"File: {file}" in tuned.stdout
    again = runner.invoke(app, ["vocal", "tune", str(vocal), *options])
    assert "(already made with these settings)" in again.stdout, "the bypass was remembered"

    hard = runner.invoke(
        app,
        ["vocal", "tune", str(vocal), *options, "--preset", "hard-tune", "--clear-edits",
         "--amount", "80", "--save-preset", "mine"],
    )  # fmt: skip
    assert hard.exit_code == 0, hard.output
    assert "Tuned 8 of 8 notes" in hard.stdout and "amount 80%" in hard.stdout
    assert (data_root / "presets" / "tuning" / "mine.toml").is_file()
    assert "mine " in runner.invoke(app, ["vocal", "presets"]).stdout

    for arguments, message in (
        (["vocal", "report", "nope"], "'nope' is neither an audio file nor a track"),
        (["vocal", "tune", str(vocal), "--key", "H minor"], "not a note name"),
        (["vocal", "tune", str(vocal), "--preset", "gone"], "no tuning preset named 'gone'"),
        (["vocal", "tune", str(vocal), *options, "--bypass", "40"], "no note number 40"),
        (["vocal", "report", "night-drive"], "has no stems yet"),
    ):
        failed = runner.invoke(app, arguments)
        assert failed.exit_code == 1 and message in failed.output, failed.output
    assert runner.invoke(app, ["vocal", "tune", str(vocal), "--set", "x=1"]).exit_code == 2
    assert "2 vocal reports" in runner.invoke(app, ["reindex"]).stdout, "one per track"


def test_vocal_mix_command(data_root: Path, tmp_path: Path, fx: dict[str, Path]) -> None:
    from masterbench import fixtures

    vocal, beat, _ = fixtures.vocal_over_song()
    vox = fixtures.write_wav(tmp_path / "Night Drive vox.wav", vocal)
    song = fixtures.write_wav(tmp_path / "Night Drive.wav", beat)
    listed = runner.invoke(app, ["vocal", "chains"])
    assert [line.split()[0] for line in listed.stdout.splitlines()] == [
        "gentle",
        "modern-rap",
        "aggressive",
    ]
    runner.invoke(app, ["ref", "add", str(fx["reference"]), "--genre", "hip-hop"])

    made = runner.invoke(
        app,
        ["vocal", "mix", str(vox), str(song), "--genre", "hip-hop", "--target", "-3", "--notes"],
        input="y\n",
    )
    assert made.exit_code == 0, made.output
    assert "Send these numbers to Claude?" in made.output, "asked once the mix is made"
    assert "target -3.0 LU (set by hand); the mix came out at -2.9 LU." in made.stdout
    assert "verse 1  0:06  0:20" in made.stdout and "hook 2" in made.stdout
    assert "Master: -14.0 LUFS, -1.0 dBTP" in made.stdout
    assert "AI notes were not made: No Anthropic API key was found" in made.stdout
    (master,) = data_root.glob("projects/night-drive/runs/*/master_24.wav")
    assert f"master: {master}" in made.stdout
    (folder,) = data_root.glob("projects/night-drive/vocal_mix/*/")
    assert {p.name for p in folder.iterdir()} == {
        f"vocal-mix-{folder.name}.wav",
        "lead_vocal.wav",
        "instrumental.wav",
        "vocal_mix.json",
    }

    for arguments, message in (
        (["vocal", "mix", str(vox), str(song), "--chain", "gone"], "no vocal chain named 'gone'"),
        (["vocal", "mix", "--from-stems", "night-drive"], "has no stems yet"),
    ):
        failed = runner.invoke(app, arguments)
        assert failed.exit_code == 1 and message in failed.output, failed.output
    assert runner.invoke(app, ["vocal", "mix", str(vox)]).exit_code == 2
    assert runner.invoke(app, ["vocal", "mix", str(vox), str(song), "--ride", "40"]).exit_code == 2


def test_ui_opens_the_app_and_classic_opens_the_old_one(
    data_root: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from masterbench.api import app as api_app
    from masterbench.api import frontend
    from masterbench.ui import app as old_app

    served: list[tuple] = []
    monkeypatch.setattr(frontend, "ready", lambda build=True: tmp_path / "dist")
    monkeypatch.setattr(
        api_app, "serve", lambda paths, settings, dist, port, browser: served.append((dist, port))
    )
    assert runner.invoke(app, ["ui", "--no-browser"]).exit_code == 0
    assert served == [(tmp_path / "dist", None)]

    def unbuilt(build: bool = True) -> Path:
        raise frontend.FrontendError("Node is needed to build the app's front end.")

    monkeypatch.setattr(frontend, "ready", unbuilt)
    failed = runner.invoke(app, ["ui", "--no-browser"])
    assert failed.exit_code == 1 and "Node is needed" in failed.output

    launched: list[int] = []
    monkeypatch.setattr(
        old_app, "launch", lambda paths, settings, port, browser: launched.append(port)
    )
    assert runner.invoke(app, ["ui", "--classic", "--no-browser"]).exit_code == 0
    assert launched == [7861], "the old UI takes the next port, so both can run"
    assert runner.invoke(app, ["app"]).exit_code != 0
