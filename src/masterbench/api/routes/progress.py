"""The Progress screen: habits across tracks, blind tests, and an optional trend summary."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from masterbench import index, progress
from masterbench.api.context import Context, Ctx
from masterbench.api.jobs import Progress
from masterbench.api.routes.analysis import NOT_PREVIEWED
from masterbench.notes import mix_notes, trends
from masterbench.notes.trends import TrendSummary

router = APIRouter(prefix="/api/progress")


def trend_view(found: TrendSummary | None) -> dict[str, Any] | None:
    if found is None:
        return None
    return {
        "body": found.body,
        "model": found.model,
        "served_by": found.served_by,
        "created_at": found.created_at,
        "cost_usd": found.cost_usd,
        "cached": found.cached,
    }


def progress_page(ctx: Context) -> dict[str, Any]:
    with index.open_index(ctx.paths) as conn:
        points = progress.track_points(conn)
        tests = progress.blind_results(conn)
    habits = progress.habits(points, ctx.settings.thresholds)
    return {
        "tracks": [asdict(point) for point in points],
        "considered": min(len(points), progress.HABIT_WINDOW),
        "habits": [{**asdict(habit), "share": habit.share} for habit in habits],
        "flags": [asdict(count) for count in progress.flag_counts(points)] if points else [],
        "blind_tests": [asdict(test) for test in tests],
        "blind_wins": progress.blind_summary(tests),
        "trend": trend_view(trends.latest(ctx.paths)),
        "notes_setup": {
            "models": list(mix_notes.PRICES),
            "default_model": ctx.settings.notes_model,
            "key_status": mix_notes.key_status(),
        },
    }


class TrendRequest(BaseModel):
    model: str | None = None
    force: bool = False
    previewed: str | None = None


def payload(ctx: Context) -> dict[str, Any]:
    with index.open_index(ctx.paths) as conn:
        return trends.gather(conn, ctx.settings)


@router.get("")
def overview(ctx: Ctx) -> dict[str, Any]:
    return progress_page(ctx)


@router.post("/trends/preview")
def preview_trends(asked: TrendRequest, ctx: Ctx) -> dict[str, Any]:
    """Exactly what would be sent for a trend summary, and roughly what it would cost."""
    model = asked.model or ctx.settings.notes_model
    sent = payload(ctx)
    prompt, version = mix_notes.load_prompt(trends.PROMPT_FILE)
    quote = mix_notes.estimate(sent, model, ctx.paths, ctx.settings, prompt)
    return {
        **asdict(quote),
        "over_cap": quote.over_cap,
        "key_status": mix_notes.key_status(),
        "payload": mix_notes.payload_json(sent),
        "payload_hash": mix_notes.payload_hash(sent, model, version),
    }


@router.post("/trends", status_code=202)
def ask_for_trends(asked: TrendRequest, ctx: Ctx) -> dict[str, Any]:
    paths, settings = ctx.paths, ctx.settings
    if not asked.previewed:
        raise HTTPException(422, NOT_PREVIEWED)

    def work(report: Progress) -> dict[str, Any]:
        report("Sending the numbers", 0.2)
        written = trends.generate(
            payload(ctx),
            paths,
            settings,
            asked.model,
            force=asked.force,
            previewed=asked.previewed,
        )
        return trend_view(written) or {}

    return ctx.jobs.submit("trends", "Trend summary", work).to_dict()
