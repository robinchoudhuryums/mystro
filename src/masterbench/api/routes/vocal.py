"""The Vocal screens: pitch report, tuning with hand edits, and the vocal mix assistant."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Form, HTTPException, UploadFile
from pydantic import BaseModel

from masterbench import views
from masterbench.api.context import Context, Ctx
from masterbench.api.jobs import Progress
from masterbench.api.uploads import Staging
from masterbench.master import pipeline
from masterbench.references import library
from masterbench.stems import separate
from masterbench.vocal import mix_assistant, presets, scales, tuning, workflow
from masterbench.vocal.mix_assistant import MixOptions, VocalMix
from masterbench.vocal.tuning import NoteEdit, TuningSettings
from masterbench.vocal.workflow import Tuned, VocalSource

router = APIRouter(prefix="/api/vocal")

MIX_FILES = {
    "mix": "Mix before mastering",
    "lead_vocal": "Processed lead vocal, for Logic",
    "instrumental": "Instrumental with room made, for Logic",
    "adlibs": "Ad-libs and backing vocals, placed",
}


def source_view(source: VocalSource) -> dict[str, Any]:
    return {
        "id": source.id,
        "track": source.track.slug,
        "title": source.track.title,
        "label": source.label,
        "kind": source.kind,
        "created_at": source.created_at,
    }


def tuned_view(version: Tuned, source: VocalSource, ctx: Context) -> dict[str, Any]:
    preview = version.preview_file
    return {
        "id": version.id,
        "label": version.label,
        "created_at": version.created_at,
        "settings": version.settings.to_dict(),
        "notes": version.notes,
        "corrected": version.corrected,
        "largest_cents": version.largest_cents,
        "before": version.before,
        "after": version.after,
        "lufs": version.lufs,
        "url": ctx.file_url(source.folder / version.file),
        "preview_url": ctx.file_url(source.folder / preview) if preview else None,
        "flags": [views.flag_view(flag) for flag in version.flags],
    }


def preset_views(ctx: Context) -> list[dict[str, Any]]:
    found = [presets.get(ctx.paths, name) for name in presets.names(ctx.paths)]
    return [
        {
            "name": preset.name,
            "description": preset.description,
            "settings": preset.settings("C major").to_dict(),
        }
        for preset in found
    ]


def listen(source: VocalSource, ctx: Context) -> list[dict[str, Any]]:
    """Everything of this vocal there is to hear, for the player."""
    found = workflow.candidates(source) + workflow.mix_candidates(source)
    return [
        {"id": c["id"], "label": c["label"], "url": ctx.file_url(c["path"]), "lufs": c["lufs"]}
        for c in found
    ]


def vocal_page(source: VocalSource, ctx: Context) -> dict[str, Any]:
    found = workflow.stored_report(source)
    edits = workflow.read_edits(source)
    return {
        "source": source_view(source),
        "report": found.to_dict() if found else None,
        "edits": {str(index): asdict(edit) for index, edit in edits.items()},
        "tuned": [tuned_view(v, source, ctx) for v in reversed(workflow.tuned_versions(source))],
        "sources": listen(source, ctx),
    }


def unopened_stems(ctx: Context, seen: set[Path]) -> list[dict[str, str]]:
    """Tracks whose stems hold one vocal that has not been brought in yet."""
    found = []
    for project_dir in sorted(ctx.paths.projects.glob("*/")):
        for stem_set in separate.list_sets(project_dir):
            vocals = [stem_set.path(name) for name in stem_set.by_role("vocals")]
            if len(vocals) == 1 and vocals[0] not in seen:
                kind = "separated" if stem_set.separated else "from Logic"
                found.append({"track": project_dir.name, "label": f"vocal stem, {kind}"})
                break
    return found


def load(ctx: Context, track: str, folder: str) -> VocalSource:
    source = workflow.load_source(ctx.paths, f"{track}/{folder}", missing_ok=True)
    if source is None:
        raise LookupError(f"no vocal {track}/{folder}")
    return source


@router.get("")
def overview(ctx: Ctx) -> dict[str, Any]:
    sources = workflow.list_sources(ctx.paths)
    return {
        "sources": [source_view(source) for source in sources],
        "stems": unopened_stems(ctx, {source.path for source in sources}),
        "presets": preset_views(ctx),
        "default_preset": presets.DEFAULT,
        "engines": list(tuning.ENGINES),
        "scales": list(scales.SCALES),
    }


@router.post("/open", status_code=202)
def open_source(
    ctx: Ctx,
    file: Annotated[UploadFile | None, Form()] = None,
    title: Annotated[str | None, Form()] = None,
    full_mix: Annotated[bool, Form()] = False,
    stems_track: Annotated[str | None, Form()] = None,
) -> dict[str, Any]:
    """Bring a vocal in: a dry file, a full mix to take the vocal out of, or a track's stem."""
    paths, settings, runner = ctx.paths, ctx.settings, ctx.separator
    name = (title or "").strip() or None
    staging = Staging(paths)
    upload = staging.add(file) if file is not None and file.filename else None
    if upload is None and not stems_track:
        raise HTTPException(422, "Choose a vocal file first.")

    def work(progress: Progress) -> dict[str, Any]:
        try:
            if upload is not None and full_mix:
                progress("Analyzing the mix for its key", 0.1)
                pipeline.analyze(upload, paths, settings, None, name)
                progress("Separating the vocal (this takes a while)", 0.3)
                source = workflow.separate_vocal(paths, upload, name, runner=runner)
            elif upload is not None:
                progress("Bringing the vocal in", 0.3)
                source = workflow.open_vocal(paths, upload, name)
            else:
                source = workflow.from_stems(paths, stems_track or "")
        finally:
            staging.discard()
        return {"source_id": source.id}

    return ctx.jobs.submit("vocal-open", "Bringing a vocal in", work, staging.discard).to_dict()


class ReportRequest(BaseModel):
    key: str | None = None
    scale: str | None = None
    custom_notes: list[str] = []


class EditsRequest(BaseModel):
    edits: dict[int, NoteEdit]


class TuneRequest(BaseModel):
    """A style to start from, and whichever of its settings to change."""

    preset: str = presets.DEFAULT
    label: str | None = None
    key: str | None = None
    scale: str | None = None
    custom_notes: list[str] = []
    retune_ms: float | None = None
    humanize: float | None = None
    amount: float | None = None
    preserve_formants: bool | None = None
    formant_shift: float | None = None
    note_hold: bool | None = None
    engine: str | None = None


class PresetRequest(BaseModel):
    name: str
    settings: dict[str, Any]


@router.get("/sources/{track}/{folder}")
def get_source(track: str, folder: str, ctx: Ctx) -> dict[str, Any]:
    return vocal_page(load(ctx, track, folder), ctx)


@router.post("/sources/{track}/{folder}/report", status_code=202)
def check_pitch(track: str, folder: str, asked: ReportRequest, ctx: Ctx) -> dict[str, Any]:
    """Measure the vocal against a key. Reads only; the file is not changed."""
    source, paths = load(ctx, track, folder), ctx.paths

    def work(progress: Progress) -> dict[str, Any]:
        progress("Tracking pitch", 0.3)
        found = workflow.report(source, paths, asked.key, asked.scale, tuple(asked.custom_notes))
        return found.to_dict()

    return ctx.jobs.submit("pitch-report", f"Pitch of {source.label}", work).to_dict()


@router.put("/sources/{track}/{folder}/edits")
def save_edits(track: str, folder: str, asked: EditsRequest, ctx: Ctx) -> dict[str, Any]:
    saved = workflow.write_edits(load(ctx, track, folder), asked.edits)
    return {"edits": {str(index): asdict(edit) for index, edit in saved.items()}}


def tuning_settings(ctx: Context, asked: TuneRequest, key: str) -> TuningSettings:
    base = presets.get(ctx.paths, asked.preset).settings(asked.key or key).to_dict()
    changed = asked.model_dump(exclude={"preset", "label", "key"}, exclude_none=True)
    if not asked.custom_notes:
        changed.pop("custom_notes", None)
    return TuningSettings.from_dict({**base, **changed})


@router.post("/sources/{track}/{folder}/tune", status_code=202)
def tune(track: str, folder: str, asked: TuneRequest, ctx: Ctx) -> dict[str, Any]:
    """Write a tuned copy. The key is the one asked for, else the report's."""
    source, paths = load(ctx, track, folder), ctx.paths

    def work(progress: Progress) -> dict[str, Any]:
        found = workflow.stored_report(source)
        if found is None:
            progress("Tracking pitch", 0.2)
            found = workflow.report(source, paths, asked.key)
        progress("Tuning", 0.5)
        wanted = tuning_settings(ctx, asked, found.key)
        label = asked.label or asked.preset.capitalize()
        return tuned_view(workflow.tune(source, wanted, label=label), source, ctx)

    return ctx.jobs.submit("tune", f"Tuning {source.label}", work).to_dict()


@router.post("/sources/{track}/{folder}/benchmark", status_code=202)
def benchmark(track: str, folder: str, asked: ReportRequest, ctx: Ctx) -> dict[str, Any]:
    """Tune with both engines under each style, for a blind comparison."""
    source, paths = load(ctx, track, folder), ctx.paths

    def work(progress: Progress) -> dict[str, Any]:
        progress("Tuning with each engine and style", 0.1)
        found = workflow.stored_report(source) or workflow.report(source, paths, asked.key)
        rows = workflow.benchmark(source, paths, asked.key or found.key, asked.scale)
        return {"rows": [asdict(row) for row in rows]}

    return ctx.jobs.submit("benchmark", f"Comparing engines on {source.label}", work).to_dict()


@router.post("/sources/{track}/{folder}/external", status_code=201)
def add_external(
    track: str,
    folder: str,
    ctx: Ctx,
    file: Annotated[UploadFile, Form()],
    label: Annotated[str, Form()],
) -> dict[str, Any]:
    """Add the same vocal tuned elsewhere (Waves, Flex Pitch), to compare blind."""
    source = load(ctx, track, folder)
    if not label.strip():
        raise HTTPException(422, "Say what made this version.")
    staging = Staging(ctx.paths)
    try:
        workflow.add_external(source, staging.add(file), label.strip())
    finally:
        staging.discard()
    return {"sources": listen(source, ctx)}


@router.post("/presets", status_code=201)
def save_preset(asked: PresetRequest, ctx: Ctx) -> dict[str, Any]:
    wanted = TuningSettings.from_dict({"key": "C major", **asked.settings})
    presets.save(ctx.paths, presets.from_settings(asked.name.strip(), wanted, "Saved in the app."))
    return {"presets": preset_views(ctx)}


def mix_view(result: VocalMix, ctx: Context) -> dict[str, Any]:
    files = [
        {"name": name, "label": MIX_FILES.get(name, name), "url": ctx.file_url(result.path(name))}
        for name in result.files
    ]
    return {
        "id": result.id,
        "run_id": result.run.manifest.id,
        "mastered": result.mastered,
        "target_db": result.target_db,
        "target_source": result.target_source,
        "fader_db": result.fader_db,
        "ride_range_db": list(result.ride_range_db),
        "sections": [asdict(section) for section in result.sections],
        "final_ratio_db": result.final_ratio_db,
        "reference_ratio_db": result.reference_ratio_db,
        "input_trim_db": result.input_trim_db,
        "corrective_cuts": result.corrective_cuts,
        "deess": result.deess,
        "carve": result.carve,
        "tempo_bpm": result.tempo_bpm,
        "delay_ms": result.delay_ms,
        "trim_db": result.trim_db,
        "preview_quality": result.preview_quality,
        "flags": [views.flag_view(flag) for flag in result.flags],
        "files": files,
    }


def stored_mix_view(found: mix_assistant.StoredMix, ctx: Context) -> dict[str, Any]:
    try:
        run = pipeline.load_run(ctx.paths, found.run_id)
    except LookupError:
        run = None
    return {
        "id": found.id,
        "run_id": run.manifest.id if run else None,
        "title": run.manifest.track.title if run else found.folder.parent.parent.name,
        "created_at": run.manifest.created_at if run else None,
        "mastered": bool(run and run.manifest.outputs),
        "chain": found.chain,
        "target_db": found.result["target_db"],
        "final_ratio_db": found.result["final_vocal_to_instrumental_db"],
        "files": [
            {
                "name": name,
                "label": MIX_FILES.get(name, name),
                "url": ctx.file_url(found.path(name)),
            }
            for name in found.files
        ],
    }


@router.get("/mixes")
def mixes(ctx: Ctx, limit: int = 5) -> list[dict[str, Any]]:
    """Vocal mixes already made, newest first, with the files each wrote for Logic."""
    kept = mix_assistant.stored(ctx.paths)[: max(1, min(limit, 50))]
    return [stored_mix_view(found, ctx) for found in kept]


@router.get("/mix/choices")
def mix_choices(ctx: Ctx) -> dict[str, Any]:
    chains = [
        mix_assistant.get_chain(ctx.paths, name) for name in mix_assistant.chain_names(ctx.paths)
    ]
    tuned = [
        {"id": f"{source.id}/{version.id}", "label": f"{source.track.title}: {version.label}"}
        for source in workflow.list_sources(ctx.paths)
        for version in reversed(workflow.tuned_versions(source))
    ]
    return {
        "chains": [{"name": chain.name, "description": chain.description} for chain in chains],
        "default_chain": mix_assistant.DEFAULT_CHAIN,
        "adlib_presets": list(mix_assistant.ADLIB_PRESETS),
        "genres": library.genres(ctx.paths),
        "genre_targets_db": mix_assistant.GENRE_TARGET_DB,
        "default_target_db": mix_assistant.FALLBACK_TARGET_DB,
        "tuned": tuned,
    }


def tuned_file(ctx: Context, tuned_id: str) -> Path:
    """The file of a tuned version named as '<track>/<vocal>/<tuned id>'."""
    track, folder, version_id = (tuned_id.split("/") + ["", ""])[:3]
    source = load(ctx, track, folder)
    match = next((v for v in workflow.tuned_versions(source) if v.id == version_id), None)
    if match is None:
        raise LookupError(f"no tuned version {tuned_id}")
    return source.folder / match.file


@router.post("/mix", status_code=202)
def start_mix(
    ctx: Ctx,
    instrumental: Annotated[UploadFile, Form()],
    vocal: Annotated[UploadFile | None, Form()] = None,
    tuned: Annotated[str | None, Form()] = None,
    adlibs: Annotated[list[UploadFile] | None, Form()] = None,
    title: Annotated[str | None, Form()] = None,
    genre: Annotated[str | None, Form()] = None,
    chain: Annotated[str, Form()] = mix_assistant.DEFAULT_CHAIN,
    target_db: Annotated[float | None, Form()] = None,
    max_ride_db: Annotated[float, Form()] = 6.0,
    carve_db: Annotated[float, Form()] = 3.0,
    duck_db: Annotated[float, Form()] = 0.0,
    adlib_preset: Annotated[str, Form()] = "tucked",
    by_curve: Annotated[bool, Form()] = False,
) -> dict[str, Any]:
    """Mix a dry vocal into an instrumental and master it as a run of the track.

    Mix notes are not asked for here: the mix does not exist yet, so there is nothing to
    preview. They are asked for on the finished run, like any other.
    """
    paths, settings = ctx.paths, ctx.settings
    options = MixOptions(
        chain=chain,
        title=(title or "").strip() or None,
        genre=genre or None,
        target_db=target_db,
        max_ride_db=max_ride_db,
        carve_db=carve_db,
        duck_db=duck_db,
        adlib_preset=adlib_preset,
        by_curve=by_curve,
    )
    staging = Staging(paths)
    if vocal is not None and vocal.filename:
        lead = staging.add(vocal, into="vocal")
    elif tuned:
        lead = tuned_file(ctx, tuned)
    else:
        raise HTTPException(422, "Choose a vocal first.")
    beat = staging.add(instrumental, into="beat")
    extra = [staging.add(file, into="adlibs") for file in adlibs or [] if file.filename]

    def work(progress: Progress) -> dict[str, Any]:
        try:
            result = mix_assistant.mix(paths, settings, lead, beat, options, extra, progress)
        finally:
            staging.discard()
        return mix_view(result, ctx)

    return ctx.jobs.submit(
        "vocal-mix", f"Mixing {lead.name} into {beat.name}", work, staging.discard
    ).to_dict()
