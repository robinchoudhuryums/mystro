"""Job status, a live stream of it as Server-Sent Events, and a way to stop a job."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from masterbench.api.context import Ctx
from masterbench.api.jobs import JobRunner

router = APIRouter(prefix="/api/jobs")


def events(jobs: JobRunner, job_id: str, quiet_s: float = 15.0) -> Iterator[str]:
    for job in jobs.follow(job_id, quiet_s):
        yield ": waiting\n\n" if job is None else f"data: {json.dumps(job.to_dict())}\n\n"


@router.get("")
def list_jobs(ctx: Ctx) -> list[dict[str, Any]]:
    return [job.to_dict() for job in ctx.jobs.all()]


@router.get("/{job_id}")
def get_job(job_id: str, ctx: Ctx) -> dict[str, Any]:
    return ctx.jobs.get(job_id).to_dict()


@router.post("/{job_id}/cancel")
def cancel_job(job_id: str, ctx: Ctx) -> dict[str, Any]:
    """Ask a job to stop. One that is waiting is taken out; a running one stops at its next
    stage, or finishes if it was in its last. The answer is the job as it then stands."""
    return ctx.jobs.cancel(job_id).to_dict()


@router.get("/{job_id}/events")
def follow_job(job_id: str, ctx: Ctx) -> StreamingResponse:
    ctx.jobs.get(job_id)
    return StreamingResponse(
        events(ctx.jobs, job_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
