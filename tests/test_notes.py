from __future__ import annotations

import copy
import json
from dataclasses import replace
from pathlib import Path

import pytest

from conftest import FakeAPI, Shared
from masterbench import fixtures, index
from masterbench.config import Paths, Settings
from masterbench.master import pipeline
from masterbench.master.pipeline import MasterOptions, RunResult
from masterbench.notes import mix_notes
from masterbench.notes.mix_notes import NotesError
from masterbench.preview import streaming
from masterbench.references import library, target_curve
from masterbench.references.library import Reference
from masterbench.stems import workflow

REPLY = {
    "summary": "A balanced mix that is light in the sub.",
    "issues": [
        {
            "title": "Sub sits under the reference",
            "impact": "high",
            "what": "The lowest octave is quieter than the reference at equal loudness.",
            "evidence": "band_deltas_db.sub is -0.66 dB.",
            "fix_in_mix": "Raise the 808 or shelve it up in Channel EQ.",
            "fix_in_master": "A low shelf can add a little, at the cost of headroom.",
        }
    ],
    "already_good": ["True peak is under the ceiling."],
    "caveats": ["No stems were available."],
}


@pytest.fixture(scope="module")
def made(shared: Shared, fx: dict[str, Path]) -> RunResult:
    """One master through the warm chain, made once for the tests that take `run`."""
    settings = Settings()
    library.add(shared.paths, fx["reference"], "hip-hop", settings)
    options = MasterOptions.from_settings(settings, "hip-hop/default", post_chain="warm")
    result = pipeline.master(fx["loop"], options, shared.paths, settings)
    shared.keep()
    return result


@pytest.fixture
def run(made: RunResult, paths: Paths) -> RunResult:
    """That master, in a data folder put back as it was when the master was made."""
    return copy.deepcopy(made)


def test_payload_is_measurements_and_labels_only(run: RunResult, paths: Paths) -> None:
    payload = mix_notes.build_payload(run, "  Dark and heavy, vocals up front.  ")
    text = mix_notes.payload_json(payload)
    assert str(paths.root) not in text and "/tmp" not in text and ".wav" not in text
    assert "sha256" not in text and "source_path" not in text
    assert payload["track"] == {"title": "loop", "genre": "hip-hop"}
    assert payload["intent"] == "Dark and heavy, vocals up front."
    assert set(payload["analyses"]) == {"master", "mix", "reference"}
    mix = payload["analyses"]["mix"]
    assert set(mix) >= {
        "file",
        "loudness",
        "bands_db",
        "band_deltas_db",
        "stereo",
        "spectrum",
        "flags",
    }
    assert len(mix["spectrum"]["freqs_hz"]) == 30
    assert payload["processing"]["chains"] == {"post_chain": ["low_shelf", "saturation"]}
    assert (
        payload["processing"]["target_lufs"] == -14.0
        and "seconds" not in payload["processing"]["stats"]
    )
    assert "intent" not in mix_notes.build_payload(run)
    assert len(text) < 20_000, "small enough to cost about a cent to send"


def test_no_file_name_reaches_the_payload(
    paths: Paths, settings: Settings, reference: Reference, tmp_path: Path
) -> None:
    """INV-17 where file names are closest to hand: stems, a curve master and its previews.

    A stem keeps the name of the file it came from, and that can name a person.
    """
    stems, _ = fixtures.song_stems()
    named = {
        "drums": "Drums_JSmith_session4.wav",
        "bass": "808 Bass (Marcus beat pack).wav",
        "other": "Pads Zephyrine.wav",
        "vocals": "Lead Vox - Aaliyah Jones take7.wav",
    }
    for role, audio in stems.items():
        fixtures.write_wav(tmp_path / "stems" / named[role], audio)
    fixtures.write_wav(tmp_path / "stems" / "Texture Okonkwo.wav", stems["other"] * 0.5)
    project, stem_set = workflow.import_logic_stems(
        paths, tmp_path / "stems", "Night Drive", "hip-hop"
    )
    workflow.diagnose(stem_set, project.input_path, settings)
    second = fixtures.write_wav(tmp_path / "Quorra master.wav", fixtures.reference_master())
    library.add(paths, second, "hip-hop", settings)
    target_curve.build(paths, "hip-hop")
    options = MasterOptions.from_settings(
        settings, "hip-hop/default", title="Night Drive", genre="hip-hop", mode="curve"
    )
    run = pipeline.master(project.input_path, options, paths, settings)
    streaming.render(run, settings)

    payload = mix_notes.build_payload(run)
    text = mix_notes.payload_json(payload).lower()
    for token in ("jsmith", "marcus", "zephyrine", "aaliyah", "okonkwo", "quorra", "stem sum"):
        assert token not in text, f"'{token}' is part of a file name"
    assert ".wav" not in text and str(paths.root).lower() not in text and "sha256" not in text
    told = payload["stems"]
    assert set(told) == {"separated", "source", "balance", "reference_balance"}
    assert set(told["balance"]["levels_db"]) == {"bass", "drums", "vocals", "other 1", "other 2"}
    assert told["balance"]["vocal_to_instrumental_db"] is not None
    assert told["source"] == "exported from the DAW" and told["reference_balance"] is None
    assert payload["genre_curve"] == {"genre": "hip-hop", "references": 2}
    assert set(payload["streaming"]["codec_true_peaks_dbtp"]) <= {"vorbis", "aac", "opus"}
    assert "Spotify Normal" in payload["streaming"]["platform_gain_db"]

    # A reference's stems come from a model, whose stem names are a fixed vocabulary.
    theirs = {"levels_db": {"vocals": -3.0, "Marcus": -9.0}, "bass_to_total_db": -8.0}
    assert mix_notes._balance(theirs, None) == {
        "levels_db": {"vocals": -3.0},
        "vocal_to_instrumental_db": None,
        "drums_to_total_db": None,
        "bass_to_total_db": -8.0,
        "reconstruction_db": None,
    }


def test_request_goes_out_as_structured_output_with_refusal_fallback(
    run: RunResult, paths: Paths, settings: Settings
) -> None:
    api = FakeAPI(REPLY)
    notes = mix_notes.generate(run, paths, settings, "Dark and heavy.", client=api.client())

    (request,) = api.requests
    assert (
        request.url.path == "/v1/messages" and request.headers["authorization"] == "Bearer test-key"
    )
    assert mix_notes.FALLBACK_BETA in request.headers["anthropic-beta"]
    body = api.body()
    assert body["model"] == "claude-sonnet-5-5" and body["fallbacks"] == "default"
    assert body["max_tokens"] == 16000 and "thinking" not in body and "temperature" not in body
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"] == {
        "type": "json_schema",
        "schema": mix_notes.NOTES_SCHEMA,
    }
    assert "invented or misremembered figure" in body["system"]
    assert not body["system"].startswith("<!--"), "the version marker is not sent"
    (message,) = body["messages"]
    assert json.loads(message["content"]) == mix_notes.build_payload(run, "Dark and heavy.")

    assert notes.body == REPLY and not notes.cached and notes.served_by == "claude-sonnet-5-5"
    assert notes.cost_usd == pytest.approx((4000 * 2.00 + 1500 * 10.00) / 1e6)
    assert mix_notes.load(run) == notes
    assert (
        "### 1. Sub sits under the reference (high impact)"
        in (run.run_dir / "notes.md").read_text()
    )


def test_same_measurements_reuse_the_stored_answer(run: RunResult, paths: Paths, settings) -> None:
    api = FakeAPI(REPLY)
    first = mix_notes.generate(run, paths, settings, client=api.client())
    again = mix_notes.generate(run, paths, settings, client=api.client())
    assert len(api.requests) == 1 and again.cached and again.cost_usd == 0.0
    assert again.body == first.body and "stored answer, no charge" in mix_notes.render(again)
    mix_notes.generate(run, paths, settings, "Different intent.", client=api.client())
    mix_notes.generate(run, paths, settings, model="claude-haiku-5-5", client=api.client())
    assert len(api.requests) == 3, "a new intent or model is a new question"


def test_haiku_uses_the_plain_endpoint_without_fallbacks(
    run: RunResult, paths: Paths, settings
) -> None:
    api = FakeAPI(REPLY)
    notes = mix_notes.generate(run, paths, settings, model="claude-haiku-5-5", client=api.client())
    assert "fallbacks" not in api.body() and "anthropic-beta" not in api.requests[0].headers
    assert notes.cost_usd == pytest.approx((4000 * 0.10 + 1500 * 0.50) / 1e6)


def test_monthly_cap_blocks_before_anything_is_sent(run: RunResult, paths: Paths, settings) -> None:
    api = FakeAPI(REPLY)
    tight = replace(settings, notes_monthly_cap_usd=0.01)
    with pytest.raises(NotesError, match="would pass the monthly cap"):
        mix_notes.generate(run, paths, tight, client=api.client())
    assert api.requests == [] and mix_notes.load(run) is None
    forced = mix_notes.generate(run, paths, tight, client=api.client(), force=True)
    assert len(api.requests) == 1 and mix_notes.spent_this_month(paths) == forced.cost_usd

    quote = mix_notes.estimate(mix_notes.build_payload(run), "claude-sonnet-5-5", paths, tight)
    assert quote.over_cap and 0.02 < quote.cost_usd < 0.08 and quote.spent_this_month_usd > 0
    with pytest.raises(NotesError, match="no price known for model 'gpt-9'"):
        mix_notes.generate(run, paths, settings, model="gpt-9", client=api.client())


def test_every_paid_request_counts_toward_the_cap(run: RunResult, paths: Paths, settings) -> None:
    """INV-18: a run keeps one set of notes, so the notes cannot be the count of what was paid."""
    api = FakeAPI(REPLY)
    first = mix_notes.generate(run, paths, settings, "One.", client=api.client())
    second = mix_notes.generate(run, paths, settings, "Two.", client=api.client())
    stored = mix_notes.load(run)
    assert stored is not None and stored.payload_hash == second.payload_hash
    both = first.cost_usd + second.cost_usd
    assert first.cost_usd > 0 and mix_notes.spent_this_month(paths) == pytest.approx(both)
    (run.run_dir / mix_notes.NOTES_FILE).unlink()
    assert mix_notes.spent_this_month(paths) == pytest.approx(both), (
        "deleting notes refunds nothing"
    )

    # A cap with room for one earlier request and this one, but not for two earlier ones.
    third = mix_notes.build_payload(run, "Three.")
    quote = mix_notes.estimate(third, settings.notes_model, paths, settings)
    tight = replace(settings, notes_monthly_cap_usd=quote.cost_usd + first.cost_usd + 0.001)
    assert first.cost_usd + quote.cost_usd <= tight.notes_monthly_cap_usd
    with pytest.raises(NotesError, match="would pass the monthly cap"):
        mix_notes.generate(run, paths, tight, "Three.", client=api.client())
    assert len(api.requests) == 2

    again = mix_notes.generate(run, paths, settings, "Two.", client=api.client())
    assert again.cost_usd > 0 and len(api.requests) == 3, "the notes file was deleted above"
    assert mix_notes.generate(run, paths, settings, "Two.", client=api.client()).cached
    assert mix_notes.spent_this_month(paths) == pytest.approx(both + again.cost_usd)


def test_a_send_must_be_the_payload_that_was_previewed(
    run: RunResult, paths: Paths, settings
) -> None:
    api = FakeAPI(REPLY)
    _, version = mix_notes.system_prompt()
    shown = mix_notes.payload_hash(
        mix_notes.build_payload(run, "Dark."), settings.notes_model, version
    )
    with pytest.raises(NotesError, match="has changed since you looked at it"):
        mix_notes.generate(run, paths, settings, "Brighter.", client=api.client(), previewed=shown)
    with pytest.raises(NotesError, match="has changed since you looked at it"):
        mix_notes.generate(
            run, paths, settings, "Dark.", "claude-haiku-5-5", api.client(), previewed=shown
        )
    assert api.requests == [] and mix_notes.load(run) is None
    assert mix_notes.spent_this_month(paths) == 0.0
    sent = mix_notes.generate(run, paths, settings, "Dark.", client=api.client(), previewed=shown)
    assert sent.payload_hash == shown and len(api.requests) == 1


def declined(category: str) -> FakeAPI:
    api = FakeAPI(REPLY)
    api.declined = category
    return api


@pytest.mark.parametrize(
    ("api", "message"),
    [
        (FakeAPI(REPLY, status=401), "rejected the key"),
        (declined("none"), "declined"),
        (declined("cyber"), "declined"),
    ],
)
def test_failed_requests_save_nothing(run: RunResult, paths: Paths, settings, api, message) -> None:
    """No reply, or one declined before any output in a category that is not billed."""
    with pytest.raises(NotesError, match=message) as refused:
        mix_notes.generate(run, paths, settings, client=api.client())
    assert "billed" not in str(refused.value)
    assert mix_notes.load(run) is None and mix_notes.spent_this_month(paths) == 0.0
    assert not mix_notes.spend_dir(paths).exists()


def unreadable() -> FakeAPI:
    api = FakeAPI(REPLY)
    api.text = "Sure! Here are some notes."
    return api


@pytest.mark.parametrize(
    ("api", "message", "tokens_out"),
    [
        (FakeAPI(REPLY, stop_reason="max_tokens"), "cut off", 1500),
        (FakeAPI(REPLY, stop_reason="refusal"), "declined", 1500),
        (unreadable(), "not valid JSON", 1500),
        (declined("frontier_llm"), "declined", 0),
    ],
)
def test_a_reply_that_was_billed_but_cannot_be_used_counts_toward_the_cap(
    run: RunResult, paths: Paths, settings, api, message, tokens_out
) -> None:
    """INV-18: no notes are stored, and what the reply cost is on record all the same."""
    paid = mix_notes.cost_usd(settings.notes_model, 4000, tokens_out)
    with pytest.raises(NotesError, match=message) as failed:
        mix_notes.generate(run, paths, settings, client=api.client())
    assert f"billed all the same: ${paid:.3f}" in str(failed.value)
    assert mix_notes.load(run) is None
    assert mix_notes.spent_this_month(paths) == pytest.approx(paid) and paid > 0
    (record,) = mix_notes.spend_dir(paths).glob("*.json")
    entry = json.loads(record.read_text())
    assert entry["usable"] is False and entry["run_id"] == run.manifest.id
    assert (entry["kind"], entry["output_tokens"]) == ("mix_notes", tokens_out)

    # The next request is judged against a cap that already holds this one.
    quote = mix_notes.estimate(mix_notes.build_payload(run), settings.notes_model, paths, settings)
    assert quote.spent_this_month_usd == pytest.approx(paid, abs=1e-5)
    tight = replace(settings, notes_monthly_cap_usd=quote.cost_usd + paid / 2)
    with pytest.raises(NotesError, match="would pass the monthly cap"):
        mix_notes.generate(run, paths, tight, client=FakeAPI(REPLY).client())
    good = mix_notes.generate(run, paths, settings, client=FakeAPI(REPLY).client())
    assert mix_notes.spent_this_month(paths) == pytest.approx(paid + good.cost_usd)


def test_notes_are_indexed_and_survive_reindex(run: RunResult, paths: Paths, settings) -> None:
    notes = mix_notes.generate(run, paths, settings, client=FakeAPI(REPLY).client())
    paths.db.unlink(missing_ok=True)
    with index.open_index(paths) as conn:
        assert index.reindex(conn, paths)["notes"] == 1
        row = conn.execute("SELECT run_id, model, cost_usd, payload_hash FROM notes").fetchone()
    assert tuple(row) == (run.manifest.id, notes.model, notes.cost_usd, notes.payload_hash)


def test_key_is_found_without_being_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret-value")
    assert mix_notes.key_status() == "ANTHROPIC_API_KEY environment variable"
    assert mix_notes.make_client().api_key == "sk-secret-value"
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert "none found" in mix_notes.key_status()


def test_prompt_is_versioned() -> None:
    prompt, version = mix_notes.system_prompt()
    assert version == 3 and "Logic Pro" in prompt and "`vocal_mix`" in prompt
    assert mix_notes.payload_hash({}, "m", 1) != mix_notes.payload_hash({}, "m", 2)


def test_no_key_anywhere_is_explained(
    paths: Paths, settings: Settings, fx: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The SDK accepts a client without credentials and fails only when it sends."""
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(paths.root))
    monkeypatch.setattr(mix_notes, "_keychain_key", lambda: None)
    run = pipeline.analyze(fx["loop"], paths, settings)
    with pytest.raises(NotesError, match="No Anthropic API key was found. Set ANTHROPIC_API_KEY"):
        mix_notes.generate(run, paths, settings)
    assert mix_notes.spent_this_month(paths) == 0.0
