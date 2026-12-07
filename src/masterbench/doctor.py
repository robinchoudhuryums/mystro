"""`masterbench doctor`: does each piece this tool leans on work on this machine?

Every check uses the real piece on generated audio, the way the engine does, and ends in
one row: what was found, and what to do when that is not good news. A check never stops the
others: one that raises becomes a failing row.

- fail: something the tool does will not work here.
- warning: it works, with a lesser result, or something optional is not set up.
- skipped: there was nothing to check.

Nothing is downloaded, nothing is sent, and no notification is shown.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from functools import cached_property
from pathlib import Path
from typing import Literal

import numpy as np
import soundfile as sf
from watchdog.observers import Observer

from masterbench import audio_io, db, fixtures, index, watch
from masterbench.analysis.report import analyze_file
from masterbench.api import frontend
from masterbench.config import Paths, Settings
from masterbench.master import chain, matchering_engine
from masterbench.notes import mix_notes
from masterbench.preview import streaming
from masterbench.stems import separate
from masterbench.vocal import engines, pitch_track

State = Literal["pass", "warning", "fail", "skipped"]
Progress = Callable[[str, float], None]

SR = fixtures.SR
HOST_TIMEOUT_S = 90
HEARD_WITHIN_S = 5.0
PLUGINS_TO_TRY = 3
FORMATS = (
    ("24-bit WAV", "wav", "PCM_24"),
    ("float WAV", "wav", "FLOAT"),
    ("AIFF", "aiff", "PCM_24"),
    ("FLAC", "flac", "PCM_24"),
)
# One step of 24-bit audio, with room for rounding.
EXACT = 2.0**-22
RETRY = "Run `uv sync` and this check again; if it stays, the fault is in the tool or its install."


class UnknownCheck(ValueError):
    """A name given to `only` that no check has."""


@dataclass(frozen=True)
class Finding:
    state: State
    found: str
    fix: str = ""


@dataclass(frozen=True)
class Row:
    name: str
    label: str
    state: State
    found: str
    fix: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass
class Bench:
    """What the checks share: the data folder, the settings, and a folder to work in."""

    paths: Paths
    settings: Settings
    work: Path

    @cached_property
    def loop(self) -> Path:
        audio, _ = fixtures.drum_808_loop()
        return fixtures.write_wav(self.work / "loop.wav", audio)

    @cached_property
    def second(self) -> Path:
        audio, _ = fixtures.drum_808_loop()
        return fixtures.write_wav(self.work / "second.wav", audio[:SR])


@dataclass(frozen=True)
class Check:
    name: str
    label: str
    run: Callable[[Bench], Finding]


def _ok(found: str) -> Finding:
    return Finding("pass", found)


def _warn(found: str, fix: str) -> Finding:
    return Finding("warning", found, fix)


def _bad(found: str, fix: str) -> Finding:
    return Finding("fail", found, fix)


def _skip(found: str, fix: str = "") -> Finding:
    return Finding("skipped", found, fix)


def _first_line(command: list[str]) -> str:
    """The first line a tool prints about itself, wherever it prints it."""
    done = subprocess.run(command, capture_output=True, text=True, check=True)
    return ((done.stdout or done.stderr).strip().splitlines() or [""])[0]


def _analysis(bench: Bench) -> Finding:
    _, truth = fixtures.drum_808_loop()
    report = analyze_file(bench.loop, "mix", bench.settings)
    loudness, musical = report.loudness, report.musical
    measured = (
        f"a test loop measured {loudness.lufs_i:.1f} LUFS, {loudness.true_peak_dbtp:.1f} dBTP"
    )
    if musical is None or musical.key != truth.key or abs(musical.tempo_bpm - truth.tempo_bpm) > 1:
        heard = "nothing" if musical is None else f"{musical.key}, {musical.tempo_bpm:.0f} BPM"
        return _bad(
            f"{measured}, but its key and tempo came out as {heard}; the loop is "
            f"{truth.key} at {truth.tempo_bpm:.0f} BPM",
            RETRY,
        )
    return _ok(
        f"{measured}, {musical.key}, {musical.tempo_bpm:.0f} BPM. The routines a first "
        "analysis compiles are now compiled, so two analyses can start together"
    )


def _ffmpeg(bench: Bench) -> Finding:
    install = "brew install ffmpeg-full && brew link ffmpeg-full"
    if shutil.which("ffmpeg") is None:
        return _bad("the ffmpeg command is not installed", install)
    try:
        about = _first_line(["ffmpeg", "-hide_banner", "-version"])
    except (OSError, subprocess.CalledProcessError) as exc:
        return _bad(f"ffmpeg is installed but does not run: {exc}", install)
    return _ok(about.split(" Copyright")[0])


def _encoders(bench: Bench) -> Finding:
    if shutil.which("ffmpeg") is None:
        return _skip("ffmpeg is missing, so nothing can be encoded")
    encoders = streaming.available_encoders()
    worked, wrong = [], []
    for codec in streaming.CODECS:
        encoder = streaming.pick_encoder(codec, encoders)
        if encoder is None:
            wrong.append(f"{codec.label}: this ffmpeg has no {' or '.join(codec.encoders)}")
            continue
        try:
            streaming.round_trip(bench.second, codec, encoder, bench.work)
        except (streaming.PreviewError, audio_io.AudioError) as exc:
            wrong.append(f"{codec.label}: {encoder} failed ({exc})")
        else:
            worked.append(f"{codec.name} with {encoder}")
    if wrong:
        return _bad(
            "; ".join(wrong),
            "brew install ffmpeg-full && brew link ffmpeg-full (Homebrew's plain ffmpeg has "
            "no Vorbis encoder; if it is installed, `brew unlink ffmpeg` first)",
        )
    return _ok(f"{', '.join(worked)}: each encoded a second of audio and decoded it again")


def _rubberband(bench: Bench) -> Finding:
    install = "brew install rubberband (the WORLD engine tunes without it)"
    try:
        command = engines.rubberband_path()
    except engines.EngineError:
        return _bad("the rubberband command is not installed", install)
    try:
        version = _first_line([command, "--version"])
        latency = engines.rubberband_latency(SR)
    except (OSError, subprocess.CalledProcessError, engines.EngineError) as exc:
        return _bad(f"rubberband is installed but did not do its work: {exc}", install)
    if not version.split(".")[0].isdigit() or int(version.split(".")[0]) < 3:
        return _bad(
            f"rubberband {version} is older than 3, and tuning uses its R3 engine",
            "brew upgrade rubberband",
        )
    return _ok(
        f"version {version}; a pitch change lands {latency} samples early at "
        f"{SR / 1000:g} kHz, measured just now and allowed for"
    )


def _formats(bench: Bench) -> Finding:
    audio = fixtures.pink_noise(1.0)
    read, wrong = [], []
    for place, (label, extension, subtype) in enumerate(FORMATS):
        path = bench.work / f"format-{place}.{extension}"
        try:
            sf.write(path, audio, SR, subtype=subtype)
            back, info = audio_io.load(path)
        except (sf.LibsndfileError, audio_io.AudioError) as exc:
            wrong.append(f"{label}: {exc}")
            continue
        if info.sample_rate != SR or back.shape != audio.shape:
            wrong.append(f"{label}: came back with another length or rate")
        elif float(np.max(np.abs(back - audio))) > EXACT:
            wrong.append(f"{label}: came back with other samples")
        else:
            read.append(label)
    if wrong:
        return _bad("; ".join(wrong), "brew install libsndfile, then `uv sync`")
    return _ok(
        f"{', '.join(read)} written and read back to the sample "
        f"(libsndfile {sf.__libsndfile_version__})"
    )


def _harmonic_tone(hz: float, seconds: float = 1.0) -> np.ndarray:
    t = np.arange(int(seconds * SR)) / SR
    return 0.3 * np.sum([np.sin(2 * np.pi * hz * k * t) / k for k in range(1, 9)], axis=0)


def _sung_hz(audio: np.ndarray) -> float:
    f0 = pitch_track.track(audio, SR).f0_hz
    voiced = f0[f0 > 0]
    return float(np.median(voiced)) if len(voiced) else 0.0


def _world(bench: Bench) -> Finding:
    """Track a tone, move it a semitone with the vocoder, and track it again."""
    pyworld = pitch_track.world()
    sung, step = 220.0, 2.0 ** (1 / 12)
    tone = _harmonic_tone(sung)
    heard = _sung_hz(tone)
    f0, times = pyworld.harvest(tone, SR, frame_period=pitch_track.FRAME_MS)
    envelope = pyworld.cheaptrick(tone, f0, times, SR)
    aperiodicity = pyworld.d4c(tone, f0, times, SR)
    moved = pyworld.synthesize(f0 * step, envelope, aperiodicity, SR, pitch_track.FRAME_MS)
    after = _sung_hz(moved)
    if abs(heard - sung) > 2 or abs(after - sung * step) > 3:
        return _bad(
            f"a {sung:.0f} Hz tone was tracked at {heard:.1f} Hz and, moved up a semitone, "
            f"at {after:.1f} Hz (it should be {sung * step:.1f})",
            RETRY,
        )
    return _ok(
        f"a {sung:.0f} Hz tone tracked at {heard:.1f} Hz and resynthesized a semitone up "
        f"at {after:.1f} Hz"
    )


def _matchering(bench: Bench) -> Finding:
    reference = fixtures.write_wav(bench.work / "reference.wav", fixtures.reference_master())
    try:
        matched = matchering_engine.match(bench.loop, reference, SR)
    except matchering_engine.MasteringError as exc:
        return _bad(str(exc), RETRY)
    frames = sf.info(bench.loop).frames
    if matched.shape != (frames, 2) or not np.all(np.isfinite(matched)):
        return _bad("the matched audio has another length than the mix, or is not audio", RETRY)
    peak = 20 * np.log10(float(np.max(np.abs(matched))))
    return _ok(
        f"a test loop was matched to a louder reference; it peaks at {peak:+.1f} dBFS "
        "before this tool's own limiter"
    )


def _data(bench: Bench) -> Finding:
    root = bench.paths.root
    if not root.is_dir():
        return _warn(
            f"{root} does not exist yet",
            "masterbench init (with --icloud to keep it in iCloud Drive)",
        )
    try:
        with tempfile.TemporaryFile(dir=root):
            pass
    except OSError as exc:
        return _bad(
            f"{root} cannot be written to: {exc.strerror or exc}",
            "Give yourself write access to it, or choose another: masterbench init --home FOLDER",
        )
    if bench.paths.synced:
        return _ok(
            f"{root} can be written to. It is in a synced folder, so the index is kept on "
            f"this machine only, at {bench.paths.db}"
        )
    return _ok(f"{root} can be written to")


def _index(bench: Bench) -> Finding:
    if not bench.paths.root.is_dir():
        return _skip("there is no data folder yet")
    try:
        with index.open_index(bench.paths) as conn:
            version = conn.execute("SELECT count(*) FROM schema_migrations").fetchone()[0]
            runs = conn.execute("SELECT count(*) FROM runs").fetchone()[0]
    except db.MigrationError as exc:
        return _bad(
            f"{bench.paths.db}: {exc}",
            "A database from a newer version needs the newer code (git pull, uv sync); "
            "otherwise delete the file and run `masterbench reindex`, which rebuilds it",
        )
    return _ok(f"{bench.paths.db} opens at schema version {version}, with {runs} runs")


def _frontend(bench: Bench) -> Finding:
    try:
        web = frontend.web_dir()
    except frontend.FrontendError as exc:
        return _bad(str(exc), "Use this tool from a checkout of its repository.")
    node = shutil.which("npm") is not None
    if frontend.needs_build(web):
        if not node:
            return _bad(
                "the app's page is not built, and Node, which builds it, is not installed",
                "brew install node",
            )
        return _warn(
            "the app's page is not built yet, or is older than its sources",
            "masterbench ui builds it when it starts (the first build needs the network)",
        )
    if not node:
        return _warn(
            "the app's page is built, but Node is not installed, so an update cannot rebuild it",
            "brew install node",
        )
    return _ok(f"the app's page is built and current (Node {_first_line(['node', '--version'])})")


def _watch(bench: Bench) -> Finding:
    """Write a file into a watched folder and wait for the watch folder's handler to hear it."""
    inbox = bench.work / "inbox"
    inbox.mkdir()
    heard: list[Path] = []
    observer = Observer()
    observer.schedule(watch.Handler(heard.append), str(inbox), recursive=True)
    observer.start()
    try:
        shutil.copy(bench.second, inbox / "bounce.wav")
        deadline = time.monotonic() + HEARD_WITHIN_S
        while not heard and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        observer.stop()
        observer.join()
    how = type(observer).__name__
    if not heard:
        return _bad(
            f"a file written into a watched folder was not noticed in {HEARD_WITHIN_S:g} s ({how})",
            "The watch folder will not see new bounces here: analyze them with "
            "`masterbench analyze FILE` or from the app. " + RETRY,
        )
    return _ok(f"a file written into a watched folder was noticed ({how})")


def _claude(bench: Bench) -> Finding:
    source = mix_notes.key_status()
    if source.startswith("none found"):
        return _warn(
            "no key in ANTHROPIC_API_KEY or the Keychain; an `ant auth login` profile, if "
            "there is one, is used instead. Nothing was sent to find out",
            "Only the notes and trend summaries need one: "
            "security add-generic-password -s masterbench-anthropic -a anthropic -w",
        )
    return _ok(f"a key is found in the {source}; nothing was sent")


def _notifications(bench: Bench) -> Finding:
    if sys.platform != "darwin":
        return _skip("notifications are shown on macOS only")
    if shutil.which("terminal-notifier"):
        return _ok("terminal-notifier is installed: a click on a notification opens the run")
    if shutil.which("osascript"):
        return _warn(
            "notifications are shown through osascript, and a click on one opens nothing",
            "brew install terminal-notifier",
        )
    return _bad(
        "neither terminal-notifier nor osascript was found", "brew install terminal-notifier"
    )


def _stems(bench: Bench) -> Finding:
    folder = separate.models_dir()
    have = [model.key for model in separate.MODELS.values() if (folder / model.filename).is_file()]
    if not have:
        return _skip(
            f"no separation model is downloaded yet; the first separation fetches the one "
            f"it uses into {folder}"
        )
    return _ok(f"downloaded: {', '.join(have)} (in {folder})")


def _plugin_name(info: chain.PluginInfo) -> str | None:
    """The name to ask for inside a bundle that holds several plugins."""
    return info.names[0] if len(info.names) > 1 else None


def _host(info: chain.PluginInfo, where: Literal["main", "thread"]) -> str | None:
    """Host one plugin in a process of its own and say what went wrong, if anything did.

    A process that has hosted on a background thread can no longer host on its main thread,
    and a plugin can take its host down with it, so neither happens in this process.
    """
    name = _plugin_name(info)
    command = [sys.executable, "-m", "masterbench.doctor", where, str(info.path), name or ""]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=HOST_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return f"no answer in {HOST_TIMEOUT_S} s"
    if done.returncode == 0:
        return None
    said = (done.stderr.strip() or done.stdout.strip()).splitlines()
    return said[-1] if said else f"its host ended with status {done.returncode}"


def _plugins(bench: Bench) -> Finding:
    found = chain.scan_plugins()
    if not found:
        folders = ", ".join(str(folder) for folder in chain.plugin_dirs())
        return _skip(f"no VST3 or AU plugin in {folders}")
    count = f"{len(found)} plugin{'s' if len(found) != 1 else ''} found"
    refused = []
    for info in found[:PLUGINS_TO_TRY]:
        wrong = _host(info, "main")
        if wrong is not None:
            refused.append(f"{info.path.name}: {wrong}")
            continue
        wrong = _host(info, "thread")
        if wrong is not None:
            return _bad(
                f"{count}. {info.path.name} runs on a main thread but not on a background "
                f"thread, which is where the app hosts plugins: {wrong}",
                "Run a chain that has a plugin from the command line (masterbench master "
                "FILE --post NAME), which hosts on the main thread.",
            )
        passed_over = f" ({'; '.join(refused)})" if refused else ""
        return _ok(
            f"{count}. {info.path.name} processed audio on a main thread and on a "
            f"background thread, each in a process of its own{passed_over}"
        )
    return _bad(
        f"{count}, and none of the first {len(refused)} could be hosted. {'; '.join(refused)}",
        "See that one opens in Logic; `masterbench plugins` lists them, and a chain preset "
        "names the one it uses, so others may still work.",
    )


CHECKS: tuple[Check, ...] = (
    Check("analysis", "Analysis", _analysis),
    Check("ffmpeg", "ffmpeg", _ffmpeg),
    Check("encoders", "Encoders for the previews", _encoders),
    Check("rubberband", "Rubber Band", _rubberband),
    Check("formats", "Audio files", _formats),
    Check("world", "WORLD vocoder", _world),
    Check("matchering", "Matchering", _matchering),
    Check("data", "Data folder", _data),
    Check("index", "Index", _index),
    Check("frontend", "The app's page", _frontend),
    Check("watch", "Watch folder", _watch),
    Check("claude", "Key for Claude", _claude),
    Check("notifications", "Notifications", _notifications),
    Check("stems", "Stem models", _stems),
    Check("plugins", "Plugins", _plugins),
)


def names() -> list[str]:
    return [check.name for check in CHECKS]


def _chosen(only: Iterable[str] | None) -> list[Check]:
    wanted = list(only or ())
    unknown = sorted(set(wanted) - set(names()))
    if unknown:
        raise UnknownCheck(
            f"no check is called {', '.join(unknown)}; there are {', '.join(names())}"
        )
    return [check for check in CHECKS if not wanted or check.name in wanted]


def _row(check: Check, bench: Bench) -> Row:
    try:
        finding = check.run(bench)
    except Exception as exc:  # a check ends in a row, whatever the piece under it does
        finding = _bad(f"the check could not finish: {type(exc).__name__}: {exc}", RETRY)
    return Row(check.name, check.label, finding.state, finding.found, finding.fix)


def run(
    paths: Paths,
    settings: Settings,
    only: Iterable[str] | None = None,
    progress: Progress | None = None,
) -> list[Row]:
    """Run the checks in order, all of them or the ones named, and return a row for each."""
    checks = _chosen(only)
    rows = []
    with tempfile.TemporaryDirectory(prefix="masterbench-doctor-") as folder:
        bench = Bench(paths, settings, Path(folder))
        for place, check in enumerate(checks):
            if progress is not None:
                progress(check.label, place / len(checks))
            rows.append(_row(check, bench))
    return rows


def failed(rows: Iterable[Row]) -> bool:
    return any(row.state == "fail" for row in rows)


def _host_here(where: str, path: str, name: str) -> None:
    """Run half a second of noise through one plugin, on this thread or on another."""
    params = {"path": path, **({"plugin_name": name} if name else {})}
    preset = chain.ChainPreset("doctor", modules=(chain.Module("plugin", params),))
    audio = fixtures.pink_noise(0.5)
    raised: list[BaseException] = []

    def work() -> None:
        try:
            chain.run(preset, audio, SR)
        except BaseException as exc:  # carried back to the thread that asked
            raised.append(exc)

    if where == "thread":
        thread = threading.Thread(target=work)
        thread.start()
        thread.join()
    else:
        work()
    if raised:
        raise SystemExit(str(raised[0]))


if __name__ == "__main__":
    _host_here(*sys.argv[1:4])
