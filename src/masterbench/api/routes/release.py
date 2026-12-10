"""Batch and Release: a set of tracks mastered alike, and the last checks before upload."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Form, HTTPException, UploadFile
from pydantic import BaseModel

from masterbench import batch, views
from masterbench import summary as words
from masterbench.api import pages
from masterbench.api.context import Context, Ctx
from masterbench.api.jobs import Progress
from masterbench.api.uploads import Staging
from masterbench.batch import BatchResult
from masterbench.master import pipeline
from masterbench.master.pipeline import MasterOptions, RunResult
from masterbench.release import versions as alternate_versions
from masterbench.release.versions import Versions
from masterbench.stems import workflow as stem_workflow

router = APIRouter(prefix="/api")
FILE_LABELS = {"master_24": "Master, 24-bit WAV", "master_16": "Master, 16-bit WAV, dithered"}


def batch_view(stored: dict[str, Any], ctx: Context) -> dict[str, Any]:
    """A stored batch, with the reference each track was matched to."""
    used = {}
    for run_id in stored["run_ids"]:
        try:
            settings = pipeline.load_run(ctx.paths, run_id).manifest.settings
        except LookupError:
            continue
        used[run_id] = (settings.get("reference") or {}).get("spec")
    report = stored["report"]
    if report:
        for track in report["tracks"]:
            track["reference"] = used.get(track["run_id"])
        report["flags"] = [
            {"code": f["code"], "severity": f["severity"], "message": f["message"]}
            for f in report["flags"]
        ]
    return {
        "id": stored["id"],
        "name": stored["name"],
        "created_at": stored["created_at"],
        "run_ids": stored["run_ids"],
        # A record from before 2026-12-09 has neither: every such set ran to its end.
        "asked": stored.get("asked", len(stored["run_ids"]) + len(stored["failures"])),
        "stopped": stored.get("stopped", False),
        "failures": [
            {"file": Path(f["source"]).name, "error": f["error"]} for f in stored["failures"]
        ],
        "report": report,
    }


def stored_batches(ctx: Context) -> list[dict[str, Any]]:
    files = sorted((ctx.paths.root / "batches").glob("*/batch.json"), reverse=True)
    return [json.loads(file.read_text(encoding="utf-8")) for file in files]


def finished(done: BatchResult, ctx: Context) -> dict[str, Any]:
    return batch_view(json.loads((done.dir / "batch.json").read_text(encoding="utf-8")), ctx)


@router.get("/batches")
def batches(ctx: Ctx) -> list[dict[str, Any]]:
    """Batches, newest first."""
    return [batch_view(stored, ctx) for stored in stored_batches(ctx)[:10]]


@router.post("/batches", status_code=202)
def start_batch(
    ctx: Ctx,
    files: Annotated[list[UploadFile], Form()],
    name: Annotated[str, Form()] = "",
    genre: Annotated[str | None, Form()] = None,
    reference: Annotated[str | None, Form()] = None,
    mode: Annotated[str, Form()] = "matchering",
    target_lufs: Annotated[float | None, Form()] = None,
    ceiling_dbtp: Annotated[float | None, Form()] = None,
    pre_chain: Annotated[str | None, Form()] = None,
    post_chain: Annotated[str | None, Form()] = None,
) -> dict[str, Any]:
    """Master several bounces the same way. One bad file does not stop the rest."""
    if len(files) < 2:
        raise HTTPException(422, "Add at least two mixes.")
    if mode == "matchering" and not reference:
        raise HTTPException(422, "Choose a reference to match to.")
    paths, settings = ctx.paths, ctx.settings
    options = MasterOptions(
        reference or "",
        settings.targets.lufs_i if target_lufs is None else target_lufs,
        settings.targets.true_peak_dbtp if ceiling_dbtp is None else ceiling_dbtp,
        genre=genre or None,
        pre_chain=pre_chain or None,
        post_chain=post_chain or None,
        mode=mode,
    )
    staging = Staging(paths)
    sources = [staging.add(file) for file in files]

    def work(progress: Progress) -> dict[str, Any]:
        try:
            done = batch.run_batch(sources, options, paths, settings, name.strip(), None, progress)
        finally:
            staging.discard()
        return finished(done, ctx)

    title = f"Mastering {len(sources)} tracks{f' for {name.strip()}' if name.strip() else ''}"
    return ctx.jobs.submit("batch", title, work, staging.discard).to_dict()


def versions_view(made: Versions, run: RunResult, ctx: Context) -> dict[str, Any]:
    folder = alternate_versions.versions_dir(run)
    return {
        "stem_set": made.stem_set,
        "separated": made.separated,
        "method": made.method,
        "sum_error_db": made.sum_error_db,
        "versions": [
            {**asdict(version), "url": ctx.file_url(folder / version.file)}
            for version in made.versions
        ],
        "flags": [views.flag_view(flag) for flag in made.flags],
    }


def release_page(run: RunResult, ctx: Context) -> dict[str, Any]:
    targets = ctx.settings.targets
    made = alternate_versions.load(run)
    items = words.release_checklist(run, targets.lufs_i, targets.true_peak_dbtp)
    return {
        "run": pages.head(run),
        "checklist": [{"passed": passed, "text": text} for passed, text in items],
        "files": [
            {
                "name": name,
                "label": FILE_LABELS.get(name, name),
                "url": ctx.file_url(run.output(name)),
            }
            for name in run.manifest.outputs
        ],
        "versions": versions_view(made, run, ctx) if made else None,
        # The sets the versions can come from, the one used by default first. A master of
        # a rebalance or a vocal mix has none to choose: its parts are its own.
        "sets": [
            {
                "name": found.name,
                "separated": found.separated,
                "source": found.source,
                "created_at": found.created_at,
            }
            for found in alternate_versions.usable_sets(run)
        ],
        "has_stems": (
            alternate_versions.own_parts(run) is not None or bool(stem_workflow.sets_for_run(run))
        ),
        "has_master": bool(run.manifest.outputs),
    }


@router.get("/runs/{run_id}/release")
def release(run_id: str, ctx: Ctx) -> dict[str, Any]:
    return release_page(pipeline.load_run(ctx.paths, run_id), ctx)


class VersionsAsked(BaseModel):
    set: str | None = None


@router.post("/runs/{run_id}/versions", status_code=202)
def make_versions(run_id: str, ctx: Ctx, asked: VersionsAsked | None = None) -> dict[str, Any]:
    """An instrumental and an a cappella that got the master's processing. Needs stems.

    Without a set named, the newest from Logic is used, else the newest separation.
    """
    run, paths, settings = pipeline.load_run(ctx.paths, run_id), ctx.paths, ctx.settings
    chosen = asked.set if asked else None

    def work(progress: Progress) -> dict[str, Any]:
        progress("Applying the master's processing to the stems", 0.1)
        made = alternate_versions.make(run, paths, settings, chosen)
        return versions_view(made, run, ctx)

    title = f"Alternate versions of {run.manifest.track.title}"
    return ctx.jobs.submit("versions", title, work).to_dict()
