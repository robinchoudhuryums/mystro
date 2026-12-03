"""Files sent by the page, held in the data root until the job that needs them is done."""

from __future__ import annotations

import logging
import shutil
import time
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

from masterbench import audio_io
from masterbench.config import Paths

log = logging.getLogger(__name__)

# An upload this old belongs to no job still waiting: the app it was sent to has stopped.
STALE_S = 24 * 3600.0


def folder(paths: Paths) -> Path:
    """Where uploads wait, each in a folder of its own."""
    return paths.root / "uploads"


def new_folder(paths: Paths) -> Path:
    return folder(paths) / uuid.uuid4().hex


def sweep(paths: Paths, older_than_s: float = STALE_S) -> int:
    """Remove uploads an earlier run of the app left behind, and say how many.

    A job discards its upload when it ends, but not when the app is stopped or killed with
    the job queued or running. Only what has not been touched for `older_than_s` is taken:
    a second copy of the app starting beside a running one must leave that one's uploads
    alone.
    """
    removed = 0
    cutoff = time.time() - older_than_s
    for entry in folder(paths).glob("*"):
        try:
            if entry.stat().st_mtime > cutoff:
                continue
            if entry.is_dir():
                shutil.rmtree(entry)
            else:
                entry.unlink()
            removed += 1
        except OSError as exc:
            log.warning("could not remove the old upload %s: %s", entry.name, exc)
    if removed:
        log.info("removed %d upload(s) left by an earlier run of the app", removed)
    return removed


def lossy_inside(name: str) -> HTTPException:
    """What to answer when a file named as lossless holds lossy audio."""
    return HTTPException(
        422,
        f"{name} holds lossy audio (MP3, AAC or similar), whatever its name says. "
        "Bounce it again as WAV, AIFF or FLAC.",
    )


class Staging:
    """One folder of uploads. The engine copies what it keeps, so the folder is then discarded."""

    def __init__(self, paths: Paths) -> None:
        self.folder = new_folder(paths)

    def add(
        self,
        file: UploadFile,
        kinds: frozenset[str] = audio_io.LOSSLESS_EXTENSIONS,
        into: str = "",
    ) -> Path:
        """Save one upload under its own name. Only the file types named are accepted, and
        where those are the lossless ones, lossy audio under such a name is refused too."""
        name = Path(file.filename or "").name
        if not name or Path(name).suffix.lower() not in kinds:
            self.discard()
            listed = ", ".join(sorted(kinds))
            raise HTTPException(422, f"{name or 'That'} is not one of: {listed}.")
        target = self.folder / into / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        if kinds <= audio_io.LOSSLESS_EXTENSIONS and audio_io.holds_lossy(target):
            self.discard()
            raise lossy_inside(name)
        return target

    def discard(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)
