"""What the app shell needs to know about this install, and a check that it works."""

from __future__ import annotations

import shutil
import tempfile
from importlib import metadata
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from masterbench import fixtures
from masterbench.analysis.report import analyze_file
from masterbench.api.context import Ctx
from masterbench.api.jobs import Progress
from masterbench.config import DEFAULT_GENRES, Settings

router = APIRouter(prefix="/api")
TOOLS = ("ffmpeg", "rubberband")


def self_check(settings: Settings, progress: Progress) -> dict[str, Any]:
    """Generate a short loop and measure it: proof that the engine runs on this machine."""
    with tempfile.TemporaryDirectory() as folder:
        progress("Writing a test loop", 0.1)
        audio, _ = fixtures.drum_808_loop()
        loop = fixtures.write_wav(Path(folder) / "loop.wav", audio)
        progress("Measuring it", 0.4)
        report = analyze_file(loop, "mix", settings)
    progress("Looking for ffmpeg and Rubber Band", 0.9)
    musical = report.musical
    return {
        "lufs": round(report.loudness.lufs_i, 1),
        "true_peak_dbtp": round(report.loudness.true_peak_dbtp, 1),
        "key": musical.key if musical else None,
        "tempo_bpm": round(musical.tempo_bpm) if musical else None,
        "tools": {tool: shutil.which(tool) is not None for tool in TOOLS},
    }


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
    settings = ctx.settings
    job = ctx.jobs.submit(
        "self-check", "Checking this install", lambda progress: self_check(settings, progress)
    )
    return job.to_dict()
