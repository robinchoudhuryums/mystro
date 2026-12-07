"""`masterbench doctor`: each piece is really tried, and bad news comes with what to do."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from conftest import Shared
from masterbench import config, db, doctor, index
from masterbench.api import frontend
from masterbench.cli import app
from masterbench.config import Paths, Settings
from masterbench.master import chain
from masterbench.notes import mix_notes
from masterbench.preview import streaming
from masterbench.stems import separate
from masterbench.vocal import engines

runner = CliRunner()
STATES = {"pass", "warning", "fail", "skipped"}
TEST_PLUGIN = Path("/usr/lib/vst3/ZamCompX2.vst3")


def one(name: str, paths: Paths) -> doctor.Row:
    (row,) = doctor.run(paths, Settings(), [name])
    return row


def hide(monkeypatch: pytest.MonkeyPatch, *tools: str) -> None:
    """Make these commands look as if they were not installed."""
    real = shutil.which
    monkeypatch.setattr(
        shutil, "which", lambda name, *a, **k: None if name in tools else real(name)
    )


def plugin(name: str) -> chain.PluginInfo:
    return chain.PluginInfo(Path(f"/plugins/{name}.vst3"), "VST3", (name,))


@pytest.fixture(scope="module")
def real(shared: Shared) -> list[doctor.Row]:
    """Every check, run once on this machine, with nothing stood in for."""
    rows = doctor.run(shared.paths, Settings())
    shared.keep()
    return rows


def test_every_piece_is_tried_and_ends_in_a_row(real: list[doctor.Row]) -> None:
    by_name = {row.name: row for row in real}
    assert list(by_name) == doctor.names()
    assert {row.state for row in real} <= STATES
    for row in real:
        assert row.found and row.label
        assert bool(row.fix) or row.state in {"pass", "skipped"}, f"{row.name} says what to do"
    for name in ("analysis", "formats", "world", "matchering", "data", "index", "watch"):
        assert by_name[name].state == "pass", by_name[name].found
    # The loop is F minor at 140 BPM; the row says what was heard, and that numba's routines
    # are compiled now (FO-53).
    assert "F minor, 140 BPM" in by_name["analysis"].found
    assert "compiled" in by_name["analysis"].found
    assert "233." in by_name["world"].found, "a semitone above 220 Hz"
    assert "schema version" in by_name["index"].found and "0 runs" in by_name["index"].found


def test_the_tools_installed_here_pass_by_doing_their_work(real: list[doctor.Row]) -> None:
    by_name = {row.name: row for row in real}
    if shutil.which("ffmpeg"):
        assert by_name["ffmpeg"].state == "pass" and "ffmpeg version" in by_name["ffmpeg"].found
        encoders = streaming.available_encoders()
        every = all(streaming.pick_encoder(codec, encoders) for codec in streaming.CODECS)
        assert (by_name["encoders"].state == "pass") == every
    if shutil.which("rubberband"):
        assert by_name["rubberband"].state == "pass"
        assert f"{engines.rubberband_latency(doctor.SR)} samples" in by_name["rubberband"].found


def test_an_analysis_that_hears_another_key_than_the_loops_fails(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = doctor.analyze_file

    def off_key(*args: Any) -> Any:
        report = real(*args)
        assert report.musical is not None
        return replace(report, musical=replace(report.musical, key="C major"))

    monkeypatch.setattr(doctor, "analyze_file", off_key)
    row = one("analysis", paths)
    assert row.state == "fail" and "C major, 140 BPM" in row.found
    assert "the loop is F minor at 140 BPM" in row.found and row.fix


@pytest.mark.parametrize(
    ("tool", "name", "fix"),
    [
        ("ffmpeg", "ffmpeg", "brew install ffmpeg-full"),
        ("rubberband", "rubberband", "brew install rubberband"),
    ],
)
def test_a_missing_tool_is_a_failing_row_that_says_how_to_install_it(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, tool: str, name: str, fix: str
) -> None:
    hide(monkeypatch, tool)
    row = one(name, paths)
    assert row.state == "fail" and "not installed" in row.found and fix in row.fix


def test_without_ffmpeg_the_encoders_are_skipped_not_failed_twice(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    hide(monkeypatch, "ffmpeg")
    row = one("encoders", paths)
    assert row.state == "skipped" and "ffmpeg is missing" in row.found


def test_a_missing_vorbis_encoder_is_one_failing_row_that_names_ffmpeg_full(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    had = streaming.available_encoders()
    monkeypatch.setattr(streaming, "available_encoders", lambda: had - {"libvorbis"})
    rows = doctor.run(paths, Settings(), ["ffmpeg", "encoders"])
    assert [row.state for row in rows] == ["pass", "fail"]
    assert "Ogg Vorbis" in rows[1].found and "libvorbis" in rows[1].found
    assert "AAC" not in rows[1].found, "the encoders that work are not blamed"
    assert "ffmpeg-full" in rows[1].fix


def test_an_encoder_that_is_listed_but_does_not_encode_fails(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        raise streaming.PreviewError("ffmpeg failed: Unknown encoder")

    monkeypatch.setattr(streaming, "round_trip", broken)
    row = one("encoders", paths)
    assert row.state == "fail" and "failed (ffmpeg failed: Unknown encoder)" in row.found


def test_a_rubber_band_older_than_three_fails(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(doctor, "_first_line", lambda command: "2.0.2")
    monkeypatch.setattr(engines, "rubberband_latency", lambda rate: 100)
    row = one("rubberband", paths)
    assert row.state == "fail" and "older than 3" in row.found
    assert row.fix == "brew upgrade rubberband"


def test_a_check_that_raises_is_a_failing_row_and_the_others_still_run(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    def raises(bench: doctor.Bench) -> doctor.Finding:
        raise RuntimeError("boom")

    def works(bench: doctor.Bench) -> doctor.Finding:
        assert bench.work.is_dir() and bench.paths == paths
        return doctor.Finding("pass", "fine")

    stand_ins = (doctor.Check("a", "First", raises), doctor.Check("b", "Second", works))
    monkeypatch.setattr(doctor, "CHECKS", stand_ins)
    stages: list[tuple[str, float]] = []
    rows = doctor.run(paths, Settings(), progress=lambda stage, part: stages.append((stage, part)))
    assert [(row.name, row.state) for row in rows] == [("a", "fail"), ("b", "pass")]
    assert "RuntimeError: boom" in rows[0].found and rows[0].fix
    assert stages == [("First", 0.0), ("Second", 0.5)]
    assert doctor.failed(rows) and not doctor.failed(rows[1:])


def test_checks_can_be_chosen_by_name_and_keep_their_order(paths: Paths) -> None:
    rows = doctor.run(paths, Settings(), ["index", "data"])
    assert [row.name for row in rows] == ["data", "index"]
    with pytest.raises(doctor.UnknownCheck, match="no check is called nothing; there are analysis"):
        doctor.run(paths, Settings(), ["data", "nothing"])


def test_a_data_folder_that_is_missing_unwritable_or_synced_is_said(
    tmp_path: Path, isolated_state: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = Paths(tmp_path / "nowhere")
    rows = doctor.run(missing, Settings(), ["data", "index"])
    assert [row.state for row in rows] == ["warning", "skipped"]
    assert "does not exist yet" in rows[0].found and "masterbench init" in rows[0].fix
    assert not missing.root.exists(), "the check makes nothing"

    synced = Paths(tmp_path / "Dropbox" / "MasterBench")
    synced.ensure()
    assert synced.synced
    rows = doctor.run(synced, Settings(), ["data", "index"])
    assert [row.state for row in rows] == ["pass", "pass"]
    assert "synced folder" in rows[0].found and str(isolated_state) in rows[0].found
    assert str(synced.db) in rows[1].found

    def refuse(*_: object, **__: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(tempfile, "TemporaryFile", refuse)
    row = one("data", synced)
    assert row.state == "fail" and "cannot be written to: Permission denied" in row.found
    assert "masterbench init --home" in row.fix


def test_an_index_from_newer_code_fails_with_what_to_do(paths: Paths) -> None:
    with index.open_index(paths) as conn:
        conn.execute("INSERT INTO schema_migrations (version, name) VALUES (99, '099_later.sql')")
        conn.commit()
    row = one("index", paths)
    assert row.state == "fail" and "doesn't know" in row.found
    assert "git pull" in row.fix and "masterbench reindex" in row.fix
    assert db.connect(paths.db).execute("SELECT count(*) FROM schema_migrations").fetchone()[0] > 1


@pytest.mark.parametrize(
    ("stale", "node", "state", "says"),
    [
        (False, True, "pass", "built and current"),
        (True, True, "warning", "masterbench ui builds it"),
        (False, False, "warning", "brew install node"),
        (True, False, "fail", "brew install node"),
    ],
)
def test_the_apps_page_needs_a_build_or_node_to_make_one(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, stale: bool, node: bool, state: str, says: str
) -> None:
    monkeypatch.setattr(frontend, "needs_build", lambda web: stale)
    monkeypatch.setattr(doctor, "_first_line", lambda command: "v22.0.0")
    if not node:
        hide(monkeypatch, "npm")
    row = one("frontend", paths)
    assert row.state == state and says in f"{row.found} {row.fix}"


def test_a_watched_folder_that_hears_nothing_fails(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Deaf:
        def schedule(self, *_: object, **__: object) -> None: ...
        def start(self) -> None: ...
        def stop(self) -> None: ...
        def join(self) -> None: ...

    monkeypatch.setattr(doctor, "Observer", Deaf)
    monkeypatch.setattr(doctor, "HEARD_WITHIN_S", 0.2)
    row = one("watch", paths)
    assert row.state == "fail" and "was not noticed in 0.2 s (Deaf)" in row.found
    assert "masterbench analyze FILE" in row.fix


def test_a_key_for_claude_is_looked_for_and_never_shown(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mix_notes, "_keychain_key", lambda: None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    row = one("claude", paths)
    assert row.state == "warning" and "no key" in row.found and "security add-generic" in row.fix
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret-value")
    row = one("claude", paths)
    assert row.state == "pass" and "ANTHROPIC_API_KEY environment variable" in row.found
    assert "sk-secret-value" not in json.dumps(row.to_dict())


@pytest.mark.parametrize(
    ("platform", "tools", "state", "says"),
    [
        ("linux", ("terminal-notifier", "osascript"), "skipped", "macOS only"),
        ("darwin", ("terminal-notifier", "osascript"), "pass", "opens the run"),
        ("darwin", ("osascript",), "warning", "brew install terminal-notifier"),
        ("darwin", (), "fail", "brew install terminal-notifier"),
    ],
)
def test_the_notification_tool_is_named(
    paths: Paths,
    monkeypatch: pytest.MonkeyPatch,
    platform: str,
    tools: tuple[str, ...],
    state: str,
    says: str,
) -> None:
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: name if name in tools else None)
    row = one("notifications", paths)
    assert row.state == state and says in f"{row.found} {row.fix}"


def test_stem_models_are_listed_when_downloaded_and_never_fetched(paths: Paths) -> None:
    row = one("stems", paths)
    assert row.state == "skipped" and str(separate.models_dir()) in row.found
    assert not separate.models_dir().exists(), "looking makes nothing"
    separate.models_dir().mkdir(parents=True)
    (separate.models_dir() / separate.MODELS["mdx-2"].filename).write_bytes(b"weights")
    row = one("stems", paths)
    assert row.state == "pass" and "downloaded: mdx-2 " in row.found


def test_no_plugins_is_skipped_and_names_the_folders_looked_in(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chain, "scan_plugins", lambda: [])
    row = one("plugins", paths)
    assert row.state == "skipped" and str(chain.plugin_dirs()[0]) in row.found


def test_a_plugin_is_hosted_on_a_main_thread_and_a_background_thread(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The child processes are stood in for: this process never hosts a plugin."""
    found = [plugin(name) for name in ("One", "Two", "Three", "Four")]
    monkeypatch.setattr(chain, "scan_plugins", lambda: found)
    asked: list[tuple[str, str]] = []

    def host(wrong: dict[tuple[str, str], str]):
        def stand_in(info: chain.PluginInfo, where: str) -> str | None:
            asked.append((info.path.stem, where))
            return wrong.get((info.path.stem, where))

        asked.clear()
        monkeypatch.setattr(doctor, "_host", stand_in)

    host({})
    row = one("plugins", paths)
    assert row.state == "pass" and "4 plugins found" in row.found and "One.vst3" in row.found
    assert asked == [("One", "main"), ("One", "thread")]

    host({("One", "thread"): "must be reloaded on the main thread"})
    row = one("plugins", paths)
    assert row.state == "fail" and "not on a background thread" in row.found
    assert "must be reloaded on the main thread" in row.found and "command line" in row.fix
    assert asked == [("One", "main"), ("One", "thread")]

    host({("One", "main"): "needs a licence"})
    row = one("plugins", paths)
    assert row.state == "pass" and "Two.vst3 processed audio" in row.found
    assert "One.vst3: needs a licence" in row.found, "the one passed over is named"
    assert asked == [("One", "main"), ("Two", "main"), ("Two", "thread")]

    host({(name, "main"): "no" for name in ("One", "Two", "Three", "Four")})
    row = one("plugins", paths)
    assert row.state == "fail" and "none of the first 3 could be hosted" in row.found
    assert asked == [("One", "main"), ("Two", "main"), ("Three", "main")], "three are enough"


def test_hosting_asks_a_process_of_its_own_and_reads_its_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands: list[list[str]] = []
    answer: list[subprocess.CompletedProcess[str] | Exception] = []

    def stand_in(command: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        assert options["timeout"] == doctor.HOST_TIMEOUT_S
        if isinstance(answer[0], Exception):
            raise answer[0]
        return answer[0]

    monkeypatch.setattr(subprocess, "run", stand_in)
    shell = chain.PluginInfo(Path("/plugins/Shell.vst3"), "VST3", ("First", "Second"))
    answer[:] = [subprocess.CompletedProcess([], 0, "", "a warning the plugin printed")]
    assert doctor._host(shell, "thread") is None
    assert commands[-1] == [
        sys.executable,
        "-m",
        "masterbench.doctor",
        "thread",
        "/plugins/Shell.vst3",
        "First",
    ]
    assert doctor._host(plugin("Solo"), "main") is None
    assert commands[-1][3:] == ["main", "/plugins/Solo.vst3", ""], "a lone plugin needs no name"
    answer[:] = [subprocess.CompletedProcess([], 1, "", "Traceback\ncould not load Solo.vst3")]
    assert doctor._host(plugin("Solo"), "main") == "could not load Solo.vst3"
    answer[:] = [subprocess.CompletedProcess([], -11, "", "")]
    assert doctor._host(plugin("Solo"), "main") == "its host ended with status -11"
    answer[:] = [subprocess.TimeoutExpired([], doctor.HOST_TIMEOUT_S)]
    assert doctor._host(plugin("Solo"), "main") == f"no answer in {doctor.HOST_TIMEOUT_S} s"


@pytest.mark.parametrize("where", ["main", "thread"])
def test_the_process_that_hosts_reports_what_went_wrong(tmp_path: Path, where: str) -> None:
    """The real child process, given a plugin that is not there: nothing is hosted."""
    missing = chain.PluginInfo(tmp_path / "Missing.vst3", "VST3", ())
    assert doctor._host(missing, where) == f"plugin not found: {missing.path}"  # type: ignore[arg-type]


@pytest.mark.skipif(not TEST_PLUGIN.exists(), reason="no test VST3 installed")
def test_a_real_plugin_is_hosted_in_processes_of_its_own() -> None:
    info = chain.PluginInfo(TEST_PLUGIN, "VST3", ())
    assert doctor._host(info, "main") is None
    assert doctor._host(info, "thread") is None


def test_the_command_prints_a_row_for_each_check_and_fails_when_one_does(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = runner.invoke(app, ["doctor", "--only", "data", "--only", "index"])
    assert done.exit_code == 0, done.output
    lines = done.output.splitlines()
    assert lines[0].startswith("pass     Data folder: ") and str(paths.root) in done.output
    assert lines[-1] == "2 checked: 2 passed, 0 with a warning, 0 failed, 0 skipped"

    as_json = runner.invoke(app, ["doctor", "--only", "index", "--json"])
    assert as_json.exit_code == 0
    (row,) = json.loads(as_json.output)
    assert (
        row["name"] == "index"
        and row["state"] == "pass"
        and set(row)
        == {
            "name",
            "label",
            "state",
            "found",
            "fix",
        }
    )

    hide(monkeypatch, "ffmpeg")
    failing = runner.invoke(app, ["doctor", "--only", "ffmpeg", "--only", "data"])
    assert failing.exit_code == 1
    assert "fail     ffmpeg: the ffmpeg command is not installed" in failing.output
    assert "to do: brew install ffmpeg-full" in failing.output
    assert failing.output.splitlines()[-1].startswith(
        "2 checked: 1 passed, 0 with a warning, 1 failed"
    )

    unknown = runner.invoke(app, ["doctor", "--only", "nothing"])
    assert unknown.exit_code == 1 and "no check is called nothing" in unknown.output


def test_the_command_names_a_settings_file_it_cannot_use(paths: Paths) -> None:
    paths.settings.write_text("default_genre = [", encoding="utf-8")
    done = runner.invoke(app, ["doctor", "--only", "data"])
    assert done.exit_code == 1 and str(paths.settings) in done.output
    assert "Traceback" not in done.output
    assert config.get_paths().root == paths.root
