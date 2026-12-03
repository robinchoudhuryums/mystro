"""The Compare screen: every version of a track in one player, and what streaming does to it."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel

from masterbench import index, monitoring
from masterbench.api import pages
from masterbench.api.context import Context, Ctx
from masterbench.api.jobs import Progress
from masterbench.master import pipeline
from masterbench.master.pipeline import RunResult
from masterbench.preview import speakers, streaming
from masterbench.stems import workflow as stem_workflow

router = APIRouter(prefix="/api")
SILENT_LUFS = -70.0


def other_masters(ctx: Context, run: RunResult) -> list[dict[str, Any]]:
    """Other masters of the same track, newest first."""
    with index.open_index(ctx.paths) as conn:
        rows = index.recent_runs(conn, limit=200, kind="master", track=run.manifest.track.slug)
    found = []
    for row in rows:
        if row["id"] == run.manifest.id:
            continue
        other = pipeline.load_run(ctx.paths, row["id"])
        found.append(
            {
                "id": other.manifest.id,
                "created_at": other.manifest.created_at,
                "target_lufs": other.manifest.settings.get("target_lufs"),
                "lufs": round(other.reports["master"].loudness.lufs_i, 1),
            }
        )
    return found


def local_time(stamp: str) -> str:
    """A stored UTC timestamp as this machine's clock shows it: 'Nov 30, 16:53'."""
    moment = datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone()
    return f"{moment:%b} {moment.day}, {moment:%H:%M}"


def master_source(other: RunResult, ctx: Context) -> dict[str, Any]:
    target = other.manifest.settings.get("target_lufs")
    what = f"{target:g} LUFS" if target is not None else "reference loudness"
    return {
        "id": f"master_{other.manifest.id}",
        "label": f"Master at {what}, {local_time(other.manifest.created_at)}",
        "url": ctx.file_url(other.output("master_24")),
        "lufs": round(other.reports["master"].loudness.lufs_i, 2),
        "group": "master",
    }


def compare_page(run: RunResult, ctx: Context, extra: list[str], stems: bool) -> dict[str, Any]:
    own, missing = pages.listen(run, ctx)
    listed = [{**source, "group": "run"} for source in own]
    listed += [master_source(pipeline.load_run(ctx.paths, run_id), ctx) for run_id in extra]
    preview = streaming.load(run) if run.manifest.outputs else None
    listed += [
        {
            "id": f"codec_{codec.name}",
            "label": codec.label,
            "url": ctx.file_url(run.run_dir / codec.decoded_file),
            "lufs": round(codec.lufs_i, 2),
            "group": "codec",
        }
        for codec in (preview.codecs if preview else [])
    ]
    sims = speakers.load(run) or []
    listed += [
        {
            "id": f"speaker_{sim.name}",
            "label": f"{sim.label}, simulated",
            "url": ctx.file_url(run.run_dir / sim.file),
            "lufs": round(sim.lufs_i, 2),
            "group": "speaker",
        }
        for sim in sims
    ]
    chosen = stem_workflow.preferred(stem_workflow.sets_for_run(run))
    if stems and chosen is not None:
        kind = "separated" if chosen.separated else "from Logic"
        listed += [
            {
                "id": f"stem_{name}",
                "label": f"{name} alone ({kind})",
                "url": ctx.file_url(chosen.path(name)),
                "lufs": round(level, 2),
                "group": "stem",
            }
            for name, level in (chosen.lufs or {}).items()
            if level > SILENT_LUFS
        ]
    return {
        "run": pages.head(run),
        "sources": listed,
        "unavailable": missing,
        "selected": "master" if run.manifest.outputs else "mix",
        "sections": pages.sections(run),
        "has_master": bool(run.manifest.outputs),
        "other_masters": other_masters(ctx, run),
        "has_stems": chosen is not None,
        "streaming": (
            {
                "master_true_peak_dbtp": preview.source_true_peak_dbtp,
                "codecs": [
                    {
                        "name": codec.name,
                        "label": codec.label,
                        "encoder": codec.encoder,
                        "true_peak_dbtp": codec.true_peak_dbtp,
                        "peak_change_db": codec.peak_change_db,
                        "lufs": codec.lufs_i,
                    }
                    for codec in preview.codecs
                ],
                "skipped": preview.skipped,
                "platforms": [asdict(gain) for gain in preview.platforms],
                "flags": [flag.message for flag in preview.flags],
            }
            if preview
            else None
        ),
        "speakers": [
            {"name": sim.name, "label": sim.label, "message": sim.message} for sim in sims
        ],
        "speaker_notice": speakers.NOTICE,
    }


@router.get("/runs/{run_id}/compare")
def compare(
    run_id: str,
    ctx: Ctx,
    extra: Annotated[list[str] | None, Query()] = None,
    stems: bool = False,
) -> dict[str, Any]:
    return compare_page(pipeline.load_run(ctx.paths, run_id), ctx, extra or [], stems)


@router.post("/runs/{run_id}/previews/streaming", status_code=202)
def render_streaming(run_id: str, ctx: Ctx) -> dict[str, Any]:
    run, settings = pipeline.load_run(ctx.paths, run_id), ctx.settings

    def work(progress: Progress) -> dict[str, Any]:
        progress("Encoding and decoding with each codec", 0.1)
        # Asked for from the page, this is always done afresh: "Encode again" has to mean it.
        preview = streaming.render(run, settings, force=True)
        return {"codecs": [codec.name for codec in preview.codecs], "skipped": preview.skipped}

    title = f"Streaming previews of {run.manifest.track.title}"
    return ctx.jobs.submit("streaming-preview", title, work).to_dict()


@router.post("/runs/{run_id}/previews/speakers", status_code=202)
def render_speakers(run_id: str, ctx: Ctx) -> dict[str, Any]:
    run, paths = pipeline.load_run(ctx.paths, run_id), ctx.paths

    def work(progress: Progress) -> dict[str, Any]:
        progress("Simulating each speaker", 0.1)
        return {"speakers": [sim.name for sim in speakers.render(run, paths, force=True)]}

    title = f"Speaker simulations of {run.manifest.track.title}"
    return ctx.jobs.submit("speaker-preview", title, work).to_dict()


def fresh_ears_due(ctx: Context) -> list[dict[str, Any]]:
    """Comparisons put aside in an earlier session, ready to be judged again."""
    due = []
    for check in monitoring.fresh_ears_due(ctx.paths, ctx.session().id):
        try:
            title = pipeline.load_run(ctx.paths, check.run_ids[0]).manifest.track.title
        except LookupError:
            title = check.track_slug
        due.append(
            {
                "track": check.track_slug,
                "title": title,
                "run_ids": check.run_ids,
                "queued_at": check.queued_at,
            }
        )
    return due


class FreshEars(BaseModel):
    run_id: str
    extra: list[str] = []


@router.get("/fresh-ears")
def list_fresh_ears(ctx: Ctx) -> list[dict[str, Any]]:
    return fresh_ears_due(ctx)


@router.post("/fresh-ears", status_code=201)
def queue_fresh_ears(asked: FreshEars, ctx: Ctx) -> dict[str, Any]:
    run = pipeline.load_run(ctx.paths, asked.run_id)
    for run_id in asked.extra:
        pipeline.load_run(ctx.paths, run_id)
    check = monitoring.queue_fresh_ears(
        ctx.paths, ctx.session().id, run.manifest.track.slug, [asked.run_id, *asked.extra]
    )
    return {"track": check.track_slug, "run_ids": check.run_ids}


@router.delete("/fresh-ears/{track}")
def finish_fresh_ears(track: str, ctx: Ctx) -> dict[str, Any]:
    monitoring.finish_fresh_ears(ctx.paths, track)
    return {"track": track}
