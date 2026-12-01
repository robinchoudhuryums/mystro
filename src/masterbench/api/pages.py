"""Pieces of a run that more than one screen shows: its heading, sources, sections, findings."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from masterbench import views
from masterbench.api.context import Context
from masterbench.master.pipeline import RunResult
from masterbench.references import library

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


def reference_file(run: RunResult, ctx: Context) -> tuple[Path | None, str]:
    """Where the run's reference can be played from now, or why it cannot be.

    The run remembers its reference by the path it had. The data folder may have been
    moved since, or opened on another machine, so a reference that is not where it was is
    looked for in the library by its content.
    """
    report = run.reports["reference"]
    stored = Path(report.source_path)
    if stored.is_file() and ctx.inside(stored):
        return stored, ""
    kept = next(
        (ref for ref in library.list_references(ctx.paths) if ref.report.sha256 == report.sha256),
        None,
    )
    if kept is not None and kept.path.is_file():
        return kept.path, ""
    if stored.is_file():
        return None, (
            f"{stored.name} is outside the MasterBench folder, and the app only plays files "
            "inside it. Add it to the library to hear it here"
        )
    return None, f"{stored.name} is no longer in the library"


def listen(run: RunResult, ctx: Context) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """What this run puts in the player, with the loudness needed to level-match, and what
    it cannot put there and why."""
    found: list[tuple[str, str, Path | None, str]] = [("mix", "Mix", run.mix_path, "")]
    if "master_24" in run.manifest.outputs:
        found.append(("master", "Master", run.output("master_24"), ""))
    if "reference" in run.reports:
        found.append(("reference", "Reference", *reference_file(run, ctx)))
    playable, missing = [], []
    for role, label, path, reason in found:
        if path is not None and not path.is_file():
            path, reason = None, f"{path.name} is missing from the project"
        if path is None:
            missing.append({"id": role, "label": label, "reason": reason})
            continue
        playable.append(
            {
                "id": role,
                "label": label,
                "url": ctx.file_url(path),
                "lufs": round(run.reports[role].loudness.lufs_i, 2),
            }
        )
    return playable, missing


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
