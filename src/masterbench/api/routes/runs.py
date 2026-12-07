"""Runs for the Master screen: what can be chosen, starting a master, and reading one back."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Form, HTTPException, UploadFile
from pydantic import BaseModel

from masterbench import audio_io, blind, index, views
from masterbench.analysis.report import analyze_audio
from masterbench.api import pages, uploads
from masterbench.api.context import Context, Ctx
from masterbench.api.jobs import Progress
from masterbench.master import pipeline, presets
from masterbench.master.pipeline import MasterOptions, RunResult
from masterbench.references import library, suggest, target_curve

router = APIRouter(prefix="/api")

FILE_LABELS = {"master_24": "Master, 24-bit WAV", "master_16": "Master, 16-bit WAV, dithered"}


def choices(ctx: Context) -> dict[str, Any]:
    """Genres with their references, default first, and what an unnamed reference means."""
    paths, settings = ctx.paths, ctx.settings
    genres = []
    for genre in library.genres(paths):
        refs = sorted(
            library.list_references(paths, genre), key=lambda r: (not r.is_default, r.name)
        )
        genres.append(
            {
                "name": genre,
                "references": [
                    {
                        "spec": ref.spec,
                        "name": ref.name,
                        "is_default": ref.is_default,
                        "lufs": round(ref.report.loudness.lufs_i, 1),
                        "quality": ref.quality.badge if ref.quality else None,
                    }
                    for ref in refs
                ],
                "closest": f"{genre}/{library.AUTO}",
                "has_curve": target_curve.load(paths, genre) is not None,
            }
        )
    names = [genre["name"] for genre in genres]
    default = settings.default_genre if settings.default_genre in names else None
    return {
        "genres": genres,
        "default_genre": default or (names[0] if names else None),
        "prefer_closest": settings.default_reference == library.AUTO,
        "targets": {
            "lufs": settings.targets.lufs_i,
            "true_peak_dbtp": settings.targets.true_peak_dbtp,
        },
        "chains": presets.names(paths),
    }


def reference_used(run: RunResult) -> dict[str, Any] | None:
    used = run.manifest.settings
    if "reference" not in used:
        return None
    picked = used.get("reference_choice")
    spec = used["reference"]["spec"]
    name = lambda spec: spec.rsplit("/", 1)[-1]  # noqa: E731
    return {
        "spec": spec,
        "name": name(spec),
        "picked": picked is not None,
        "why": picked["why"] if picked else None,
        "similarity": picked["similarity"] if picked else None,
        "others": [
            {"name": name(other["reference"]), "similarity": other["similarity"]}
            for other in (picked["others"] if picked else [])
        ],
    }


def run_page(run: RunResult, ctx: Context) -> dict[str, Any]:
    """One run as the Master screen shows it. The numbers come from `views.run_summary`."""
    summary = views.run_summary(run, detail=True)
    analyses = summary["analyses"]
    listed, missing = pages.listen(run, ctx)
    return {
        "id": summary["run_id"],
        "track": summary["track"],
        "title": summary["title"],
        "genre": summary["genre"],
        "kind": summary["kind"],
        "created_at": summary["created_at"],
        "duration_s": analyses["mix"]["duration_s"],
        "key": analyses["mix"].get("key"),
        "tempo_bpm": analyses["mix"].get("tempo_bpm"),
        "target_lufs": summary["target_lufs"],
        "ceiling_dbtp": summary["ceiling_dbtp"],
        "loudness": {
            role: {
                "lufs": found["lufs_i"],
                "true_peak_dbtp": found["true_peak_dbtp"],
                "lra": found["lra"],
                "crest_db": found["crest_db"],
            }
            for role, found in analyses.items()
        },
        "limiter_db": run.manifest.stats.get("max_reduction_db"),
        "reference": reference_used(run),
        "sources": listed,
        "unavailable": missing,
        "selected": "master" if any(source["id"] == "master" for source in listed) else "mix",
        "sections": pages.sections(run),
        "findings": pages.findings(run),
        "files": [
            {
                "name": name,
                "label": FILE_LABELS.get(name, name),
                "url": ctx.file_url(run.output(name)),
            }
            for name in run.manifest.outputs
        ],
    }


class Bounce:
    """Where a job reads its mix from: a fresh upload, or a bounce an earlier run brought in."""

    def __init__(self, ctx: Context, file: UploadFile | None, run_id: str | None) -> None:
        self.folder: Path | None = None
        if file is not None and file.filename:
            name = Path(file.filename).name
            if Path(name).suffix.lower() not in audio_io.LOSSLESS_EXTENSIONS:
                kinds = ", ".join(sorted(audio_io.LOSSLESS_EXTENSIONS))
                raise HTTPException(422, f"{name} is not a lossless audio file ({kinds}).")
            self.folder = uploads.new_folder(ctx.paths)
            self.folder.mkdir(parents=True)
            self.path = self.folder / name
            with self.path.open("wb") as out:
                shutil.copyfileobj(file.file, out)
            if audio_io.holds_lossy(self.path):
                self.discard()
                raise uploads.lossy_inside(name)
        elif run_id:
            self.path = pipeline.load_run(ctx.paths, run_id).mix_path
        else:
            raise HTTPException(422, "Choose a bounce first.")

    def discard(self) -> None:
        """Remove the upload. The engine has copied it into the track's project by now."""
        if self.folder is not None:
            shutil.rmtree(self.folder, ignore_errors=True)


Upload = Annotated[UploadFile | None, Form()]
Text = Annotated[str | None, Form()]
Number = Annotated[float | None, Form()]


@router.get("/master/choices")
def master_choices(ctx: Ctx) -> dict[str, Any]:
    return choices(ctx)


@router.post("/master/suggest", status_code=202)
def suggest_references(
    ctx: Ctx, file: Upload = None, run_id: Text = None, genre: Text = None
) -> dict[str, Any]:
    """Measure a bounce and rank the genre's references by how close they sit to it."""
    if not genre:
        raise HTTPException(422, "Choose a genre first.")
    references = library.list_references(ctx.paths, genre)
    if not references:
        raise HTTPException(422, f"There are no references in {genre} to compare with.")
    settings = ctx.settings
    bounce = Bounce(ctx, file, run_id)

    def work(progress: Progress) -> dict[str, Any]:
        try:
            progress("Measuring the bounce", 0.2)
            audio, info = audio_io.load(bounce.path)
            report = analyze_audio(audio, info, bounce.path, "reference", settings)
        finally:
            bounce.discard()
        return {
            "suggestions": [
                {
                    "spec": found.reference.spec,
                    "name": found.reference.name,
                    "why": found.why or "nearest overall",
                    "similarity": round(found.similarity, 2),
                }
                for found in suggest.suggest(report, references)
            ]
        }

    title = f"References close to {bounce.path.name}"
    return ctx.jobs.submit("suggest", title, work, bounce.discard).to_dict()


@router.post("/master", status_code=202)
def start_master(
    ctx: Ctx,
    file: Upload = None,
    run_id: Text = None,
    genre: Text = None,
    reference: Text = None,
    mode: Annotated[str, Form()] = "matchering",
    target_lufs: Number = None,
    ceiling_dbtp: Number = None,
    pre_chain: Text = None,
    post_chain: Text = None,
) -> dict[str, Any]:
    if mode not in ("matchering", "curve"):
        raise HTTPException(422, f"Unknown way to match: {mode}.")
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
    bounce = Bounce(ctx, file, run_id)

    def work(progress: Progress) -> dict[str, Any]:
        try:
            result = pipeline.master(bounce.path, options, paths, settings, progress)
        finally:
            bounce.discard()
        return {"run_id": result.manifest.id}

    return ctx.jobs.submit(
        "master", f"Mastering {bounce.path.name}", work, bounce.discard
    ).to_dict()


@router.post("/analyze", status_code=202)
def start_analysis(
    ctx: Ctx, file: Upload = None, run_id: Text = None, genre: Text = None
) -> dict[str, Any]:
    paths, settings = ctx.paths, ctx.settings
    bounce = Bounce(ctx, file, run_id)

    def work(progress: Progress) -> dict[str, Any]:
        try:
            result = pipeline.analyze(
                bounce.path, paths, settings, genre or None, progress=progress
            )
        finally:
            bounce.discard()
        return {"run_id": result.manifest.id}

    return ctx.jobs.submit(
        "analyze", f"Analyzing {bounce.path.name}", work, bounce.discard
    ).to_dict()


@router.get("/runs")
def recent_runs(ctx: Ctx, limit: int = 30) -> list[dict[str, Any]]:
    with index.open_index(ctx.paths) as conn:
        rows = index.recent_runs(conn, limit=max(1, min(limit, 200)))
    return [
        {
            "id": row["id"],
            "title": row["title"],
            "kind": row["kind"],
            "created_at": row["created_at"],
            "genre": row["genre"],
        }
        for row in rows
    ]


@router.get("/runs/{run_id}")
def get_run(run_id: str, ctx: Ctx) -> dict[str, Any]:
    return run_page(pipeline.load_run(ctx.paths, run_id), ctx)


class BlindResult(BaseModel):
    track: str
    candidates: list[dict[str, str]]
    ranking: list[str]
    revealed: dict[str, str]


@router.post("/blind-tests", status_code=201)
def save_blind_test(result: BlindResult, ctx: Ctx) -> dict[str, Any]:
    try:
        test = blind.record(
            ctx.paths, result.track, result.candidates, result.ranking, result.revealed
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with index.open_index(ctx.paths) as conn:
        index.sync_blind_tests(conn, ctx.paths)
    return {"id": test.id, "winner": test.winner}
