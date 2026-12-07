"""The Stems screen: stems from Logic or from a separation, their balance, and a rebalance."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Form, HTTPException, UploadFile
from pydantic import BaseModel

from masterbench import projects, views
from masterbench.api import pages
from masterbench.api.context import Context, Ctx
from masterbench.api.jobs import Progress
from masterbench.api.uploads import Staging
from masterbench.master import pipeline
from masterbench.master.pipeline import MasterOptions, RunResult
from masterbench.references import library
from masterbench.stems import rebalance as rebalancing
from masterbench.stems import separate
from masterbench.stems import workflow as stem_workflow
from masterbench.stems.separate import StemSet
from masterbench.stems.workflow import Diagnosis

router = APIRouter(prefix="/api")

RATIOS = {
    "vocal_to_instrumental_db": "Vocal against the beat",
    "drums_to_total_db": "Drums in the mix",
    "bass_to_total_db": "Bass in the mix",
}


def diagnosis_view(found: Diagnosis) -> dict[str, Any]:
    balance, reference = found.balance, found.reference
    theirs = reference.ratios() if reference else {}
    return {
        "set": found.stem_set,
        "separated": balance.separated,
        "levels_db": balance.levels_db,
        "ratios": [
            {"key": key, "label": RATIOS[key], "value_db": value, "reference_db": theirs.get(key)}
            for key, value in balance.ratios().items()
        ],
        "compared": reference is not None,
        "reconstruction_db": balance.reconstruction_db,
        "flags": [views.flag_view(flag) for flag in found.flags],
        "warning": found.warning,
    }


def set_view(stem_set: StemSet, ctx: Context) -> dict[str, Any]:
    return {
        "name": stem_set.name,
        "separated": stem_set.separated,
        "created_at": stem_set.created_at,
        "stems": [
            {"name": name, "role": stem_set.roles[name], "url": ctx.file_url(stem_set.path(name))}
            for name in stem_set.stems
        ],
    }


def chosen(run: RunResult, name: str | None) -> StemSet | None:
    sets = stem_workflow.sets_for_run(run)
    if name is None:
        return stem_workflow.preferred(sets)
    match = next((found for found in sets if found.name == name), None)
    if match is None:
        raise LookupError(f"this run has no stem set '{name}'")
    return match


def stems_page(run: RunResult, ctx: Context, name: str | None) -> dict[str, Any]:
    stem_set = chosen(run, name)
    found = stem_workflow.diagnose(stem_set, run.mix_path, ctx.settings) if stem_set else None
    return {
        "run": pages.head(run),
        "sets": [set_view(each, ctx) for each in stem_workflow.sets_for_run(run)],
        "selected": stem_set.name if stem_set else None,
        "diagnosis": diagnosis_view(found) if found else None,
        "models": [
            {"key": model.key, "stems": list(model.stems)} for model in separate.MODELS.values()
        ],
        "default_model": separate.DEFAULT_MODEL,
        "gain_limit_db": rebalancing.MAX_GAIN_DB,
    }


@router.get("/runs/{run_id}/stems")
def stems(run_id: str, ctx: Ctx, set: str | None = None) -> dict[str, Any]:  # noqa: A002
    return stems_page(pipeline.load_run(ctx.paths, run_id), ctx, set)


class Separation(BaseModel):
    model: str = separate.DEFAULT_MODEL


class Comparison(BaseModel):
    set: str


class Rebalance(BaseModel):
    set: str
    gains_db: dict[str, float]
    reference: str | None = None
    mode: str = "matchering"
    target_lufs: float | None = None
    ceiling_dbtp: float | None = None


@router.post("/runs/{run_id}/stems/separate", status_code=202)
def separate_run(run_id: str, asked: Separation, ctx: Ctx) -> dict[str, Any]:
    """Separate the run's bounce with a model. Minutes of work; the first use downloads it."""
    run, paths, runner = pipeline.load_run(ctx.paths, run_id), ctx.paths, ctx.separator
    if asked.model not in separate.MODELS:
        raise HTTPException(422, f"Unknown model '{asked.model}'.")

    def work(progress: Progress) -> dict[str, Any]:
        progress("Separating (the first use of a model downloads it)", 0.1)
        project = projects.open_project(paths, run.mix_path, run.manifest.track.title)
        return {"set": stem_workflow.separate_mix(project, asked.model, runner).name}

    title = f"Separating {run.manifest.track.title}"
    return ctx.jobs.submit("separate", title, work).to_dict()


@router.post("/runs/{run_id}/stems/compare", status_code=202)
def compare_with_reference(run_id: str, asked: Comparison, ctx: Ctx) -> dict[str, Any]:
    """Measure the balance against the genre's default reference, separated the same way."""
    run, settings, runner = pipeline.load_run(ctx.paths, run_id), ctx.settings, ctx.separator
    stem_set = chosen(run, asked.set)
    genre = run.manifest.track.genre
    if stem_set is None or not genre:
        raise HTTPException(422, "This needs a stem set and a track with a genre.")
    reference = library.get(ctx.paths, genre, "default")

    def work(progress: Progress) -> dict[str, Any]:
        progress("Separating the reference the same way", 0.1)
        found = stem_workflow.diagnose(stem_set, run.mix_path, settings, reference, runner=runner)
        return diagnosis_view(found)

    title = f"Stem balance of {run.manifest.track.title} against {reference.name}"
    return ctx.jobs.submit("stem-compare", title, work).to_dict()


@router.post("/stems/import", status_code=202)
def import_stems(
    ctx: Ctx,
    files: Annotated[list[UploadFile], Form()],
    title: Annotated[str, Form()],
    genre: Annotated[str | None, Form()] = None,
    mix: Annotated[UploadFile | None, Form()] = None,
) -> dict[str, Any]:
    """Bring in stems exported from Logic, with the bounce they belong to if there is one."""
    if not title.strip() or len(files) < 2:
        raise HTTPException(422, "Give the track a title and at least two stems.")
    paths, settings = ctx.paths, ctx.settings
    staging = Staging(paths)
    for file in files:
        staging.add(file, into="stems")
    bounce = staging.add(mix) if mix is not None and mix.filename else None

    def work(progress: Progress) -> dict[str, Any]:
        try:
            progress("Lining the stems up", 0.1)
            project, stem_set = stem_workflow.import_logic_stems(
                paths, staging.folder / "stems", title.strip(), genre or None, bounce
            )
            run = pipeline.analyze(
                project.input_path,
                paths,
                settings,
                project.track.genre,
                project.track.title,
                progress,
            )
        finally:
            staging.discard()
        return {"run_id": run.manifest.id, "set": stem_set.name}

    return ctx.jobs.submit(
        "stems-import", f"Importing stems for {title.strip()}", work, staging.discard
    ).to_dict()


@router.post("/runs/{run_id}/stems/rebalance", status_code=202)
def rebalance(run_id: str, asked: Rebalance, ctx: Ctx) -> dict[str, Any]:
    """Apply per-stem gains and master the result as a new run of the same track."""
    run, paths, settings = pipeline.load_run(ctx.paths, run_id), ctx.paths, ctx.settings
    stem_set = chosen(run, asked.set)
    if stem_set is None:
        raise HTTPException(422, "This run has no stems.")
    if asked.mode == "matchering" and not asked.reference:
        raise HTTPException(422, "Choose a reference to match to.")
    track = run.manifest.track
    options = MasterOptions(
        asked.reference or "",
        settings.targets.lufs_i if asked.target_lufs is None else asked.target_lufs,
        settings.targets.true_peak_dbtp if asked.ceiling_dbtp is None else asked.ceiling_dbtp,
        genre=track.genre,
        title=track.title,
        mode=asked.mode,
    )
    gains = {name: gain for name, gain in asked.gains_db.items() if gain != 0}

    def work(progress: Progress) -> dict[str, Any]:
        rebalanced, mastered = stem_workflow.rebalance_and_master(
            paths, settings, stem_set, gains, options, progress=progress
        )
        return {
            "run_id": mastered.manifest.id,
            "trim_db": rebalanced.trim_db,
            "separated": stem_set.separated,
        }

    return ctx.jobs.submit("rebalance", f"Rebalancing {track.title}", work).to_dict()
