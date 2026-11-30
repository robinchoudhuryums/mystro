"""Files sent by the page, held in the data root until the job that needs them is done."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

from masterbench import audio_io
from masterbench.config import Paths


class Staging:
    """One folder of uploads. The engine copies what it keeps, so the folder is then discarded."""

    def __init__(self, paths: Paths) -> None:
        self.folder = paths.root / "uploads" / uuid.uuid4().hex

    def add(
        self,
        file: UploadFile,
        kinds: frozenset[str] = audio_io.LOSSLESS_EXTENSIONS,
        into: str = "",
    ) -> Path:
        """Save one upload under its own name. Only the file types named are accepted."""
        name = Path(file.filename or "").name
        if not name or Path(name).suffix.lower() not in kinds:
            self.discard()
            listed = ", ".join(sorted(kinds))
            raise HTTPException(422, f"{name or 'That'} is not one of: {listed}.")
        target = self.folder / into / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        return target

    def discard(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)
