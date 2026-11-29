"""Audio for the player, straight from the data root and from nowhere else."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from masterbench.api.context import Ctx

router = APIRouter(prefix="/api/files")


@router.get("/{relative:path}")
def audio(relative: str, ctx: Ctx) -> FileResponse:
    return FileResponse(ctx.audio_path(relative), headers={"Cache-Control": "no-store"})
