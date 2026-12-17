"""One background worker for long engine calls, with progress a page can follow.

Mastering, separation and tuning take seconds to minutes and all want the CPU, so jobs run
one at a time in the order they were submitted. Each change to a job wakes whoever is
following it.

A job can be asked to stop. One that is waiting is taken out; one that is running stops
the next time it reports a stage, because the engine is on the app's own thread pool and
cannot be interrupted in the middle of one. Separating a song is a single stage.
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

QUEUED, RUNNING, DONE, FAILED, CANCELLED = "queued", "running", "done", "failed", "cancelled"
KEEP_FINISHED = 50
log = logging.getLogger(__name__)


class Cancelled(BaseException):
    """Raised inside a job, by its progress function, once the job was asked to stop.

    Not an `Exception`: code that carries on after one track's failure (a batch) must not
    carry on after this, while code that takes back what it wrote on any error still does.
    """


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
    # Asked to stop while running: it ends at its next stage.
    stopping: bool = False

    @property
    def finished(self) -> bool:
        return self.state in (DONE, FAILED, CANCELLED)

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
        self._unused: dict[str, Callable[[], None]] = {}

    def submit(
        self, kind: str, title: str, work: Work, unused: Callable[[], None] | None = None
    ) -> Job:
        """Queue `work`. `unused` is called if the job is cancelled before it starts, to
        drop what was being kept for it (an upload), which `work` would have done itself."""
        job = Job(uuid.uuid4().hex[:12], kind, title, _now())
        with self._changed:
            self._jobs[job.id] = job
            self._versions[job.id] = 0
            if unused is not None:
                self._unused[job.id] = unused
            self._forget_old()
        self._pool.submit(self._run, job.id, work)
        return job

    def cancel(self, job_id: str) -> Job:
        """Ask a job to stop, and return it as it then stands.

        A job that is waiting is taken out at once. A running one is marked, and stops when
        it next reports a stage below the last: the stage under way is finished first, and
        a job already in its last stage finishes. One that has ended is left as it is.
        """
        unused = None
        with self._changed:
            job = self.get(job_id)
            if job.state == QUEUED:
                unused = self._unused.pop(job_id, None)
                self._update(job_id, state=CANCELLED, finished_at=_now())
            elif job.state == RUNNING and not job.stopping:
                self._update(job_id, stopping=True)
            job = self._jobs[job_id]
        if unused is not None:
            try:
                unused()
            except Exception:
                log.exception("could not clear up after job %s, cancelled before it ran", job_id)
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

    def shutdown(self) -> list[Job]:
        """End the work as the app closes: a job that waits is taken out, its upload with
        it, and one that runs is asked to stop at its next stage, so that it leaves nothing
        half-made. Returns the jobs that were still running; calling it again is harmless."""
        with self._changed:
            open_ids = [job.id for job in self._jobs.values() if not job.finished]
        running = [job for job in map(self.cancel, open_ids) if job.state == RUNNING]
        self._pool.shutdown(wait=False, cancel_futures=True)
        return running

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
            fraction = min(max(float(fraction), 0.0), 1.0)
            with self._changed:
                # A stage at 1.0 is "done": the work is whole, so it ends as done.
                if self._jobs[job_id].stopping and fraction < 1.0:
                    raise Cancelled
                self._update(job_id, stage=stage, fraction=fraction)

        with self._changed:
            self._unused.pop(job_id, None)
            job = self._jobs.get(job_id)
            if job is None or job.finished:
                # Cancelled while it waited, and perhaps forgotten since.
                return
            self._update(job_id, state=RUNNING)
        ended: dict[str, Any] = {"finished_at": None, "stopping": False}
        try:
            result = work(progress)
        except Cancelled:
            ended |= {"state": CANCELLED}
        except self._expected as exc:
            ended |= {"state": FAILED, "error": str(exc)}
        except Exception as exc:
            log.exception("job %s failed", job_id)
            message = f"Unexpected error: {exc}" if str(exc) else type(exc).__name__
            ended |= {"state": FAILED, "error": message}
        else:
            ended |= {"state": DONE, "fraction": 1.0, "result": result}
        self._update(job_id, **{**ended, "finished_at": _now()})
