"""The Library screen: references by genre, target curves, chains and speaker profiles."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Form, UploadFile
from pydantic import BaseModel

from masterbench import audio_io, index
from masterbench.api.context import Context, Ctx
from masterbench.api.jobs import Progress
from masterbench.api.uploads import Staging
from masterbench.master import chain, presets
from masterbench.preview import speakers
from masterbench.references import library, target_curve
from masterbench.references.library import Reference
from masterbench.vocal import mix_assistant
from masterbench.vocal import presets as tuning_presets

router = APIRouter(prefix="/api/library")


def reference_view(ref: Reference) -> dict[str, Any]:
    loud = ref.report.loudness
    musical = ref.report.musical
    return {
        "genre": ref.genre,
        "name": ref.name,
        "spec": ref.spec,
        "is_default": ref.is_default,
        "lufs": round(loud.lufs_i, 1),
        "true_peak_dbtp": round(loud.true_peak_dbtp, 1),
        "tempo_bpm": round(musical.tempo_bpm) if musical else None,
        "key": musical.key if musical else None,
        "notes": ref.notes,
        "quality": ref.quality.badge if ref.quality else None,
        "issues": [flag.message for flag in ref.quality.issues] if ref.quality else [],
        "usable_for_curves": ref.quality.usable_for_curves if ref.quality else True,
    }


def library_page(ctx: Context) -> dict[str, Any]:
    paths = ctx.paths
    genres = []
    for genre in library.genres(paths):
        refs = sorted(
            library.list_references(paths, genre), key=lambda r: (not r.is_default, r.name)
        )
        curve = target_curve.load(paths, genre)
        genres.append(
            {
                "name": genre,
                "references": [reference_view(ref) for ref in refs],
                "curve": {"references": len(curve.references), "created_at": curve.created_at}
                if curve
                else None,
            }
        )
    return {
        "genres": genres,
        "pick_closest": ctx.settings.default_reference == library.AUTO,
        "chains": [
            {"name": name, "summary": chain_summary(paths, name)} for name in presets.names(paths)
        ],
        "vocal_chains": mix_assistant.chain_names(paths),
        "tuning_styles": tuning_presets.names(paths),
        "speakers": [
            {"name": profile.name, "label": profile.label, "description": profile.description}
            for profile in speakers.profiles(paths).values()
        ],
        "speaker_notice": speakers.NOTICE,
    }


def chain_summary(paths: Any, name: str) -> str:
    """The modules of a chain, in order, as a short line."""
    preset = presets.get(paths, name)
    kinds = [module.type for module in preset.modules]
    return ", ".join(kinds) if kinds else "empty"


def reindex(ctx: Context) -> None:
    with index.open_index(ctx.paths) as conn:
        index.sync_references(conn, ctx.paths)


@router.get("")
def overview(ctx: Ctx) -> dict[str, Any]:
    return library_page(ctx)


@router.post("/references", status_code=202)
def add_reference(
    ctx: Ctx,
    file: Annotated[UploadFile, Form()],
    genre: Annotated[str, Form()],
    notes: Annotated[str, Form()] = "",
    make_default: Annotated[bool, Form()] = False,
) -> dict[str, Any]:
    """Copy a reference track into a genre and measure it. Lossy files are allowed, and flagged."""
    paths, settings = ctx.paths, ctx.settings
    staging = Staging(paths)
    source = staging.add(file, audio_io.AUDIO_EXTENSIONS)

    def work(progress: Progress) -> dict[str, Any]:
        try:
            progress("Measuring the reference", 0.2)
            added = library.add(paths, source, genre.strip(), settings, notes, make_default)
        finally:
            staging.discard()
        reindex(ctx)
        return reference_view(added)

    return ctx.jobs.submit(
        "reference", f"Adding {source.name} to {genre}", work, staging.discard
    ).to_dict()


@router.delete("/references/{genre}/{name}")
def remove_reference(genre: str, name: str, ctx: Ctx) -> dict[str, Any]:
    library.remove(ctx.paths, genre, name)
    reindex(ctx)
    return {"removed": f"{genre}/{name}"}


@router.put("/references/{genre}/{name}/default")
def make_default(genre: str, name: str, ctx: Ctx) -> dict[str, Any]:
    library.set_default(ctx.paths, genre, name)
    reindex(ctx)
    return {"default": f"{genre}/{name}"}


@router.post("/curves/{genre}", status_code=202)
def build_curve(genre: str, ctx: Ctx) -> dict[str, Any]:
    """Build the genre's target curve from its usable references."""
    paths = ctx.paths

    def work(progress: Progress) -> dict[str, Any]:
        progress("Building the curve", 0.3)
        curve = target_curve.build(paths, genre)
        return {"genre": curve.genre, "references": len(curve.references)}

    return ctx.jobs.submit("curve", f"Target curve for {genre}", work).to_dict()


class ChainText(BaseModel):
    toml: str


class PluginCapture(BaseModel):
    """A chain being edited, and the plugin to add to the end of it."""

    toml: str = ""
    path: str
    plugin_name: str | None = None


@router.get("/chains/{name}")
def get_chain(name: str, ctx: Ctx) -> dict[str, Any]:
    return {"name": name, "toml": presets.text(ctx.paths, name)}


@router.put("/chains/{name}")
def save_chain(name: str, asked: ChainText, ctx: Ctx) -> dict[str, Any]:
    """Save a chain as TOML. It is checked first; a chain that would not load is refused."""
    saved = presets.save_text(ctx.paths, name, asked.toml)
    return {"name": saved.name, "toml": presets.text(ctx.paths, saved.name)}


@router.get("/plugins")
def plugins(ctx: Ctx) -> list[dict[str, Any]]:
    """VST3 and Audio Unit plugins found in the usual folders."""
    return [
        {"path": str(found.path), "format": found.format, "names": list(found.names)}
        for found in chain.scan_plugins()
    ]


@router.post("/plugins/capture")
def capture_plugin(asked: PluginCapture, ctx: Ctx) -> dict[str, Any]:
    """Load a plugin and append it, with its current settings, to a chain being edited."""
    current = presets.from_toml(asked.toml, "draft")
    module = chain.capture_plugin(Path(asked.path.strip()).expanduser(), asked.plugin_name or None)
    draft = chain.ChainPreset("draft", current.description, (*current.modules, module))
    return {"toml": presets.to_toml(draft)}
