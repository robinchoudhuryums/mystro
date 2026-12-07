"""Progress tracker: how the mixes measure up from track to track, and what a new bounce
of a song did to the findings of the one before it."""

from __future__ import annotations

import json
import logging
import math
import sqlite3
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

import numpy as np

from masterbench import projects, views
from masterbench.analysis.compare import BAND_LABELS, band_label
from masterbench.analysis.flags import Flag, Severity
from masterbench.analysis.report import AnalysisReport
from masterbench.config import BANDS, Paths, Thresholds
from masterbench.master.pipeline import RunResult, load_run

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class TrackPoint:
    """The mix of one track, as measured in its latest run."""

    slug: str
    title: str
    genre: str | None
    created_at: str
    run_id: str
    lufs_i: float
    true_peak_dbtp: float
    lra: float
    crest_db: float
    correlation: float | None
    band_deltas: dict[str, float]
    flags: list[str]
    delta_vs: str | None = None
    hook_contrast_lu: float | None = None
    bass_in_tune_share: float | None = None
    vocal_in_tune_share: float | None = None
    vocal_mean_cents: float | None = None


@dataclass(frozen=True)
class Habit:
    """Something that keeps happening across tracks."""

    code: str
    statement: str
    tracks: int
    considered: int
    mean_value: float | None
    confidence: float
    examples: list[str]

    @property
    def share(self) -> float:
        return self.tracks / self.considered


@dataclass(frozen=True)
class FlagCount:
    code: str
    tracks: int
    share: float


@dataclass(frozen=True)
class BlindResult:
    created_at: str
    title: str
    winner: str
    ranking: list[str]


def track_points(conn: sqlite3.Connection) -> list[TrackPoint]:
    """One point per track, oldest track first, from the newest run that analyzed its mix."""
    rows = conn.execute(
        "SELECT t.slug, t.title, t.genre, r.id AS run_id, r.created_at, a.id AS analysis_id,"
        " a.lufs_i, a.true_peak_dbtp, a.lra, a.crest_db, a.correlation, a.hook_contrast_lu,"
        " a.bass_in_tune_share"
        " FROM tracks t JOIN runs r ON r.track_id = t.id"
        " JOIN analyses a ON a.run_id = r.id AND a.role = 'mix'"
        " WHERE r.id = (SELECT r2.id FROM runs r2 JOIN analyses a2 ON a2.run_id = r2.id"
        "   WHERE r2.track_id = t.id AND a2.role = 'mix'"
        "   ORDER BY r2.created_at DESC, r2.id DESC LIMIT 1)"
        " ORDER BY t.created_at, t.slug"
    ).fetchall()
    points = []
    for row in rows:
        # The genre curve is the steadier yardstick; fall back to the single reference.
        deltas = conn.execute(
            "SELECT band, delta_db, vs FROM band_deltas WHERE analysis_id = ? AND section = 'full'"
            " AND vs = (SELECT vs FROM band_deltas WHERE analysis_id = ? AND section = 'full'"
            "   ORDER BY vs = 'target_curve' DESC LIMIT 1)",
            (row["analysis_id"], row["analysis_id"]),
        ).fetchall()
        flags = conn.execute(
            "SELECT code FROM flags WHERE analysis_id = ? ORDER BY code", (row["analysis_id"],)
        ).fetchall()
        vocal = conn.execute(
            "SELECT v.in_tune_share, v.mean_cents FROM vocal_reports v JOIN tracks t"
            " ON t.id = v.track_id WHERE t.slug = ? ORDER BY v.created_at DESC, v.id LIMIT 1",
            (row["slug"],),
        ).fetchone()
        points.append(
            TrackPoint(
                slug=row["slug"],
                title=row["title"],
                genre=row["genre"],
                created_at=row["created_at"],
                run_id=row["run_id"],
                lufs_i=row["lufs_i"],
                true_peak_dbtp=row["true_peak_dbtp"],
                lra=row["lra"],
                crest_db=row["crest_db"],
                correlation=row["correlation"],
                band_deltas={d["band"]: d["delta_db"] for d in deltas},
                flags=[f["code"] for f in flags],
                delta_vs=deltas[0]["vs"] if deltas else None,
                hook_contrast_lu=row["hook_contrast_lu"],
                bass_in_tune_share=row["bass_in_tune_share"],
                vocal_in_tune_share=vocal["in_tune_share"] if vocal else None,
                vocal_mean_cents=vocal["mean_cents"] if vocal else None,
            )
        )
    return points


def flag_counts(points: list[TrackPoint]) -> list[FlagCount]:
    """How many tracks raise each flag, most common first."""
    counts: dict[str, int] = {}
    for point in points:
        for code in set(point.flags):
            counts[code] = counts.get(code, 0) + 1
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [FlagCount(code, n, n / len(points)) for code, n in ordered]


def blind_results(conn: sqlite3.Connection) -> list[BlindResult]:
    """Blind tests, newest first, with labels restored."""
    rows = conn.execute(
        "SELECT b.created_at, t.title, b.candidates_json, b.ranking_json, b.revealed_json"
        " FROM blind_tests b JOIN tracks t ON t.id = b.track_id"
        " ORDER BY b.created_at DESC, b.id DESC"
    ).fetchall()
    results = []
    for row in rows:
        labels = {c["id"]: c["label"] for c in json.loads(row["candidates_json"])}
        revealed = json.loads(row["revealed_json"])
        ranking = [labels[revealed[letter]] for letter in json.loads(row["ranking_json"])]
        results.append(BlindResult(row["created_at"], row["title"], ranking[0], ranking))
    return results


HABIT_WINDOW = 8
MIN_HABIT_TRACKS = 3
# A vocal this far off on average, the same way on most tracks, is a singing habit.
VOCAL_BIAS_CENTS = 8.0
# Flags that describe one moment or one file's condition, in the words a habit is told in.
_FLAG_HABITS = {
    "bass_detuned": "808 or bass notes are out of tune",
    "bass_out_of_key": "bass notes fall outside the song's key",
    "bass_small_speakers": "the bass has too few harmonics to carry on small speakers",
    "weak_hook_contrast": "the hook barely lifts over the verse",
    "mud": "the low-mids (200 to 500 Hz) are crowded",
    "harsh": "2 to 5 kHz is pushed",
    "harsh_at": "there are harsh moments in the upper mids",
    "resonance": "a narrow resonance stands out",
    "low_end_not_mono": "the low end is not mono",
    "wide_stereo": "the stereo image is wide enough to change in mono",
    "phase_negative": "the mix partly cancels in mono",
    "phase_at": "stretches of the mix cancel in mono",
    "clipping": "the bounce is clipped",
    "already_mastered": "the bounce arrives already limited or very loud",
    "dc_offset": "the bounce has a DC offset",
}
_YARDSTICKS = {"target_curve": "your genre curve", "reference": "the reference"}


def wilson_lower(hits: int, total: int, z: float = 1.96) -> float:
    """Lower bound of the 95% interval on a proportion: high only with enough tracks.

    Three out of three could be chance; fifteen out of sixteen could not. This is what turns
    "it happened every time" into a confidence that grows with the number of tracks.
    """
    if total == 0:
        return 0.0
    share = hits / total
    centre = share + z * z / (2 * total)
    spread = z * math.sqrt((share * (1 - share) + z * z / (4 * total)) / total)
    return max(0.0, (centre - spread) / (1 + z * z / total))


def habits(points: list[TrackPoint], limits: Thresholds, window: int = HABIT_WINDOW) -> list[Habit]:
    """Consistent biases across the most recent tracks, most certain first.

    Two kinds: a band that sits the same side of the yardstick on most tracks, and a flag
    that keeps being raised. A habit needs at least three tracks and 60% of those considered.
    """
    recent = points[-window:]
    found: list[Habit] = []

    compared = [p for p in recent if p.band_deltas]
    bands = list(compared[0].band_deltas) if compared else []
    for band in bands:
        for sign, word in ((1, "over"), (-1, "under")):
            hits = [
                p for p in compared if sign * p.band_deltas.get(band, 0.0) >= limits.habit_band_db
            ]
            if len(hits) < MIN_HABIT_TRACKS or len(hits) / len(compared) < limits.habit_share:
                continue
            mean = sum(p.band_deltas[band] for p in hits) / len(hits)
            kinds = {p.delta_vs for p in hits}
            only = next(iter(kinds)) if len(kinds) == 1 else None
            yardstick = _YARDSTICKS.get(only or "", "the comparison")
            statement = (
                f"{band_label(band)} is {word} {yardstick} on {len(hits)} of the last "
                f"{len(compared)} tracks, by {abs(mean):.1f} dB on average."
            )
            found.append(
                Habit(
                    code=f"band_{band}_{word}",
                    statement=statement,
                    tracks=len(hits),
                    considered=len(compared),
                    mean_value=round(mean, 2),
                    confidence=round(wilson_lower(len(hits), len(compared)), 2),
                    examples=[p.title for p in hits[-3:]],
                )
            )

    for code, phrase in _FLAG_HABITS.items():
        hits = [p for p in recent if code in p.flags]
        if len(hits) < MIN_HABIT_TRACKS or len(hits) / len(recent) < limits.habit_share:
            continue
        statement = f"On {len(hits)} of the last {len(recent)} tracks, {phrase}."
        found.append(
            Habit(
                code=code,
                statement=statement,
                tracks=len(hits),
                considered=len(recent),
                mean_value=None,
                confidence=round(wilson_lower(len(hits), len(recent)), 2),
                examples=[p.title for p in hits[-3:]],
            )
        )
    sung = [p for p in recent if p.vocal_mean_cents is not None]
    for sign, word in ((1, "sharp"), (-1, "flat")):
        hits = [p for p in sung if sign * (p.vocal_mean_cents or 0.0) >= VOCAL_BIAS_CENTS]
        if len(hits) < MIN_HABIT_TRACKS or len(hits) / len(sung) < limits.habit_share:
            continue
        mean = sum(p.vocal_mean_cents or 0.0 for p in hits) / len(hits)
        statement = (
            f"The vocal is {word} on {len(hits)} of the last {len(sung)} tracks with a pitch "
            f"report, by {abs(mean):.0f} cents on average."
        )
        found.append(
            Habit(
                code=f"vocal_{word}",
                statement=statement,
                tracks=len(hits),
                considered=len(sung),
                mean_value=round(mean, 1),
                confidence=round(wilson_lower(len(hits), len(sung)), 2),
                examples=[p.title for p in hits[-3:]],
            )
        )
    return sorted(found, key=lambda h: (-h.confidence, -h.tracks, h.code))


def blind_summary(results: list[BlindResult]) -> dict[str, int]:
    """How often each kind of version was preferred in blind tests, most often first."""
    wins: dict[str, int] = {}
    for result in results:
        kind = "Master" if result.winner.startswith("Master") else result.winner
        wins[kind] = wins.get(kind, 0) + 1
    return dict(sorted(wins.items(), key=lambda item: (-item[1], item[0])))


# --- What changed since the last bounce -------------------------------------------------

State = Literal["cleared", "better", "worse", "same", "new"]
Moved = Literal["toward", "away", "same"]
# Findings at a moment are one finding when their stretches overlap or start this close.
MOMENT_S = 1.5
# Sections are the same sections when each starts within this of where it did.
SECTION_S = 2.0
# A bounce this much longer or shorter is a different length.
LENGTH_CHANGE_S = 1.0
# A band has moved when its distance from what it is compared with changed by this much.
BAND_MOVE_DB = 0.5
# Resonances are found a third of an octave apart at the least; half of that is one peak.
_RESONANCE_OCTAVES = 1 / 6
# The figure a finding carries: which way is better, and how far it has to move to count.
# "zero" is a distance from a comparison, better when smaller either side. Codes that are
# not listed carry no figure that can be called better or worse.
_FIGURES: dict[str, tuple[str, float]] = {
    "band_": ("zero", 0.5),
    "hook_": ("zero", 0.5),
    "mud": ("down", 0.5),
    "harsh": ("down", 0.5),
    "harsh_at": ("down", 0.03),
    "phase_at": ("up", 0.05),
    "phase_negative": ("up", 0.05),
    "wide_stereo": ("up", 0.05),
    "low_end_not_mono": ("up", 0.05),
    "phase_": ("up", 0.05),
    "clipping": ("down", 1.0),
    "dc_offset": ("down", 0.0005),
    "bass_detuned": ("zero", 5.0),
    "bass_small_speakers": ("up", 2.0),
    "kick_bass_clash": ("down", 1.0),
    "weak_hook_contrast": ("up", 0.5),
    "section_markers_dropped": ("down", 1.0),
}
_STATE_WORDS = {
    "cleared": "cleared",
    "better": "better",
    "worse": "worse",
    "new": "new",
    "same": "as before",
}


@dataclass(frozen=True)
class Bounce:
    """A run, as one side of a comparison or as one to pick."""

    run_id: str
    created_at: str
    kind: str
    file: str
    same_file: bool = False


@dataclass(frozen=True)
class Change:
    """One finding, in the earlier bounce, the later one, or both."""

    code: str
    state: State
    severity: Severity
    message: str
    before: str | None = None
    at_s: float | None = None
    was: float | None = None
    now: float | None = None


@dataclass(frozen=True)
class BandMove:
    band: str
    label: str
    before_db: float
    after_db: float
    moved: Moved


@dataclass(frozen=True)
class Changes:
    """What a bounce did to the findings of the one before it.

    With no earlier bounce to compare with, `against` is None and `reason` says why.
    """

    run: Bounce
    against: Bounce | None = None
    reason: str | None = None
    findings: list[Change] = field(default_factory=list)
    bands: list[BandMove] = field(default_factory=list)
    bands_against: str | None = None
    loudness: dict[str, float] = field(default_factory=dict)
    band_levels_db: dict[str, float] = field(default_factory=dict)
    sections_lu: dict[str, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        found = {state: 0 for state in _STATE_WORDS}
        for change in self.findings:
            found[change.state] += 1
        return found

    def headline(self) -> str | None:
        """One line for a summary or a notification; None when nothing was compared."""
        if self.against is None:
            return None
        counts = self.counts()
        parts = [f"{n} {_STATE_WORDS[state]}" for state, n in counts.items() if n]
        if not parts:
            return "Since the last bounce: no findings then, none now."
        return f"Since the last bounce: {', '.join(parts)}."

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "counts": self.counts(), "headline": self.headline()}


def _bounce(run: RunResult, other_sha: str | None = None) -> Bounce:
    manifest = run.manifest
    return Bounce(
        manifest.id,
        manifest.created_at,
        manifest.kind,
        manifest.input_file.rsplit("/", 1)[-1],
        manifest.input_sha256 == other_sha,
    )


def _manifests(run: RunResult) -> list[projects.RunManifest]:
    """The other runs of a run's track, newest first, from the files."""
    found = []
    for path in run.run_dir.parent.glob("*/run.json"):
        if path.parent == run.run_dir:
            continue
        try:
            found.append(projects.RunManifest.from_dict(json.loads(path.read_text("utf-8"))))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(found, key=lambda m: (m.created_at, m.id), reverse=True)


def bounces(run: RunResult) -> list[Bounce]:
    """The track's other runs, newest first: what a run can be compared with."""
    sha = run.manifest.input_sha256
    return [
        Bounce(m.id, m.created_at, m.kind, m.input_file.rsplit("/", 1)[-1], m.input_sha256 == sha)
        for m in _manifests(run)
    ]


def _last_bounce(paths: Paths, run: RunResult) -> tuple[RunResult | None, str]:
    """The newest earlier run of the track whose bounce is another file, or why there is none.

    A mix another tool built from stems (a rebalance, a vocal mix) is not a bounce, so it
    is passed over; such a run is itself compared with the bounce before it.
    """
    mine = run.manifest
    earlier = [m for m in _manifests(run) if (m.created_at, m.id) < (mine.created_at, mine.id)]
    if not earlier:
        return (
            None,
            "This is the first bounce of this track, so there is nothing to compare it with.",
        )
    for manifest in earlier:
        if manifest.input_sha256 == mine.input_sha256 or manifest.settings.get("made_from"):
            continue
        try:
            found = load_run(paths, manifest.id)
        except (LookupError, OSError, ValueError, KeyError, TypeError):
            continue
        if "mix" in found.reports:
            return found, ""
    return None, (
        "Every earlier run of this track is of this same file, so there is no earlier bounce "
        "to compare it with."
    )


def _head_shift(before: AnalysisReport, after: AnalysisReport) -> float:
    """Seconds to add to a time in the earlier bounce to find that moment in the later one.

    Bounces of one length line up as they are. When the length changed, either the end
    moved (times still agree) or the start did (every time moves by the difference); the
    two loudness curves say which, and the start is only believed when it fits clearly
    better.
    """
    gap = after.info.duration_s - before.info.duration_s
    if abs(gap) < LENGTH_CHANGE_S or not before.short_term_lufs or not after.short_term_lufs:
        return 0.0
    a = np.maximum(np.asarray(before.short_term_lufs, dtype=float), -70.0)
    b = np.maximum(np.asarray(after.short_term_lufs, dtype=float), -70.0)

    def fit(steps: int) -> float:
        x, y = a[max(0, -steps) :], b[max(0, steps) :]
        n = min(len(x), len(y))
        if n < 5 or x[:n].std() == 0 or y[:n].std() == 0:
            return -1.0
        return float(np.corrcoef(x[:n], y[:n])[0, 1])

    # The curve has a value for each second.
    return gap if fit(round(gap)) > fit(0) + 0.05 else 0.0


def _figure(code: str) -> tuple[str, float] | None:
    if code in _FIGURES:
        return _FIGURES[code]
    families = ((prefix, rule) for prefix, rule in _FIGURES.items() if prefix.endswith("_"))
    return next((rule for prefix, rule in families if code.startswith(prefix)), None)


def _state(old: Flag, new: Flag) -> State:
    rule = _figure(new.code)
    if rule is None or old.value is None or new.value is None:
        return "same"
    way, step = rule
    gain = {
        "down": old.value - new.value,
        "up": new.value - old.value,
        "zero": abs(old.value) - abs(new.value),
    }[way]
    return "better" if gain >= step else "worse" if gain <= -step else "same"


def _same_moment(old: Flag, new: Flag, shift: float) -> bool:
    assert old.start_s is not None and new.start_s is not None
    start = old.start_s + shift
    if abs(start - new.start_s) <= MOMENT_S:
        return True
    if old.end_s is None or new.end_s is None:
        return False
    return start < new.end_s and new.start_s < old.end_s + shift


def _pairs(old: list[Flag], new: list[Flag], shift: float) -> list[tuple[Flag | None, Flag | None]]:
    """The findings of one code in two bounces, each beside the one it is, or beside None.

    Findings at a moment pair by time, nearest first. What is left pairs in order when
    either side is not tied to a moment (a finding about the whole song and the same one
    about its hook are one finding); two that are both at a moment, apart, are two.
    """
    pairs: list[tuple[Flag | None, Flag | None]] = []
    near = sorted(
        (
            (abs(a.start_s + shift - b.start_s), i, j)
            for i, a in enumerate(old)
            for j, b in enumerate(new)
            if a.start_s is not None and b.start_s is not None and _same_moment(a, b, shift)
        ),
    )
    taken_old: set[int] = set()
    taken_new: set[int] = set()
    for _, i, j in near:
        if i in taken_old or j in taken_new:
            continue
        taken_old.add(i)
        taken_new.add(j)
        pairs.append((old[i], new[j]))
    left_old = [f for i, f in enumerate(old) if i not in taken_old]
    left_new = [f for j, f in enumerate(new) if j not in taken_new]
    for a in list(left_old):
        match = next(
            (
                b
                for b in left_new
                if (a.start_s is None or b.start_s is None) and _same_untimed(a, b)
            ),
            None,
        )
        if match is not None:
            left_old.remove(a)
            left_new.remove(match)
            pairs.append((a, match))
    pairs += [(a, None) for a in left_old]
    pairs += [(None, b) for b in left_new]
    return pairs


def _same_untimed(old: Flag, new: Flag) -> bool:
    if old.code != "resonance" or not old.value or not new.value:
        return True
    return abs(math.log2(new.value / old.value)) < _RESONANCE_OCTAVES


def _shown(value: float | None) -> float | None:
    return None if value is None else round(float(value), 4)


_STATE_ORDER = {"new": 0, "worse": 1, "same": 2, "better": 3, "cleared": 4}
_SEVERITY_ORDER = {"problem": 0, "warn": 1, "info": 2}


def _findings(before: AnalysisReport, after: AnalysisReport, shift: float) -> list[Change]:
    found: list[Change] = []
    codes = dict.fromkeys(flag.code for flag in [*after.flags, *before.flags])
    for code in codes:
        old = [flag for flag in before.flags if flag.code == code]
        new = [flag for flag in after.flags if flag.code == code]
        for a, b in _pairs(old, new, shift):
            if a is not None and b is not None:
                state = _state(a, b)
                # The earlier wording is worth a line only where the figure moved.
                said = a.message if state != "same" and a.message != b.message else None
                found.append(
                    Change(
                        code,
                        state,
                        b.severity,
                        b.message,
                        said,
                        b.start_s,
                        _shown(a.value),
                        _shown(b.value),
                    )
                )
            elif b is not None:
                found.append(
                    Change(
                        code, "new", b.severity, b.message, None, b.start_s, None, _shown(b.value)
                    )
                )
            elif a is not None:
                at = None if a.start_s is None else round(a.start_s + shift, 2)
                found.append(
                    Change(code, "cleared", a.severity, a.message, None, at, _shown(a.value))
                )
    return sorted(
        found,
        key=lambda c: (_STATE_ORDER[c.state], _SEVERITY_ORDER[c.severity], c.at_s or 0.0, c.code),
    )


def _measured_against(run: RunResult) -> tuple[str | None, str | None, str | None]:
    """The reference (by content), its name, and the genre curve (by when it was built)."""
    used = run.manifest.settings
    reference, curve = used.get("reference") or {}, used.get("curve") or {}
    return reference.get("sha256"), reference.get("spec"), curve.get("created_at")


def _bands(before: RunResult, after: RunResult) -> tuple[list[BandMove], str | None]:
    """How far each band sits from what both bounces were compared with, then and now.

    The genre curve when both were judged by the same one, else the reference when it is
    the same file; with neither in common there is nothing both were measured against.
    """
    old, new = before.reports["mix"], after.reports["mix"]
    old_ref, _, old_curve = _measured_against(before)
    new_ref, _, new_curve = _measured_against(after)
    if old.curve_deltas and new.curve_deltas and old_curve == new_curve:
        then, now, against = old.curve_deltas, new.curve_deltas, "your genre curve"
    elif old.band_deltas and new.band_deltas and old_ref == new_ref:
        then, now, against = old.band_deltas, new.band_deltas, "the reference"
    else:
        return [], None
    moves = []
    for band in BANDS:
        if band not in then or band not in now:
            continue
        closer = abs(then[band]) - abs(now[band])
        moved: Moved = (
            "toward" if closer >= BAND_MOVE_DB else "away" if closer <= -BAND_MOVE_DB else "same"
        )
        moves.append(
            BandMove(band, BAND_LABELS[band], round(then[band], 2), round(now[band], 2), moved)
        )
    return moves, against


def _sections_moved(before: AnalysisReport, after: AnalysisReport, shift: float) -> bool:
    if before.sections is None or after.sections is None:
        return False
    old, new = before.sections.items, after.sections.items
    if len(old) != len(new):
        return True
    return any(
        a.kind != b.kind or abs(a.start_s + shift - b.start_s) > SECTION_S
        for a, b in zip(old, new, strict=True)
    )


def _warnings(before: RunResult, after: RunResult, shift: float, sections_moved: bool) -> list[str]:
    """Where the comparison would mislead, in the order it matters."""
    old, new = before.reports["mix"], after.reports["mix"]
    said = []
    if before.manifest.track.slug != after.manifest.track.slug:
        said.append(
            f"These are two tracks ({before.manifest.track.title} and "
            f"{after.manifest.track.title}), not two bounces of one."
        )
    if before.manifest.input_sha256 == after.manifest.input_sha256:
        said.append(
            "Both runs are of the same file, so any difference comes from what it was "
            "measured against, not from the mix."
        )
    gap = new.info.duration_s - old.info.duration_s
    if abs(gap) >= LENGTH_CHANGE_S:
        text = (
            f"This bounce is {abs(gap):.0f} s {'longer' if gap > 0 else 'shorter'} than the "
            "one before."
        )
        if shift:
            # More at the head puts every moment later in the file, so the song starts earlier.
            text += (
                f" It seems to start {abs(shift):.0f} s {'earlier' if shift > 0 else 'later'} "
                "in the song, and the earlier findings were moved by that much to line up."
            )
        else:
            text += " Findings near the end may have nothing to be compared with."
        said.append(text)
    if sections_moved and old.sections and new.sections:
        then, now = len(old.sections.items), len(new.sections.items)
        count = f" ({then} then, {now} now)" if then != now else ""
        said.append(
            f"The sections no longer line up{count}, so findings about the hook and the verse "
            "compare different stretches, and section loudness is left out."
        )
    old_genre, new_genre = before.manifest.track.genre, after.manifest.track.genre
    old_ref, old_name, old_curve = _measured_against(before)
    new_ref, new_name, new_curve = _measured_against(after)
    if old_genre != new_genre:
        said.append(
            f"The genre changed from {old_genre or 'none'} to {new_genre or 'none'}, so the "
            "balance is judged against something else."
        )
    elif old_ref != new_ref:
        said.append(
            f"The reference changed ({old_name or 'none'} then, {new_name or 'none'} now), so "
            "findings about the balance are measured against something else."
        )
    elif old_curve != new_curve:
        said.append(
            "The genre curve was built again between the two, so findings about the balance "
            "are measured against something else."
        )
    return said


def changes(paths: Paths, run: RunResult, against: str | None = None) -> Changes:
    """What changed in a mix's findings since the track's last bounce.

    The last bounce is the newest earlier run of the track whose file is another one;
    `against` names a run to compare with instead. Findings are sorted into cleared, still
    there (better, worse or as before, from the figure the finding carries) and new.
    """
    mine = _bounce(run)
    if "mix" not in run.reports:
        return Changes(mine, reason="This run has no analysis of a mix to compare.")
    if against is None:
        before, reason = _last_bounce(paths, run)
        if before is None:
            return Changes(mine, reason=reason)
    else:
        before = load_run(paths, against)
        if before.manifest.id == run.manifest.id:
            return Changes(mine, reason="That is this run itself.")
        if "mix" not in before.reports:
            return Changes(mine, reason=f"Run {against} has no analysis of a mix to compare.")
    old, new = before.reports["mix"], run.reports["mix"]
    shift = _head_shift(old, new)
    sections_moved = _sections_moved(old, new, shift)
    compared = views.compare(before, run, "mix")
    moves, bands_against = _bands(before, run)
    return Changes(
        run=mine,
        against=_bounce(before, run.manifest.input_sha256),
        findings=_findings(old, new, shift),
        bands=moves,
        bands_against=bands_against,
        loudness=compared["b_minus_a"],
        band_levels_db=compared.get("band_level_b_minus_a_db", {}),
        sections_lu={} if sections_moved else compared.get("section_lufs_b_minus_a", {}),
        warnings=_warnings(before, run, shift, sections_moved),
    )


def since(paths: Paths, run: RunResult) -> Changes | None:
    """`changes` for the line under a summary or in a notification.

    A comparison that cannot be made costs the line, never the run that was just made, so
    whatever goes wrong here is logged and None is returned.
    """
    try:
        return changes(paths, run)
    except Exception:
        log.exception("could not compare %s with the bounce before it", run.manifest.id)
        return None
