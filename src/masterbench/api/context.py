"""What every route needs: where the data is, the settings, the job runner and the session."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import Depends, Request

from masterbench import audio_io, monitoring
from masterbench.api.jobs import JobRunner
from masterbench.config import Paths, Settings
from masterbench.monitoring import Session
from masterbench.stems import separate
from masterbench.stems.separate import Runner


@dataclass
class Context:
    paths: Paths
    settings: Settings
    jobs: JobRunner
    session_id: str
    break_reminders: list[float] = field(default_factory=list)
    # The stem separator. Tests swap in a stand-in for the model.
    separator: Runner = separate.audio_separator_runner
    _session_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def session(self) -> Session:
        """The listening session in progress. One the page has not reported to for a while
        is over (the app can stay open for days), so a new one takes its place."""
        with self._session_lock:
            found = monitoring.current_session(self.paths, self.session_id)
            if found.id != self.session_id:
                self.session_id = found.id
                self.break_reminders.clear()
            return found

    def inside(self, path: Path | str) -> bool:
        """Whether a path is in the data root, which is all the app will serve."""
        return Path(path).resolve().is_relative_to(self.paths.root.resolve())

    def file_url(self, path: Path | str) -> str:
        """The URL the page uses to fetch an audio file that lives in the data root.

        A file keeps the name it was given, so the path is escaped: a '#' or a '?' in a
        bounce's name would otherwise end the URL there.
        """
        relative = Path(path).resolve().relative_to(self.paths.root.resolve())
        return f"/api/files/{quote(relative.as_posix())}"

    def audio_path(self, relative: str) -> Path:
        """The audio file at a path under the data root. Anything else is not found."""
        root = self.paths.root.resolve()
        target = (root / relative).resolve()
        inside = target.is_relative_to(root) and target != root
        if not inside or not audio_io.is_audio(target) or not target.is_file():
            raise LookupError("no such audio file")
        return target


def _context(request: Request) -> Context:
    return request.app.state.context


Ctx = Annotated[Context, Depends(_context)]
