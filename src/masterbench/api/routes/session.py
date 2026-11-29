"""The listening session: how long it has run, whether the level is set, when to stop."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from masterbench import monitoring, notify
from masterbench.api.context import Context, Ctx
from masterbench.monitoring import Session

router = APIRouter(prefix="/api/session")


def view(session: Session, ctx: Context) -> dict[str, Any]:
    interval = ctx.settings.break_interval_min
    return {
        "id": session.id,
        "minutes": session.minutes,
        "calibrated": session.calibrated,
        "minutes_since_break": session.minutes_since_break,
        "break_interval_min": interval,
        "break_due": monitoring.break_due(session, ctx.settings),
        "spl_target_db": ctx.settings.spl_target_db,
    }


def remind(session: Session, ctx: Context) -> None:
    """One notification when a break falls due, and again each interval it is ignored."""
    if not monitoring.break_due(session, ctx.settings):
        return
    last = ctx.break_reminders[-1] if ctx.break_reminders else None
    if last is None or session.minutes - last >= ctx.settings.break_interval_min:
        ctx.break_reminders.append(session.minutes)
        notify.notify(
            "MasterBench: time for a break",
            f"{session.minutes_since_break:.0f} minutes of listening. Rest your ears.",
        )


@router.get("")
def current(ctx: Ctx) -> dict[str, Any]:
    return view(monitoring.load_session(ctx.paths, ctx.session_id), ctx)


@router.get("/calibration")
def calibration(ctx: Ctx) -> dict[str, Any]:
    """The noise to set the monitors by. Written to the data root the first time."""
    return {
        "url": ctx.file_url(monitoring.calibration_file(ctx.paths)),
        "level_dbfs": monitoring.CALIBRATION_RMS_DBFS,
        "seconds": monitoring.CALIBRATION_SECONDS,
    }


@router.post("/heartbeat")
def heartbeat(ctx: Ctx) -> dict[str, Any]:
    session = monitoring.heartbeat(ctx.paths, ctx.session_id)
    remind(session, ctx)
    return view(session, ctx)


@router.post("/calibrated")
def calibrated(ctx: Ctx) -> dict[str, Any]:
    return view(monitoring.mark_calibrated(ctx.paths, ctx.session_id), ctx)


@router.post("/break")
def took_break(ctx: Ctx) -> dict[str, Any]:
    ctx.break_reminders.clear()
    return view(monitoring.take_break(ctx.paths, ctx.session_id), ctx)
