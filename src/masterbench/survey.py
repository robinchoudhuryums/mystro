"""Measure a folder of songs and count what the warnings say about it (R7 in ROADMAP.md).

Every threshold behind a warning was tuned on generated audio. A survey says how often each
warning fires on real songs and where their own figures lie against the threshold, so that
a threshold can be kept or moved for a reason. Each file is measured as an analysis would
measure it, and nothing is stored in the data folder: no project, no run, no copy.

What comes out is numbers. With `anonymous` the titles are replaced by numbers too, for a
file that is to be shown to someone else.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from importlib import metadata
from pathlib import Path
from typing import Any, Literal

import numpy as np

from masterbench import audio_io, projects
from masterbench.analysis.flags import Flag
from masterbench.analysis.report import AnalysisReport
from masterbench.config import Paths, Settings
from masterbench.master import pipeline
from masterbench.references import target_curve

Progress = Callable[[str, float], object]
SHARES = (10, 50, 90)


@dataclass(frozen=True)
class Figure:
    """One figure a threshold is held against, read from a mix's report."""

    threshold: str
    label: str
    raised: Literal["above", "below"]
    read: Callable[[AnalysisReport], float | None]


def _widest_band(report: AnalysisReport) -> float | None:
    deltas = report.band_deltas
    return max(abs(delta) for delta in deltas.values()) if deltas else None


# The thresholds whose figure every report carries. The others (sibilance, resonance,
# harshness, vocal jumps, the bass's tuning, the edges of the file) are judged moment by
# moment or note by note, so a survey has their warnings' own values and how often they fire.
FIGURES: tuple[Figure, ...] = (
    Figure(
        "already_mastered_lufs", "Integrated loudness, LUFS", "above", lambda r: r.loudness.lufs_i
    ),
    Figure("near_full_scale_dbtp", "True peak, dBTP", "above", lambda r: r.loudness.true_peak_dbtp),
    Figure("low_crest_db", "Crest factor, dB", "below", lambda r: r.loudness.crest_db),
    Figure(
        "low_correlation",
        "Stereo correlation",
        "below",
        lambda r: r.stereo.correlation if r.stereo else None,
    ),
    Figure(
        "phase_correlation",
        "Stereo correlation",
        "below",
        lambda r: r.stereo.correlation if r.stereo else None,
    ),
    Figure(
        "low_end_mono_corr",
        "Correlation of the low end",
        "below",
        lambda r: r.stereo.low_mono_corr if r.stereo else None,
    ),
    Figure(
        "band_delta_db", "Largest band difference from the reference, dB", "above", _widest_band
    ),
    Figure(
        "min_hook_contrast_lu",
        "Hook over verse, LU",
        "below",
        lambda r: r.sections.contrast_lu if r.sections else None,
    ),
    Figure(
        "bass_harmonics_db",
        "Bass harmonics a small speaker can play, dB",
        "below",
        lambda r: r.lowend.harmonics_db if r.lowend else None,
    ),
)


@dataclass(frozen=True)
class Track:
    title: str
    duration_s: float
    lossy: bool
    compared: bool
    flags: list[Flag]
    figures: dict[str, float | None]


@dataclass(frozen=True)
class Skipped:
    title: str
    kind: str
    reason: str


def _spread(values: list[float]) -> dict[str, float] | None:
    """The 10th, 50th and 90th of a hundred, with the ends."""
    if not values:
        return None
    found = {f"p{share}": round(float(np.percentile(values, share)), 3) for share in SHARES}
    return {"min": round(min(values), 3), **found, "max": round(max(values), 3)}


@dataclass(frozen=True)
class Survey:
    folder: str
    genre: str | None
    curve: bool
    made_at: str
    thresholds: dict[str, float]
    tracks: list[Track]
    skipped: list[Skipped]

    def warnings(self) -> list[dict[str, Any]]:
        """For each warning that fired: how many tracks raised it, and the values it gave.

        A warning that names a moment can fire many times in one song, so the tracks are
        counted apart from the times. The commonest comes first.
        """
        found: dict[str, dict[str, Any]] = {}
        for track in self.tracks:
            for code in {flag.code for flag in track.flags}:
                row = found.setdefault(code, {"tracks": 0, "times": 0, "values": []})
                row["tracks"] += 1
            for flag in track.flags:
                row = found[flag.code]
                row["severity"] = flag.severity
                row["times"] += 1
                if flag.value is not None:
                    row["values"].append(float(flag.value))
        rows = [
            {
                "code": code,
                "severity": row["severity"],
                "tracks": row["tracks"],
                "share": round(row["tracks"] / len(self.tracks), 3),
                "times": row["times"],
                "value": _spread(row["values"]),
            }
            for code, row in found.items()
        ]
        return sorted(rows, key=lambda row: (-row["tracks"], row["code"]))

    def figures(self) -> list[dict[str, Any]]:
        """For each threshold with a figure: where the tracks' own figures lie, and the
        share of the tracks that are on the side that raises the warning."""
        rows = []
        for figure in FIGURES:
            limit = self.thresholds[figure.threshold]
            values = [v for t in self.tracks if (v := t.figures.get(figure.threshold)) is not None]
            beyond = [v for v in values if (v > limit if figure.raised == "above" else v < limit)]
            rows.append(
                {
                    "threshold": figure.threshold,
                    "label": figure.label,
                    "limit": limit,
                    "raised": figure.raised,
                    "tracks": len(values),
                    "beyond": round(len(beyond) / len(values), 3) if values else None,
                    "spread": _spread(values),
                }
            )
        return rows

    def to_dict(self, anonymous: bool = False) -> dict[str, Any]:
        """The survey as one file of numbers. With anonymous on, no title, folder or reason
        that could name a song is in it: tracks are numbered in the order they were read."""
        return {
            "made_at": self.made_at,
            "folder": None if anonymous else self.folder,
            "genre": self.genre,
            "curve": self.curve,
            "versions": {"masterbench": metadata.version("masterbench"), **projects.lib_versions()},
            "thresholds": self.thresholds,
            "measured": len(self.tracks),
            "skipped": [
                {
                    "track": None if anonymous else skip.title,
                    "kind": skip.kind,
                    "reason": None if anonymous else skip.reason,
                }
                for skip in self.skipped
            ],
            "warnings": self.warnings(),
            "figures": self.figures(),
            "tracks": [
                {
                    "track": str(number) if anonymous else track.title,
                    "duration_s": round(track.duration_s, 1),
                    "lossy": track.lossy,
                    "compared_with_a_reference": track.compared,
                    "warnings": sorted({flag.code for flag in track.flags}),
                    "figures": track.figures,
                }
                for number, track in enumerate(self.tracks, 1)
            ],
        }


def songs(folder: Path) -> list[Path]:
    """The audio files under a folder, by name. Hidden files are passed over: a drive that
    has been on a Mac holds a `._name` beside each file, and that is not audio."""
    found = (p for p in folder.rglob("*") if p.is_file() and audio_io.is_audio(p))
    return sorted(
        p for p in found if not any(part.startswith(".") for part in p.relative_to(folder).parts)
    )


def _measured(title: str, report: AnalysisReport, compared: bool) -> Track:
    figures = {}
    for figure in FIGURES:
        value = figure.read(report)
        figures[figure.threshold] = None if value is None else round(float(value), 3)
    return Track(
        title=title,
        duration_s=report.info.duration_s,
        lossy=report.info.lossy,
        compared=compared,
        flags=list(report.flags),
        figures=figures,
    )


def run(
    folder: Path,
    paths: Paths,
    settings: Settings,
    genre: str | None = None,
    progress: Progress = lambda stage, fraction: None,
) -> Survey:
    """Measure every song under a folder against the genre's reference and curve.

    A file that cannot be measured is listed with its reason and the rest go on: a folder
    of forty songs is not given up for one. Nothing is written anywhere.
    """
    sources = songs(folder)
    tracks: list[Track] = []
    skipped: list[Skipped] = []
    for number, source in enumerate(sources):
        title = str(source.relative_to(folder).with_suffix(""))
        progress(title, number / len(sources))
        try:
            reports = pipeline.measure(source, paths, settings, genre)
        except Exception as exc:  # as an unattended batch does: note it and move on
            skipped.append(Skipped(title, type(exc).__name__, str(exc)))
            continue
        tracks.append(_measured(title, reports["mix"], "reference" in reports))
    progress("Done", 1.0)
    return Survey(
        folder=folder.name,
        genre=genre,
        curve=target_curve.load(paths, genre) is not None,
        made_at=projects.now_iso(),
        thresholds=asdict(settings.thresholds),
        tracks=tracks,
        skipped=skipped,
    )
