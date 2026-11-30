"""Settings the app can change. They are written to settings.toml, the one place they live."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from masterbench import config
from masterbench.api.context import Context, Ctx
from masterbench.notes import mix_notes
from masterbench.references import library

router = APIRouter(prefix="/api/settings")

MCP_COMMAND = 'claude mcp add masterbench -- uv run --project "$PWD" masterbench mcp'
# Where a setting shown flat on the page lives in settings.toml.
NESTED = {"target_lufs": ("targets", "lufs_i"), "ceiling_dbtp": ("targets", "true_peak_dbtp")}


class Change(BaseModel):
    """Any of the settings the page offers. What is left out stays as it is."""

    target_lufs: float | None = Field(None, ge=-30, le=-5)
    ceiling_dbtp: float | None = Field(None, ge=-6, le=0)
    default_genre: str | None = None
    default_reference: Literal["default", "auto"] | None = None
    watch_auto_master: bool | None = None
    notes_model: str | None = None
    notes_monthly_cap_usd: float | None = Field(None, ge=0, le=1000)
    mcp_allow_writes: bool | None = None
    break_interval_min: int | None = Field(None, ge=5, le=240)


def settings_view(ctx: Context) -> dict[str, Any]:
    paths, settings = ctx.paths, ctx.settings
    return {
        "data_root": str(paths.root),
        "inbox": str(paths.inbox),
        "index": str(paths.db),
        "synced": paths.synced,
        "settings_file": str(paths.settings),
        "target_lufs": settings.targets.lufs_i,
        "ceiling_dbtp": settings.targets.true_peak_dbtp,
        "default_genre": settings.default_genre,
        "genres": library.genres(paths),
        "default_reference": settings.default_reference,
        "watch_auto_master": settings.watch_auto_master,
        "notes_model": settings.notes_model,
        "notes_models": list(mix_notes.PRICES),
        "notes_monthly_cap_usd": settings.notes_monthly_cap_usd,
        "notes_spent_usd": round(mix_notes.spent_this_month(paths), 4),
        "notes_key": mix_notes.key_status(),
        "mcp_allow_writes": settings.mcp_allow_writes,
        "mcp_allowed_dirs": list(settings.mcp_allowed_dirs),
        "mcp_command": MCP_COMMAND,
        "break_interval_min": settings.break_interval_min,
        "spl_target_db": settings.spl_target_db,
    }


@router.get("")
def read(ctx: Ctx) -> dict[str, Any]:
    return settings_view(ctx)


@router.put("")
def change(asked: Change, ctx: Ctx) -> dict[str, Any]:
    """Save changes to settings.toml. They apply to this app at once."""
    wanted = asked.model_dump(exclude_none=True)
    if "default_genre" in wanted and wanted["default_genre"] not in library.genres(ctx.paths):
        raise HTTPException(422, f"There is no genre '{wanted['default_genre']}'.")
    if "notes_model" in wanted and wanted["notes_model"] not in mix_notes.PRICES:
        raise HTTPException(422, f"No price is known for the model '{wanted['notes_model']}'.")
    changes: dict[str, Any] = {}
    for name, value in wanted.items():
        if name in NESTED:
            table, key = NESTED[name]
            changes.setdefault(table, {})[key] = float(value)
        else:
            changes[name] = value
    ctx.settings = config.save_settings(ctx.paths, changes)
    return settings_view(ctx)
