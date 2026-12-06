"""What the app shell needs to know about this install, and a check that it works."""

from __future__ import annotations

from importlib import metadata
from typing import Any

from fastapi import APIRouter

from masterbench import doctor
from masterbench.api.context import Ctx
from masterbench.config import DEFAULT_GENRES

router = APIRouter(prefix="/api")


@router.get("/system")
def system(ctx: Ctx) -> dict[str, Any]:
    settings = ctx.settings
    return {
        "version": metadata.version("masterbench"),
        "data_root": str(ctx.paths.root),
        "synced": ctx.paths.synced,
        "genres": list(DEFAULT_GENRES),
        "default_genre": settings.default_genre,
        "targets": {
            "lufs": settings.targets.lufs_i,
            "true_peak_dbtp": settings.targets.true_peak_dbtp,
        },
    }


@router.post("/system/check", status_code=202)
def check(ctx: Ctx) -> dict[str, Any]:
    """The checks of `masterbench doctor`, as a job: one stage for each, then the rows."""
    paths, settings = ctx.paths, ctx.settings

    def work(progress: doctor.Progress) -> dict[str, Any]:
        rows = doctor.run(paths, settings, progress=progress)
        return {"checks": [row.to_dict() for row in rows], "failed": doctor.failed(rows)}

    return ctx.jobs.submit("self-check", "Checking this install", work).to_dict()
