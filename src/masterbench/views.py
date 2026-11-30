"""Runs and analyses as plain data: what the MCP server and the app's API both hand out.

The long curves are left out. Everything here is numbers and short text, safe to give an
assistant or a web page.
"""

from __future__ import annotations

from typing import Any

from masterbench.analysis.flags import Flag
from masterbench.analysis.report import AnalysisReport
from masterbench.config import BANDS
from masterbench.master.pipeline import RunResult


def _round(values: dict[str, float] | None) -> dict[str, float] | None:
    return {key: round(value, 2) for key, value in values.items()} if values else None


def flag_view(flag: Flag) -> dict[str, Any]:
    return {
        "code": flag.code,
        "severity": flag.severity,
        "message": flag.message,
        "at_s": flag.start_s,
    }


def summarize(report: AnalysisReport, detail: bool = True) -> dict[str, Any]:
    """The parts of an analysis worth an assistant's context, without the long curves."""
    loud = report.loudness
    out: dict[str, Any] = {
        "role": report.role,
        "file": report.source_path,
        "duration_s": round(report.info.duration_s, 1),
        "lufs_i": round(loud.lufs_i, 2),
        "true_peak_dbtp": round(loud.true_peak_dbtp, 2),
        "lra": round(loud.lra, 2),
        "crest_db": round(loud.crest_db, 2),
        "flags": [flag_view(flag) for flag in report.flags],
    }
    if not detail:
        return out
    out["bands_db"] = _round(report.bands)
    out["band_deltas_vs_reference_db"] = _round(report.band_deltas)
    out["band_deltas_vs_genre_curve_db"] = _round(report.curve_deltas)
    if report.stereo:
        out["stereo"] = {
            "correlation": report.stereo.correlation,
            "side_vs_mid_db": report.stereo.side_mid_db,
            "correlation_below_120hz": report.stereo.low_mono_corr,
        }
    if report.musical:
        out["key"] = report.musical.key
        out["key_confidence"] = report.musical.key_confidence
        out["tempo_bpm"] = report.musical.tempo_bpm
    if report.sections:
        out["sections"] = {
            "source": report.sections.source,
            "hook_minus_verse_lu": report.sections.contrast_lu,
            "items": [
                {"label": s.label, "start_s": s.start_s, "end_s": s.end_s, "lufs": s.lufs}
                for s in report.sections.items
            ],
        }
    if report.lowend:
        low = report.lowend
        out["low_end"] = {
            "bass_in_tune_share": low.in_tune_share,
            "notes_off": [
                {"at_s": n.start_s, "note": n.note, "cents": n.cents, "in_key": n.in_key}
                for n in low.notes
                if abs(n.cents) > 15 or n.in_key is False
            ][:12],
            "harmonics_db_below_fundamental": low.harmonics_db,
        }
    return out


def run_summary(run: RunResult, detail: bool = False) -> dict[str, Any]:
    used = run.manifest.settings
    return {
        "run_id": run.manifest.id,
        "track": run.manifest.track.slug,
        "title": run.manifest.track.title,
        "genre": run.manifest.track.genre,
        "kind": run.manifest.kind,
        "created_at": run.manifest.created_at,
        "mode": used.get("mode"),
        "reference": (used.get("reference") or {}).get("spec"),
        "reference_choice": used.get("reference_choice"),
        "target_lufs": used.get("target_lufs"),
        "ceiling_dbtp": used.get("ceiling_dbtp"),
        "folder": str(run.run_dir),
        "files": {name: str(run.output(name)) for name in run.manifest.outputs},
        "analyses": {role: summarize(r, detail) for role, r in sorted(run.reports.items())},
    }


def compare(a: RunResult, b: RunResult, role: str) -> dict[str, Any]:
    """What changed from run a to run b, for the mix or the master."""
    if role not in a.reports or role not in b.reports:
        have = sorted(set(a.reports) & set(b.reports))
        raise ValueError(f"both runs need a '{role}' analysis; they share: {', '.join(have)}")
    first, second = a.reports[role], b.reports[role]
    loud_a, loud_b = first.loudness, second.loudness
    out: dict[str, Any] = {
        "role": role,
        "a": {"run_id": a.manifest.id, "track": a.manifest.track.slug, "file": first.source_path},
        "b": {"run_id": b.manifest.id, "track": b.manifest.track.slug, "file": second.source_path},
        "b_minus_a": {
            "lufs_i": round(loud_b.lufs_i - loud_a.lufs_i, 2),
            "true_peak_db": round(loud_b.true_peak_dbtp - loud_a.true_peak_dbtp, 2),
            "lra": round(loud_b.lra - loud_a.lra, 2),
            "crest_db": round(loud_b.crest_db - loud_a.crest_db, 2),
        },
    }
    if first.bands and second.bands:
        out["band_level_b_minus_a_db"] = {
            band: round(second.bands[band] - first.bands[band], 2) for band in BANDS
        }
    if first.sections and second.sections:
        theirs = {item.label: item for item in first.sections.items}
        out["section_lufs_b_minus_a"] = {
            item.label: round(item.lufs - theirs[item.label].lufs, 2)
            for item in second.sections.items
            if item.label in theirs
        }
        out["hook_minus_verse_lu"] = {
            "a": first.sections.contrast_lu,
            "b": second.sections.contrast_lu,
        }
    codes_a, codes_b = {f.code for f in first.flags}, {f.code for f in second.flags}
    out["flags"] = {
        "only_in_a": sorted(codes_a - codes_b),
        "only_in_b": sorted(codes_b - codes_a),
        "in_both": sorted(codes_a & codes_b),
    }
    return out
