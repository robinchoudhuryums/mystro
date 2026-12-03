"""AI mix notes: send a run's measurements to Claude and get back prioritized feedback.

Only numbers and short text labels leave the machine. No audio, no file paths, no file names.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from importlib import resources
from pathlib import Path
from typing import Any

import anthropic

from masterbench import projects
from masterbench.analysis.report import AnalysisReport
from masterbench.config import Paths, Settings
from masterbench.master.pipeline import RunResult
from masterbench.preview import streaming
from masterbench.stems import separate, workflow
from masterbench.stems.separate import StemSet

# USD per million tokens (input, output).
PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-5-5": (4.00, 20.00),
}
# Refusals on these models can be retried on another model by the API itself.
SERVER_FALLBACK_MODELS = frozenset({"claude-sonnet-5-5", "claude-opus-5-5"})
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# A request declined before any output is billed only in these categories (the API's
# "Refusals and fallback" page, "How refusals are billed", as read on 2026-12-03; the list
# can change). Every other reply is billed, whether or not it can be used.
BILLED_EMPTY_REFUSALS = frozenset({"bio", "frontier_llm", "reasoning_extraction"})
MAX_TOKENS = 16000
EFFORT = "medium"
_TYPICAL_OUTPUT_TOKENS = 3000
_CHARS_PER_TOKEN = 3.0
KEYCHAIN_SERVICE = "masterbench-anthropic"
NOTES_FILE = "notes.json"

_ISSUE = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "impact": {"type": "string", "enum": ["high", "medium", "low"]},
        "what": {"type": "string"},
        "evidence": {"type": "string"},
        "fix_in_mix": {"type": "string"},
        "fix_in_master": {"type": "string"},
    },
    "required": ["title", "impact", "what", "evidence", "fix_in_mix", "fix_in_master"],
    "additionalProperties": False,
}
NOTES_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "issues": {"type": "array", "items": _ISSUE},
        "already_good": {"type": "array", "items": {"type": "string"}},
        "caveats": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "issues", "already_good", "caveats"],
    "additionalProperties": False,
}


class NotesError(RuntimeError):
    pass


@dataclass(frozen=True)
class Estimate:
    model: str
    input_tokens: int
    cost_usd: float
    spent_this_month_usd: float
    cap_usd: float

    @property
    def over_cap(self) -> bool:
        return self.spent_this_month_usd + self.cost_usd > self.cap_usd


@dataclass(frozen=True)
class MixNotes:
    run_id: str
    model: str
    served_by: str
    prompt_version: int
    payload_hash: str
    created_at: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    cached: bool
    body: dict[str, Any]


def load_prompt(name: str) -> tuple[str, int]:
    """A packaged prompt and the version it declares on its first line."""
    text = resources.files("masterbench.notes").joinpath(name).read_text(encoding="utf-8")
    version = re.search(r"<!-- prompt-version: (\d+) -->", text)
    if version is None:
        raise NotesError(f"notes/{name} has no prompt-version marker")
    return text[version.end() :].strip(), int(version.group(1))


def system_prompt() -> tuple[str, int]:
    return load_prompt("prompt.md")


def _analysis(report: AnalysisReport) -> dict[str, Any]:
    info = report.info
    data: dict[str, Any] = {
        "file": {
            "sample_rate": info.sample_rate,
            "channels": info.channels,
            "bit_depth": info.bit_depth,
            "duration_s": round(info.duration_s, 1),
            "lossy": info.lossy,
        },
        "loudness": {key: round(value, 2) for key, value in asdict(report.loudness).items()},
        "flags": [
            {
                "code": f.code,
                "severity": f.severity,
                "message": f.message,
                "value": f.value,
                "at_s": f.start_s,
            }
            for f in report.flags
        ],
    }
    if report.bands:
        data["bands_db"] = report.bands
    if report.band_deltas:
        data["band_deltas_db"] = report.band_deltas
    if report.stereo:
        data["stereo"] = asdict(report.stereo)
    if report.spectrum:
        # One point per third of an octave is plenty for a written review.
        freqs, levels = report.spectrum.freqs_hz[::4], report.spectrum.level_db[::4]
        data["spectrum"] = {"freqs_hz": freqs, "level_db": levels}
    if report.curve_deltas:
        data["band_deltas_vs_genre_curve_db"] = report.curve_deltas
    if report.musical:
        music = report.musical
        data["musical"] = {
            "key": music.key,
            "key_confidence": music.key_confidence,
            "tempo_bpm": music.tempo_bpm,
        }
    if report.sections and len(report.sections.items) > 1:
        parts = report.sections
        data["sections"] = {
            "source": parts.source,
            "hook_minus_verse_lu": parts.contrast_lu,
            "items": [
                {
                    "label": item.label,
                    "start_s": item.start_s,
                    "end_s": item.end_s,
                    "lufs": item.lufs,
                    "band_deltas_db": item.band_deltas,
                }
                for item in parts.items
            ],
        }
    if report.lowend and report.lowend.notes:
        low = report.lowend
        off = [n for n in low.notes if abs(n.cents) > 15 or n.in_key is False]
        data["low_end"] = {
            "measured_from": low.source,
            "in_tune_share": low.in_tune_share,
            "notes_off": [
                {"at_s": n.start_s, "note": n.note, "cents": n.cents, "in_key": n.in_key}
                for n in off[:12]
            ],
            "strongest_harmonic_hz": low.harmonic_hz,
            "harmonics_db_below_fundamental": low.harmonics_db,
            "kick_clash": asdict(low.clash) if low.clash else None,
        }
    if report.short_term_lufs:
        curve = report.short_term_lufs
        step = max(1, len(curve) // 60)
        data["short_term_lufs"] = {"step_s": step, "values": curve[::step]}
    return data


def _processing(run: RunResult) -> dict[str, Any]:
    settings = run.manifest.settings
    chains = {
        key: [module["type"] for module in settings[key]["module"]]
        for key in ("pre_chain", "post_chain")
        if settings.get(key)
    }
    return {
        "kind": run.manifest.kind,
        "target_lufs": settings.get("target_lufs"),
        "ceiling_dbtp": settings.get("ceiling_dbtp"),
        "chains": chains,
        "stats": {k: v for k, v in run.manifest.stats.items() if k != "seconds"},
    }


_RATIOS = ("vocal_to_instrumental_db", "drums_to_total_db", "bass_to_total_db")
# What a separation model calls its stems: a fixed vocabulary, safe to send.
_MODEL_STEMS = frozenset(stem for model in separate.MODELS.values() for stem in model.stems)


def stem_labels(stem_set: StemSet) -> dict[str, str]:
    """What each stem is, for the request: its role, numbered when several share one.

    A stem is named after the file it came from, and a file name can say anything (a
    singer, a producer, a sample pack), so the name itself is never sent.
    """
    roles = {name: stem_set.roles.get(name, "other") for name in sorted(stem_set.stems)}
    shared, seen = Counter(roles.values()), Counter[str]()
    labels = {}
    for name, role in roles.items():
        seen[role] += 1
        labels[name] = role if shared[role] == 1 else f"{role} {seen[role]}"
    return labels


def _balance(found: dict[str, Any] | None, labels: dict[str, str] | None) -> dict[str, Any] | None:
    """A stored stem balance with its levels keyed by label. No labels: a model's stem names."""
    if found is None:
        return None
    levels = {
        labels[name] if labels else name: level
        for name, level in found["levels_db"].items()
        if (name in labels if labels else name in _MODEL_STEMS)
    }
    return {
        "levels_db": levels,
        **{key: found.get(key) for key in _RATIOS},
        "reconstruction_db": found.get("reconstruction_db"),
    }


def _stems(run: RunResult) -> dict[str, Any] | None:
    for stem_set in workflow.sets_for_run(run):
        diagnosis_file = stem_set.dir / "diagnosis.json"
        if diagnosis_file.exists():
            diagnosis = json.loads(diagnosis_file.read_text(encoding="utf-8"))
            return {
                "separated": stem_set.separated,
                "source": "model" if stem_set.separated else "exported from the DAW",
                "balance": _balance(diagnosis["balance"], stem_labels(stem_set)),
                "reference_balance": _balance(diagnosis["reference"], None),
            }
    return None


def build_payload(run: RunResult, intent: str = "") -> dict[str, Any]:
    """Everything that is sent: measurements and labels, never audio or paths."""
    payload: dict[str, Any] = {
        "track": {"title": run.manifest.track.title, "genre": run.manifest.track.genre},
        "processing": _processing(run),
        "analyses": {role: _analysis(report) for role, report in sorted(run.reports.items())},
    }
    if intent.strip():
        payload["intent"] = intent.strip()
    stems = _stems(run)
    if stems:
        payload["stems"] = stems
    made = run.manifest.settings.get("made_from")
    if made and made.get("kind") == "vocal_mix":
        payload["vocal_mix"] = {"chain": made["chain"]["name"], **made["result"]}
    curve = run.manifest.settings.get("curve")
    if curve:
        payload["genre_curve"] = {"genre": curve["genre"], "references": len(curve["references"])}
    preview = streaming.load(run) if run.manifest.outputs else None
    if preview:
        payload["streaming"] = {
            "codec_true_peaks_dbtp": {c.name: c.true_peak_dbtp for c in preview.codecs},
            "platform_gain_db": {p.platform: p.gain_db for p in preview.platforms},
        }
    return payload


def payload_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=1, sort_keys=True)


def payload_hash(payload: dict[str, Any], model: str, prompt_version: int) -> str:
    key = json.dumps([payload, model, prompt_version], sort_keys=True)
    return hashlib.sha256(key.encode()).hexdigest()


def price(model: str) -> tuple[float, float]:
    if model not in PRICES:
        raise NotesError(f"no price known for model '{model}'; use one of {', '.join(PRICES)}")
    return PRICES[model]


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    per_input, per_output = price(model)
    return round((input_tokens * per_input + output_tokens * per_output) / 1_000_000, 5)


def _stored_notes(paths: Paths) -> list[dict[str, Any]]:
    files = paths.projects.glob(f"*/runs/*/{NOTES_FILE}")
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(files)]


def trends_dir(paths: Paths) -> Path:
    return paths.root / "trends"


def stored_trends(paths: Paths) -> list[dict[str, Any]]:
    files = sorted(trends_dir(paths).glob("*.json")) if trends_dir(paths).is_dir() else []
    return [json.loads(f.read_text(encoding="utf-8")) for f in files]


def spend_dir(paths: Paths) -> Path:
    return paths.root / "spend"


_SPEND_FIELDS = (
    "model",
    "served_by",
    "input_tokens",
    "output_tokens",
    "cost_usd",
    "payload_hash",
    "created_at",
)


def record_spend(
    paths: Paths,
    kind: str,
    answer: dict[str, Any],
    run_id: str | None = None,
    usable: bool = True,
) -> None:
    """Note one paid request (an answer, as a dict) in a file nothing rewrites.

    The stored answers cannot be the count: a run keeps one set of notes, so asking again
    replaces the record of what the earlier request cost, and a reply that could not be
    used is paid for and stored nowhere else.
    """
    paid = {key: answer[key] for key in _SPEND_FIELDS}
    entry = {"kind": kind, "run_id": run_id, "usable": usable, **paid}
    projects.write_json(spend_dir(paths) / f"{projects.new_run_id()}.json", entry)


def spent_this_month(paths: Paths) -> float:
    """Everything the API was paid this month, for mix notes and trend summaries alike."""
    month = projects.now_iso()[:7]
    files = sorted(spend_dir(paths).glob("*.json")) if spend_dir(paths).is_dir() else []
    paid = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    return round(sum(n["cost_usd"] for n in paid if n["created_at"][:7] == month), 5)


def estimate(
    payload: dict[str, Any],
    model: str,
    paths: Paths,
    settings: Settings,
    prompt: str | None = None,
) -> Estimate:
    """A rough cost before sending. The real figure comes back with the response."""
    prompt = prompt if prompt is not None else system_prompt()[0]
    tokens = int((len(prompt) + len(payload_json(payload))) / _CHARS_PER_TOKEN)
    return Estimate(
        model=model,
        input_tokens=tokens,
        cost_usd=cost_usd(model, tokens, _TYPICAL_OUTPUT_TOKENS),
        spent_this_month_usd=spent_this_month(paths),
        cap_usd=settings.notes_monthly_cap_usd,
    )


def _keychain_key() -> str | None:
    if sys.platform != "darwin" or shutil.which("security") is None:
        return None
    cmd = ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"]
    found = subprocess.run(cmd, capture_output=True, text=True)
    return found.stdout.strip() or None if found.returncode == 0 else None


def key_status() -> str:
    """Where an API key would come from, without revealing it."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "ANTHROPIC_API_KEY environment variable"
    if _keychain_key():
        return f"macOS Keychain item '{KEYCHAIN_SERVICE}'"
    return "none found (an `ant auth login` profile, if you have one, is used automatically)"


def make_client() -> anthropic.Anthropic:
    """The environment variable, else the macOS Keychain item, else an SDK login profile."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        key = _keychain_key()
        if key:
            return anthropic.Anthropic(api_key=key)
    return anthropic.Anthropic()


def ask(
    client: anthropic.Anthropic,
    model: str,
    prompt: str,
    payload: dict[str, Any],
    schema: dict[str, Any],
) -> Any:
    """One structured-output request: a system prompt, a JSON payload, a JSON schema back."""
    arguments: dict[str, Any] = {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "system": prompt,
        "messages": [{"role": "user", "content": payload_json(payload)}],
        "output_config": {
            "effort": EFFORT,
            "format": {"type": "json_schema", "schema": schema},
        },
    }
    try:
        if model in SERVER_FALLBACK_MODELS:
            return client.beta.messages.create(
                betas=[FALLBACK_BETA], fallbacks="default", **arguments
            )
        return client.messages.create(**arguments)
    except anthropic.AuthenticationError as exc:
        raise NotesError(
            "The Anthropic API rejected the key. Set ANTHROPIC_API_KEY, or store one with: "
            f"security add-generic-password -s {KEYCHAIN_SERVICE} -a anthropic -w"
        ) from exc
    except anthropic.RateLimitError as exc:
        raise NotesError("The Anthropic API is rate limiting this key; try again shortly.") from exc
    except anthropic.APIStatusError as exc:
        raise NotesError(
            f"The Anthropic API returned an error ({exc.status_code}): {exc.message}"
        ) from exc
    except anthropic.APIConnectionError as exc:
        raise NotesError(f"Could not reach the Anthropic API: {exc}") from exc
    except anthropic.AnthropicError as exc:
        raise NotesError(f"No usable Anthropic credentials: {exc}") from exc
    except TypeError as exc:
        # With no key anywhere the SDK builds a client and only objects when asked to send.
        if "authentication" not in str(exc):
            raise
        raise NotesError(
            "No Anthropic API key was found. Set ANTHROPIC_API_KEY, or store one with: "
            f"security add-generic-password -s {KEYCHAIN_SERVICE} -a anthropic -w"
        ) from exc


def parse_reply(response: Any) -> dict[str, Any]:
    if response.stop_reason == "refusal":
        raise NotesError("The model declined to answer this request.")
    if response.stop_reason == "max_tokens":
        raise NotesError("The reply was cut off before it finished; nothing was saved.")
    text = next((block.text for block in response.content if block.type == "text"), None)
    if text is None:
        raise NotesError("The reply contained no text.")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise NotesError("The reply was not valid JSON; nothing was saved.") from exc


def _answered(paths: Paths, digest: str) -> dict[str, Any] | None:
    return next((n for n in _stored_notes(paths) if n["payload_hash"] == digest), None)


def answered(
    run: RunResult, paths: Paths, settings: Settings, intent: str = "", model: str | None = None
) -> bool:
    """Whether generate would hand back a stored answer and send nothing."""
    digest = payload_hash(
        build_payload(run, intent), model or settings.notes_model, system_prompt()[1]
    )
    return _answered(paths, digest) is not None


def was_billed(response: Any) -> bool:
    """Whether the API charged for a reply: every one, except some that were declined
    before any output."""
    if response.stop_reason != "refusal" or response.content:
        return True
    details = getattr(response, "stop_details", None)
    return getattr(details, "category", None) in BILLED_EMPTY_REFUSALS


def read_reply(
    response: Any,
    paths: Paths,
    kind: str,
    model: str,
    digest: str,
    run_id: str | None = None,
) -> dict[str, Any]:
    """The reply as JSON. One that cannot be used was paid for all the same, so what it
    cost is recorded before the error goes on, and the error says so."""
    try:
        return parse_reply(response)
    except NotesError as exc:
        if not was_billed(response):
            raise
        usage = response.usage
        paid = {
            "model": model,
            "served_by": response.model,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cost_usd": cost_usd(model, usage.input_tokens, usage.output_tokens),
            "payload_hash": digest,
            "created_at": projects.now_iso(),
        }
        record_spend(paths, kind, paid, run_id, usable=False)
        raise NotesError(
            f"{exc} It was billed all the same: ${paid['cost_usd']:.3f}, counted toward "
            "this month's cap."
        ) from exc


def generate(
    run: RunResult,
    paths: Paths,
    settings: Settings,
    intent: str = "",
    model: str | None = None,
    client: anthropic.Anthropic | None = None,
    force: bool = False,
    previewed: str | None = None,
) -> MixNotes:
    """Notes for a run. Identical measurements, model and prompt reuse the stored answer.

    force sends the request even when it would pass the monthly spend cap. previewed is the
    hash of a payload the user was shown: when what would be sent is no longer that payload,
    nothing is sent.
    """
    model = model or settings.notes_model
    payload = build_payload(run, intent)
    _, version = system_prompt()
    digest = payload_hash(payload, model, version)
    check_previewed(previewed, digest)

    earlier = _answered(paths, digest)
    if earlier is not None:
        notes = MixNotes(**{**earlier, "run_id": run.manifest.id, "cost_usd": 0.0, "cached": True})
        if earlier["run_id"] != run.manifest.id:
            _save(run, notes)
        return notes

    quote = estimate(payload, model, paths, settings)
    if quote.over_cap and not force:
        raise NotesError(
            f"This would pass the monthly cap: ${quote.spent_this_month_usd:.2f} spent, about "
            f"${quote.cost_usd:.2f} more, cap ${quote.cap_usd:.2f}. Raise notes_monthly_cap_usd "
            "in settings.toml or force it."
        )
    prompt, _ = system_prompt()
    response = ask(client or make_client(), model, prompt, payload, NOTES_SCHEMA)
    body = read_reply(response, paths, "mix_notes", model, digest, run.manifest.id)
    usage = response.usage
    notes = MixNotes(
        run_id=run.manifest.id,
        model=model,
        served_by=response.model,
        prompt_version=version,
        payload_hash=digest,
        created_at=projects.now_iso(),
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cost_usd=cost_usd(model, usage.input_tokens, usage.output_tokens),
        cached=False,
        body=body,
    )
    _save(run, notes)
    record_spend(paths, "mix_notes", asdict(notes), run.manifest.id)
    return notes


def check_previewed(previewed: str | None, digest: str) -> None:
    if previewed is not None and previewed != digest:
        raise NotesError(
            "What would be sent has changed since you looked at it, so nothing was sent. "
            "Look at it again, then send."
        )


def _save(run: RunResult, notes: MixNotes) -> None:
    projects.write_json(run.run_dir / NOTES_FILE, asdict(notes))
    (run.run_dir / "notes.md").write_text(render(notes) + "\n", encoding="utf-8")


def load(run: RunResult) -> MixNotes | None:
    file = run.run_dir / NOTES_FILE
    return MixNotes(**json.loads(file.read_text(encoding="utf-8"))) if file.exists() else None


def render(notes: MixNotes) -> str:
    """Markdown for the UI, the CLI and notes.md."""
    body = notes.body
    lines = [body["summary"], ""]
    for number, issue in enumerate(body["issues"], start=1):
        lines += [
            f"### {number}. {issue['title']} ({issue['impact']} impact)",
            "",
            issue["what"],
            "",
            f"- **Evidence:** {issue['evidence']}",
            f"- **In the mix:** {issue['fix_in_mix']}",
            f"- **In the master:** {issue['fix_in_master']}",
            "",
        ]
    if body["already_good"]:
        lines += ["### Already working", "", *[f"- {item}" for item in body["already_good"]], ""]
    if body["caveats"]:
        lines += ["### Caveats", "", *[f"- {item}" for item in body["caveats"]], ""]
    source = "stored answer, no charge" if notes.cached else f"${notes.cost_usd:.3f}"
    served = notes.served_by if notes.served_by == notes.model else f"{notes.served_by} (fallback)"
    lines.append(
        f"_{served}, prompt v{notes.prompt_version}, {notes.input_tokens} tokens in, "
        f"{notes.output_tokens} out, {source}. Written from measurements only; "
        "the model did not hear the audio._"
    )
    return "\n".join(lines)
