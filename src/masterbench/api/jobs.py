"""One background worker for long engine calls, with progress a page can follow.

Mastering, separation and tuning take seconds to minutes and all want the CPU, so jobs run
one at a time in the order they were submitted. Each change to a job wakes whoever is
following it.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from typing import Any

Progress = Callable[[str, float], None]
Work = Callable[[Progress], dict[str, Any]]

QUEUED, RUNNING, DONE, FAILED = "queued", "running", "done", "failed"
KEEP_FINISHED = 50
log = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class Job:
    id: str
    kind: str
    title: str
    created_at: str
    state: str = QUEUED
    stage: str = ""
    fraction: float = 0.0
    result: dict[str, Any] | None = None
    error: str | None = None
    finished_at: str | None = None

    @property
    def finished(self) -> bool:
        return self.state in (DONE, FAILED)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class JobRunner:
    def __init__(self, expected: tuple[type[Exception], ...] = ()) -> None:
        """`expected` errors are shown to the user as written; any other is logged as a bug."""
        self._expected = expected
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="masterbench-job")
        self._changed = threading.Condition()
        self._jobs: dict[str, Job] = {}
        self._versions: dict[str, int] = {}

    def submit(self, kind: str, title: str, work: Work) -> Job:
        job = Job(uuid.uuid4().hex[:12], kind, title, _now())
        with self._changed:
            self._jobs[job.id] = job
            self._versions[job.id] = 0
            self._forget_old()
        self._pool.submit(self._run, job.id, work)
        return job

    def get(self, job_id: str) -> Job:
        with self._changed:
            if job_id not in self._jobs:
                raise LookupError(f"no job {job_id}")
            return self._jobs[job_id]

    def all(self) -> list[Job]:
        with self._changed:
            return list(self._jobs.values())

    def follow(self, job_id: str, quiet_s: float = 15.0) -> Iterator[Job | None]:
        """Yield the job now and after every change, ending with its finished state.

        Yields None when nothing changed for `quiet_s`, so a server can keep a stream alive.
        """
        self.get(job_id)
        seen = -1
        while True:
            with self._changed:
                if self._versions[job_id] == seen:
                    self._changed.wait(quiet_s)
                version, job = self._versions[job_id], self._jobs[job_id]
            if version == seen:
                yield None
                continue
            seen = version
            yield job
            if job.finished:
                return

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _update(self, job_id: str, **changes: Any) -> None:
        with self._changed:
            self._jobs[job_id] = replace(self._jobs[job_id], **changes)
            self._versions[job_id] += 1
            self._changed.notify_all()

    def _forget_old(self) -> None:
        finished = [job.id for job in self._jobs.values() if job.finished]
        for job_id in finished[: max(0, len(finished) - KEEP_FINISHED)]:
            del self._jobs[job_id], self._versions[job_id]

    def _run(self, job_id: str, work: Work) -> None:
        def progress(stage: str, fraction: float) -> None:
            self._update(job_id, stage=stage, fraction=min(max(float(fraction), 0.0), 1.0))

        self._update(job_id, state=RUNNING)
        try:
            result = work(progress)
        except self._expected as exc:
            self._update(job_id, state=FAILED, error=str(exc), finished_at=_now())
        except Exception as exc:
            log.exception("job %s failed", job_id)
            message = f"Unexpected error: {exc}" if str(exc) else type(exc).__name__
            self._update(job_id, state=FAILED, error=message, finished_at=_now())
        else:
            self._update(job_id, state=DONE, fraction=1.0, result=result, finished_at=_now())
