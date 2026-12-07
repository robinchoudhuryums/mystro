"""The Analyze screen: what was measured, hand corrections, and optional mix notes."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from masterbench import index, progress, projects
from masterbench import track as track_tools
from masterbench.analysis.compare import BAND_LABELS
from masterbench.analysis.report import AnalysisReport
from masterbench.api import pages
from masterbench.api.context import Context, Ctx
from masterbench.api.jobs import Progress
from masterbench.config import BANDS
from masterbench.master import pipeline
from masterbench.master.pipeline import RunResult
from masterbench.notes import mix_notes
from masterbench.notes.mix_notes import MixNotes
from masterbench.references import target_curve

router = APIRouter(prefix="/api/runs/{run_id}")
APPLY_LATER = "Analyze or master the track again to apply it."
NOT_PREVIEWED = "Look at what would be sent first; a request is only sent after its preview."


def band_figures(report: AnalysisReport, name: str) -> dict[str, float | None]:
    return {
        "level_db": (report.bands or {}).get(name),
        "against_reference_db": (report.band_deltas or {}).get(name),
        "against_curve_db": (report.curve_deltas or {}).get(name),
    }


def notes_view(notes: MixNotes | None) -> dict[str, Any] | None:
    if notes is None:
        return None
    return {
        "body": notes.body,
        "model": notes.model,
        "served_by": notes.served_by,
        "created_at": notes.created_at,
        "cost_usd": notes.cost_usd,
        "cached": notes.cached,
        "prompt_version": notes.prompt_version,
    }


def analysis_page(run: RunResult, ctx: Context) -> dict[str, Any]:
    paths, settings = ctx.paths, ctx.settings
    mix, track = run.reports["mix"], run.manifest.track
    curve = target_curve.load(paths, track.genre)
    overrides = projects.read_overrides(paths.projects / track.slug)
    spectra = {role: report.spectrum for role, report in run.reports.items() if report.spectrum}
    return {
        "run": pages.head(run),
        "spectrum": {
            "freqs_hz": mix.spectrum.freqs_hz if mix.spectrum else [],
            "levels_db": {role: found.level_db for role, found in spectra.items()},
            "curve": (
                {
                    "freqs_hz": curve.freqs_hz,
                    "median_db": curve.median_db,
                    "p25_db": curve.p25_db,
                    "p75_db": curve.p75_db,
                    "references": len(curve.references),
                }
                if curve
                else None
            ),
        },
        "bands": [
            {
                "name": name,
                "label": BAND_LABELS[name],
                "low_hz": low,
                "high_hz": high,
                "mix": band_figures(mix, name),
                "master": band_figures(run.reports["master"], name)
                if "master" in run.reports
                else None,
                "range": asdict(curve.bands[name]) if curve and name in curve.bands else None,
            }
            for name, (low, high) in BANDS.items()
        ],
        "band_threshold_db": settings.thresholds.band_delta_db,
        "stereo": {
            role: asdict(report.stereo) for role, report in run.reports.items() if report.stereo
        },
        "short_term_lufs": {
            role: report.short_term_lufs
            for role, report in run.reports.items()
            if report.short_term_lufs and role != "reference"
        },
        "duration_s": round(mix.info.duration_s, 1),
        "key": mix.musical.key if mix.musical else None,
        "key_confidence": mix.musical.key_confidence if mix.musical else None,
        "key_by_hand": overrides.get("key"),
        "tempo_bpm": mix.musical.tempo_bpm if mix.musical else None,
        "sections": pages.sections(run),
        "sections_source": mix.sections.source if mix.sections else None,
        "hook_lift_lu": mix.sections.contrast_lu if mix.sections else None,
        "markers": track_tools.markers_text(mix.sections) if mix.sections else "",
        "low_end": asdict(mix.lowend) if mix.lowend else None,
        "findings": pages.findings(run),
        "notes": notes_view(mix_notes.load(run)),
        "notes_setup": {
            "models": list(mix_notes.PRICES),
            "default_model": settings.notes_model,
            "key_status": mix_notes.key_status(),
        },
    }


@router.get("/analysis")
def analysis(run_id: str, ctx: Ctx) -> dict[str, Any]:
    return analysis_page(pipeline.load_run(ctx.paths, run_id), ctx)


@router.get("/changes")
def changes(run_id: str, ctx: Ctx, against: str | None = None) -> dict[str, Any]:
    """What this bounce did to the findings of the one before it, or of the run named, and
    the track's other runs to compare with instead."""
    run = pipeline.load_run(ctx.paths, run_id)
    found = progress.changes(ctx.paths, run, against)
    return {**found.to_dict(), "others": [asdict(other) for other in progress.bounces(run)]}


class Markers(BaseModel):
    text: str


class Key(BaseModel):
    key: str


class NotesRequest(BaseModel):
    intent: str = ""
    model: str | None = None
    force: bool = False
    # The hash a preview returned. A send must carry it, and is refused if what would be
    # sent is no longer what that preview showed.
    previewed: str | None = None


@router.put("/sections")
def set_sections(run_id: str, markers: Markers, ctx: Ctx) -> dict[str, Any]:
    """Set the track's sections by hand ("0 intro, 6.5 verse, ..."); empty text clears them."""
    run = pipeline.load_run(ctx.paths, run_id)
    if markers.text.strip():
        found = track_tools.set_sections(run, markers.text)
        text = track_tools.markers_text(found)
        return {"markers": text, "message": f"Saved: {text}. {APPLY_LATER}"}
    track_tools.clear_sections(run)
    return {"markers": "", "message": f"Cleared; sections are detected again. {APPLY_LATER}"}


@router.put("/key")
def set_key(run_id: str, asked: Key, ctx: Ctx) -> dict[str, Any]:
    run = pipeline.load_run(ctx.paths, run_id)
    saved = track_tools.set_key(ctx.paths, run.manifest.track.slug, asked.key.strip() or None)
    what = f"Key set to {saved}." if saved else "Cleared; the key is detected again."
    return {"key": saved, "message": f"{what} {APPLY_LATER}"}


@router.post("/low-end", status_code=202)
def measure_low_end(run_id: str, ctx: Ctx) -> dict[str, Any]:
    run, paths, settings = pipeline.load_run(ctx.paths, run_id), ctx.paths, ctx.settings

    def work(progress: Progress) -> dict[str, Any]:
        progress("Following the bass and the kick", 0.1)
        return asdict(track_tools.low_end(run, paths, settings))

    return ctx.jobs.submit("low-end", f"Low end of {run.manifest.track.title}", work).to_dict()


@router.post("/notes/preview")
def preview_notes(run_id: str, asked: NotesRequest, ctx: Ctx) -> dict[str, Any]:
    """Exactly what would be sent, and roughly what it would cost. Nothing is sent."""
    run = pipeline.load_run(ctx.paths, run_id)
    model = asked.model or ctx.settings.notes_model
    payload = mix_notes.build_payload(run, asked.intent)
    quote = mix_notes.estimate(payload, model, ctx.paths, ctx.settings)
    _, version = mix_notes.system_prompt()
    return {
        **asdict(quote),
        "over_cap": quote.over_cap,
        "key_status": mix_notes.key_status(),
        "payload": mix_notes.payload_json(payload),
        "payload_hash": mix_notes.payload_hash(payload, model, version),
    }


@router.post("/notes", status_code=202)
def ask_for_notes(run_id: str, asked: NotesRequest, ctx: Ctx) -> dict[str, Any]:
    run, paths, settings = pipeline.load_run(ctx.paths, run_id), ctx.paths, ctx.settings
    if not asked.previewed:
        raise HTTPException(422, NOT_PREVIEWED)

    def work(progress: Progress) -> dict[str, Any]:
        progress("Sending the measurements", 0.2)
        written = mix_notes.generate(
            run,
            paths,
            settings,
            asked.intent,
            asked.model,
            force=asked.force,
            previewed=asked.previewed,
        )
        with index.open_index(paths) as conn:
            index.sync_notes(conn, paths)
        return notes_view(written) or {}

    title = f"Mix notes for {run.manifest.track.title}"
    return ctx.jobs.submit("mix-notes", title, work).to_dict()
