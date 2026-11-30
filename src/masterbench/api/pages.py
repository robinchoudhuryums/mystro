"""Pieces of a run that more than one screen shows: its heading, sources, sections, findings."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from masterbench import views
from masterbench.api.context import Context
from masterbench.master.pipeline import RunResult

FINDING_ROLES = ("master", "mix")


def head(run: RunResult) -> dict[str, Any]:
    """What every screen needs to name a run."""
    manifest = run.manifest
    return {
        "id": manifest.id,
        "track": manifest.track.slug,
        "title": manifest.track.title,
        "genre": manifest.track.genre,
        "kind": manifest.kind,
        "created_at": manifest.created_at,
    }


def sources(run: RunResult, ctx: Context) -> list[dict[str, Any]]:
    """What this run puts in the player, with the loudness needed to level-match."""
    found = [("mix", "Mix", run.mix_path)]
    if "master_24" in run.manifest.outputs:
        found.append(("master", "Master", run.output("master_24")))
    if "reference" in run.reports:
        found.append(("reference", "Reference", Path(run.reports["reference"].source_path)))
    return [
        {
            "id": role,
            "label": label,
            "url": ctx.file_url(path),
            "lufs": round(run.reports[role].loudness.lufs_i, 2),
        }
        for role, label, path in found
    ]


def sections(run: RunResult) -> list[dict[str, Any]]:
    found = run.reports["mix"].sections
    return [
        {
            "label": part.label,
            "kind": part.kind,
            "start_s": part.start_s,
            "end_s": part.end_s,
            "lufs": round(part.lufs, 1),
        }
        for part in (found.items if found else [])
    ]


def findings(run: RunResult) -> list[dict[str, Any]]:
    """Flags on the master and the mix, each marked with which of the two it is about."""
    return [
        {**flag, "role": role}
        for role in FINDING_ROLES
        if role in run.reports
        for flag in views.summarize(run.reports[role], detail=False)["flags"]
    ]
