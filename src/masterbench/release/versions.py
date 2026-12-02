"""Alternate versions: an instrumental and an a cappella that got the master's processing.

Mastering a stem on its own would process it differently from the full mix, and the parts
would no longer add up to the master. Here the processing is locked first, as one fixed
linear filter and gain, and then applied to each part.

- A curve-match run stored its EQ and gain, so they are applied exactly.
- A Matchering run (or any run with compression or saturation in its chains) is adaptive.
  Its overall effect is fitted as the linear filter that best turns the mix into the master,
  for mid and side separately, since Matchering treats them separately.

The check is that instrumental + a cappella, before limiting, comes out as the master.

The parts are the ones the run's mix was made of. For a bounce those are its stems. A
master of a rebalance gets the stems with that rebalance applied, and a master of a vocal
mix gets the vocal and the beat as the mix wrote them, not the files they started as.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
from scipy import signal

from masterbench import audio_io, projects
from masterbench.analysis import loudness
from masterbench.analysis.flags import Flag, Severity
from masterbench.config import Paths, Settings
from masterbench.master import chain, curve_match, limiter, presets
from masterbench.master.chain import ChainError
from masterbench.master.pipeline import RunResult
from masterbench.stems import rebalance as rebalancing
from masterbench.stems import separate, workflow
from masterbench.stems.separate import StemError, StemSet
from masterbench.vocal import mix_assistant

SUMMARY_FILE = "versions.json"
LINEAR_MODULES = frozenset({"highpass", "lowpass", "low_shelf", "high_shelf", "peak", "gain"})
_FIT_TAPS = 8192
# How far the parts' sum may sit from the master before the result is called into question.
GOOD_SUM_DB = -25.0
POOR_SUM_DB = -15.0

Process = Callable[[np.ndarray], np.ndarray]


class VersionError(RuntimeError):
    pass


@dataclass(frozen=True)
class Version:
    name: str
    file: str
    lufs_i: float
    true_peak_dbtp: float
    limiter_reduction_db: float


@dataclass(frozen=True)
class Parts:
    """The vocal and everything else, as they went into a run's mix."""

    source: str
    separated: bool
    sample_rate: int
    instrumental: np.ndarray
    acapella: np.ndarray


@dataclass(frozen=True)
class Versions:
    run_id: str
    stem_set: str
    separated: bool
    method: str
    sum_error_db: float
    stems_vs_mix_db: float
    versions: list[Version]
    flags: list[Flag]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Versions:
        return cls(
            **{
                **data,
                "versions": [Version(**v) for v in data["versions"]],
                "flags": [Flag(**f) for f in data["flags"]],
            }
        )


def versions_dir(run: RunResult) -> Path:
    return run.run_dir.parent.parent / "versions" / run.manifest.id


def error_db(estimate: np.ndarray, target: np.ndarray) -> float:
    """Power of the difference relative to the target, in dB. Lower is closer."""
    power = float(np.mean(target**2))
    if power <= 0:
        return 0.0
    return loudness.to_db(float(np.mean((estimate - target) ** 2)) / power, power=True)


def _mid_side(audio: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return (audio[:, 0] + audio[:, 1]) / 2, (audio[:, 0] - audio[:, 1]) / 2


def _fit(source: np.ndarray, target: np.ndarray, sample_rate: int) -> np.ndarray:
    """The FIR that best turns source into target in the least-squares sense."""
    _, auto = signal.welch(source, sample_rate, nperseg=_FIT_TAPS)
    _, cross = signal.csd(source, target, sample_rate, nperseg=_FIT_TAPS)
    if auto.max() <= 0:
        return np.zeros(_FIT_TAPS)
    response = np.fft.irfft(cross / (auto + 1e-6 * auto.max()), _FIT_TAPS)
    return np.roll(response, _FIT_TAPS // 2) * np.hanning(_FIT_TAPS)


def _filter(audio: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    delay = len(kernel) // 2
    return signal.fftconvolve(audio, kernel, mode="full")[delay : delay + len(audio)]


def fitted_process(mix: np.ndarray, master: np.ndarray, sample_rate: int) -> Process:
    """A fixed mid/side filter pair that reproduces what turned the mix into the master."""
    mix_mid, mix_side = _mid_side(mix)
    master_mid, master_side = _mid_side(master)
    for_mid = _fit(mix_mid, master_mid, sample_rate)
    for_side = _fit(mix_side, master_side, sample_rate)

    def process(audio: np.ndarray) -> np.ndarray:
        mid, side = _mid_side(audio)
        mid, side = _filter(mid, for_mid), _filter(side, for_side)
        return np.column_stack([mid + side, mid - side])

    return process


def _stored_chain(data: dict[str, Any] | None) -> chain.ChainPreset | None:
    return presets.from_dict(data, data.get("name", "chain")) if data else None


def _is_linear(preset: chain.ChainPreset | None) -> bool:
    return preset is None or all(m.type in LINEAR_MODULES for m in preset.modules)


def locked_process(
    run: RunResult, mix: np.ndarray, master: np.ndarray, sample_rate: int
) -> tuple[Process, str]:
    """The run's processing as a fixed linear operation, and how it was obtained."""
    used = run.manifest.settings
    pre, post = _stored_chain(used.get("pre_chain")), _stored_chain(used.get("post_chain"))
    if used.get("mode") == "curve" and "match_eq" in used and _is_linear(pre) and _is_linear(post):
        eq = curve_match.MatchEQ(**used["match_eq"])
        gain = 10 ** (run.manifest.stats["gain_db"] / 20)

        def exact(audio: np.ndarray) -> np.ndarray:
            if pre is not None:
                audio = chain.run(pre, audio, sample_rate)
            audio = curve_match.apply(audio, sample_rate, eq)
            if post is not None:
                audio = chain.run(post, audio, sample_rate)
            return audio * gain

        return exact, "exact"
    return fitted_process(mix, master, sample_rate), "fitted"


def _stereo(audio: np.ndarray) -> np.ndarray:
    return audio if audio.shape[1] == 2 else np.repeat(audio[:, :1], 2, axis=1)


NEEDS_A_VOCAL = (
    "alternate versions need stems with a vocal and at least one other part: import the "
    "track's stems from Logic, or separate it first"
)


def _usable(stem_set: StemSet) -> bool:
    return 0 < len(stem_set.by_role("vocals")) < len(stem_set.stems)


def own_parts(run: RunResult) -> str | None:
    """What a run's mix was built from, when this project built it: a rebalance or a vocal
    mix. Its versions can then only come from those parts, whatever other stems exist."""
    kind = (run.manifest.settings.get("made_from") or {}).get("kind")
    return kind if kind in (rebalancing.KIND, "vocal_mix") else None


def usable_sets(run: RunResult) -> list[StemSet]:
    """Stem sets a run's versions can be made from, the one used by default first."""
    if own_parts(run) is not None:
        return []
    usable = [s for s in workflow.sets_for_run(run) if _usable(s)]
    best = workflow.preferred(usable)
    return [] if best is None else [best, *(s for s in reversed(usable) if s is not best)]


def _pick_set(run: RunResult, name: str | None) -> StemSet:
    usable = usable_sets(run)
    if name is not None:
        usable = [s for s in usable if s.name == name]
    if not usable:
        raise VersionError(NEEDS_A_VOCAL)
    return usable[0]


def _split(stem_set: StemSet, stems: dict[str, np.ndarray]) -> Parts:
    vocals = stem_set.by_role("vocals")
    return Parts(
        source=stem_set.name,
        separated=stem_set.separated,
        sample_rate=stem_set.sample_rate,
        instrumental=np.sum([a for name, a in stems.items() if name not in vocals], axis=0),
        acapella=np.sum([stems[name] for name in vocals], axis=0),
    )


def _rebalanced_parts(run: RunResult, paths: Paths, made: dict[str, Any]) -> Parts:
    """The stems as a rebalance sent them into the mix: its gains, chains and trim applied."""
    sets = separate.list_sets(run.run_dir.parent.parent)
    stem_set = next((s for s in sets if s.name == made["stem_set"]), None)
    if stem_set is None:
        raise VersionError(
            f"this master was made from a rebalance of the stem set '{made['stem_set']}', "
            "which is no longer with the track: bring those stems in again"
        )
    if not _usable(stem_set):
        raise VersionError(NEEDS_A_VOCAL)
    try:
        stems = rebalancing.processed(stem_set, made["gains_db"], paths, made["chains"])
    except (StemError, ChainError) as exc:
        raise VersionError(f"the rebalance behind this master cannot be repeated: {exc}") from exc
    trim = 10 ** (made["trim_db"] / 20)
    return _split(stem_set, {name: audio * trim for name, audio in stems.items()})


def _vocal_mix_parts(run: RunResult, made: dict[str, Any]) -> Parts:
    """The vocal and the beat as the vocal mix wrote them: processed, carved and trimmed."""
    found = mix_assistant.stored_mix(run.run_dir.parent.parent, made["id"])
    wanted = ["lead_vocal", "instrumental", *(["adlibs"] if made.get("adlibs") else [])]
    if found is None or any(name not in found.files for name in wanted):
        raise VersionError(
            "this master was made from a vocal mix whose files are no longer with the track: "
            "run the vocal mix again"
        )
    loaded = {name: audio_io.load(found.path(name)) for name in wanted}
    vocal = sum((audio for name, (audio, _) in loaded.items() if name != "instrumental"))
    return Parts(
        source=f"vocal-mix-{found.id}",
        separated=bool(made.get("result", {}).get("separated_stems")),
        sample_rate=loaded["instrumental"][1].sample_rate,
        instrumental=loaded["instrumental"][0],
        acapella=np.asarray(vocal),
    )


def parts_of(run: RunResult, paths: Paths, stem_set_name: str | None = None) -> Parts:
    """The two parts of a run's mix, from wherever that mix came."""
    made = run.manifest.settings.get("made_from") or {}
    kind = own_parts(run)
    if kind is not None and stem_set_name not in (None, made.get("stem_set")):
        raise VersionError(
            "this master's mix was built from its own parts, so its versions cannot come "
            f"from the stem set '{stem_set_name}'"
        )
    if kind == "vocal_mix":
        return _vocal_mix_parts(run, made)
    if kind == rebalancing.KIND:
        return _rebalanced_parts(run, paths, made)
    stem_set = _pick_set(run, stem_set_name)
    return _split(stem_set, {name: stem_set.load(name) for name in stem_set.stems})


def make(
    run: RunResult, paths: Paths, settings: Settings, stem_set_name: str | None = None
) -> Versions:
    """Write instrumental_24.wav and acapella_24.wav for a master run."""
    if "master_24" not in run.manifest.outputs:
        raise VersionError(
            "alternate versions are made from a master; this run only has an analysis"
        )
    parts = parts_of(run, paths, stem_set_name)
    mix, info = audio_io.load(run.mix_path)
    master, _ = audio_io.load(run.output("master_24"))
    mix = _stereo(mix)
    instrumental, acapella = parts.instrumental, parts.acapella
    if len(instrumental) != len(mix) or parts.sample_rate != info.sample_rate:
        raise VersionError(
            f"the stems ({len(instrumental)} frames at {parts.sample_rate} Hz) do not line up "
            f"with this run's mix ({len(mix)} frames at {info.sample_rate} Hz)"
        )

    process, method = locked_process(run, mix, master, info.sample_rate)
    made = {"instrumental": process(instrumental), "acapella": process(acapella)}
    sum_error = error_db(made["instrumental"] + made["acapella"], master)
    stems_error = error_db(instrumental + acapella, mix)

    ceiling = run.manifest.settings.get("ceiling_dbtp", settings.targets.true_peak_dbtp)
    out_dir = versions_dir(run)
    written = []
    for name, audio in made.items():
        limited = limiter.true_peak_limit(audio, info.sample_rate, ceiling)
        file = audio_io.save_wav(out_dir / f"{name}_24.wav", limited.audio, info.sample_rate, 24)
        measured = loudness.measure(limited.audio, info.sample_rate)
        written.append(
            Version(
                name=name,
                file=file.name,
                lufs_i=round(measured.lufs_i, 2),
                true_peak_dbtp=round(measured.true_peak_dbtp, 2),
                limiter_reduction_db=round(limited.max_reduction_db, 2),
            )
        )
    flags = _flags(parts.separated, method, sum_error, stems_error)
    result = Versions(
        run_id=run.manifest.id,
        stem_set=parts.source,
        separated=parts.separated,
        method=method,
        sum_error_db=round(sum_error, 1),
        stems_vs_mix_db=round(stems_error, 1),
        versions=written,
        flags=flags,
    )
    projects.write_json(out_dir / SUMMARY_FILE, asdict(result))
    return result


def _grade(error_db: float) -> Severity | None:
    """How far a sum may be from what it should add up to: fine, a warning, or a problem."""
    if error_db > POOR_SUM_DB:
        return "problem"
    return "warn" if error_db > GOOD_SUM_DB else None


def _flags(separated: bool, method: str, sum_error: float, stems_error: float) -> list[Flag]:
    flags = []
    if separated:
        message = (
            "Made from stems a model separated, not from Logic. Expect bleed and artifacts: "
            "fine for a reference or a rough, not for release."
        )
        flags.append(Flag("separated_stems", "warn", message))
    stems_grade, sum_grade = _grade(stems_error), _grade(sum_error)
    if stems_grade is not None:
        message = (
            f"The stems only add up to within {stems_error:.0f} dB of the mix this master was "
            "made from. Something on the mix bus, or a part, is missing from the stems."
        )
        flags.append(Flag("stems_differ_from_mix", stems_grade, message, round(stems_error, 1)))
    if sum_grade == "problem":
        cause = (
            "The stems do not add up to the mix, so the versions cannot add up to its master."
            if stems_grade is not None
            else "The master's processing is too far from one fixed filter to be reproduced "
            "on the parts."
        )
        message = (
            f"Instrumental plus a cappella is only within {sum_error:.0f} dB of the master. {cause}"
        )
        flags.append(Flag("versions_do_not_sum", "problem", message, round(sum_error, 1)))
    elif sum_grade == "warn":
        message = (
            f"Instrumental plus a cappella is within {sum_error:.0f} dB of the master: close, "
            "with small differences where the processing reacted to the full mix."
        )
        flags.append(Flag("versions_sum_loosely", "warn", message, round(sum_error, 1)))
    if method == "fitted":
        message = (
            "This run's processing adapts to the audio, so it was fitted as one fixed filter. "
            "A curve-match master is reproduced exactly instead."
        )
        flags.append(Flag("fitted_processing", "info", message))
    return flags


def load(run: RunResult) -> Versions | None:
    summary = versions_dir(run) / SUMMARY_FILE
    if not summary.exists():
        return None
    found = Versions.from_dict(json.loads(summary.read_text(encoding="utf-8")))
    return found if all((versions_dir(run) / v.file).exists() for v in found.versions) else None
