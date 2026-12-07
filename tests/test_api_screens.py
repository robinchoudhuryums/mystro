"""The Compare and Analyze screens' routes, on one mastered fixture each."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import FakeAPI
from masterbench import monitoring
from masterbench.api.app import create_app
from masterbench.config import Paths, Settings
from masterbench.master import pipeline
from masterbench.master.pipeline import MasterOptions, RunResult
from masterbench.notes import mix_notes
from masterbench.references.library import Reference
from test_notes import REPLY

HOME = "http://127.0.0.1:7860"


@pytest.fixture
def client(paths: Paths, settings: Settings) -> TestClient:
    return TestClient(create_app(paths, settings), base_url=HOME)


@pytest.fixture
def run(paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path]) -> RunResult:
    options = MasterOptions.from_settings(settings, reference.spec, genre="hip-hop")
    return pipeline.master(fx["loop"], options, paths, settings)


def finish(client: TestClient, started) -> dict:
    assert started.status_code == 202, started.text
    last = {}
    with client.stream("GET", f"/api/jobs/{started.json()['id']}/events") as stream:
        for line in stream.iter_lines():
            if line.startswith("data: "):
                last = json.loads(line.removeprefix("data: "))
    return last


def test_compare_gathers_every_version_of_a_track(
    client: TestClient, paths: Paths, settings: Settings, run: RunResult, fx: dict[str, Path]
) -> None:
    run_id = run.manifest.id
    page = client.get(f"/api/runs/{run_id}/compare").json()
    assert page["run"]["id"] == run_id and page["selected"] == "master" and page["has_master"]
    assert [(s["id"], s["group"]) for s in page["sources"]] == [
        ("mix", "run"),
        ("master", "run"),
        ("reference", "run"),
    ]
    assert page["streaming"] is None and page["speakers"] == [] and page["other_masters"] == []

    louder = pipeline.master(
        fx["loop"], MasterOptions("hip-hop/default", -10.0, -1.0), paths, settings
    )
    others = client.get(f"/api/runs/{run_id}/compare").json()["other_masters"]
    assert [(o["id"], o["target_lufs"]) for o in others] == [(louder.manifest.id, -10.0)]
    added = client.get(f"/api/runs/{run_id}/compare", params={"extra": louder.manifest.id}).json()
    extra = added["sources"][3]
    assert extra["id"] == f"master_{louder.manifest.id}" and extra["group"] == "master"
    assert extra["label"].startswith("Master at -10 LUFS") and extra["lufs"] > -12

    encoded = finish(client, client.post(f"/api/runs/{run_id}/previews/streaming"))
    assert encoded["state"] == "done" and encoded["result"]["codecs"], encoded
    simulated = finish(client, client.post(f"/api/runs/{run_id}/previews/speakers"))
    assert simulated["state"] == "done" and "phone" in simulated["result"]["speakers"]

    full = client.get(f"/api/runs/{run_id}/compare").json()
    groups = [source["group"] for source in full["sources"]]
    assert groups.count("codec") == len(encoded["result"]["codecs"])
    assert groups.count("speaker") == len(simulated["result"]["speakers"])
    for source in full["sources"]:
        assert client.get(source["url"], headers={"Range": "bytes=0-9"}).status_code == 206, source
    after = full["streaming"]
    assert after["master_true_peak_dbtp"] <= -0.95 and len(after["platforms"]) >= 3
    assert {codec["name"] for codec in after["codecs"]} == set(encoded["result"]["codecs"])
    assert (
        all(sim["message"] for sim in full["speakers"])
        and "approximations" in full["speaker_notice"]
    )

    # "Encode again" and "Simulate again" do the work again: a preview made before ffmpeg had
    # an encoder, or before a speaker profile was edited, must not be handed back.
    previews = pipeline.load_run(paths, run_id).run_dir / "previews"
    made = {file.name: file.stat().st_mtime_ns for file in previews.iterdir()}
    assert finish(client, client.post(f"/api/runs/{run_id}/previews/streaming"))["state"] == "done"
    assert finish(client, client.post(f"/api/runs/{run_id}/previews/speakers"))["state"] == "done"
    again = {file.name: file.stat().st_mtime_ns for file in previews.iterdir()}
    assert set(again) == set(made) and all(again[name] > made[name] for name in made)

    assert client.get("/api/runs/nope/compare").status_code == 404
    assert client.get(f"/api/runs/{run_id}/compare", params={"extra": "nope"}).status_code == 404


def test_previews_of_an_analysis_fail_with_the_reason(
    client: TestClient, paths: Paths, settings: Settings, fx: dict[str, Path]
) -> None:
    measured = pipeline.analyze(fx["loop"], paths, settings, genre="hip-hop")
    page = client.get(f"/api/runs/{measured.manifest.id}/compare").json()
    assert page["selected"] == "mix" and not page["has_master"]
    failed = finish(client, client.post(f"/api/runs/{measured.manifest.id}/previews/streaming"))
    assert failed["state"] == "failed" and not failed["error"].startswith("Unexpected")


def test_fresh_ears_wait_for_a_later_session(
    client: TestClient, paths: Paths, settings: Settings, run: RunResult
) -> None:
    run_id, slug = run.manifest.id, run.manifest.track.slug
    queued = client.post("/api/fresh-ears", json={"run_id": run_id})
    assert queued.status_code == 201 and queued.json() == {"track": slug, "run_ids": [run_id]}
    assert client.get("/api/fresh-ears").json() == []
    assert client.post("/api/fresh-ears", json={"run_id": "nope"}).status_code == 404

    later = TestClient(create_app(paths, settings), base_url=HOME)
    due = later.get("/api/fresh-ears").json()
    assert [(d["track"], d["title"], d["run_ids"]) for d in due] == [
        (slug, run.manifest.track.title, [run_id])
    ]
    assert later.delete(f"/api/fresh-ears/{slug}").json() == {"track": slug}
    assert later.get("/api/fresh-ears").json() == []
    assert monitoring.fresh_ears_due(paths, "another-session") == []


def test_an_app_left_open_starts_a_new_session_once_the_page_has_gone_quiet(
    client: TestClient, paths: Paths, run: RunResult
) -> None:
    def quiet_for(minutes: float) -> None:
        """Put the last word from the page that far back, as if it had been closed."""
        session = monitoring.load_session(paths, client.get("/api/session").json()["id"])
        heard = datetime.fromisoformat(session.last_seen_at.replace("Z", "+00:00"))
        back = (heard - timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")
        text = json.dumps({**asdict(session), "started_at": back, "last_seen_at": back})
        (monitoring.sessions_dir(paths) / f"{session.id}.json").write_text(text, encoding="utf-8")

    first = client.post("/api/session/calibrated").json()
    client.post("/api/fresh-ears", json={"run_id": run.manifest.id})
    quiet_for(monitoring.SESSION_GAP_MIN - 5)
    same = client.post("/api/session/heartbeat").json()
    assert same["id"] == first["id"] and same["calibrated"] and same["minutes"] >= 25
    assert client.get("/api/fresh-ears").json() == []

    # Overnight with the app still running: the next thing the page asks opens a new session.
    quiet_for(8 * 60)
    due = client.get("/api/fresh-ears").json()
    assert [d["run_ids"] for d in due] == [[run.manifest.id]], "yesterday's pick is now due"
    fresh = client.post("/api/session/heartbeat").json()
    assert fresh["id"] != first["id"]
    assert (fresh["calibrated"], fresh["break_due"], fresh["minutes"]) == (False, False, 0)
    assert client.get("/api/session").json()["id"] == fresh["id"]
    assert len(monitoring.all_sessions(paths)) == 2


def test_analysis_page_and_hand_corrections(
    client: TestClient, paths: Paths, run: RunResult
) -> None:
    run_id = run.manifest.id
    page = client.get(f"/api/runs/{run_id}/analysis").json()
    spectrum = page["spectrum"]
    assert set(spectrum["levels_db"]) == {"mix", "master", "reference"}
    assert all(
        len(levels) == len(spectrum["freqs_hz"]) for levels in spectrum["levels_db"].values()
    )
    assert spectrum["curve"] is None
    assert [band["name"] for band in page["bands"]][:2] == ["sub", "bass"]
    sub = page["bands"][0]
    assert (sub["label"], sub["low_hz"], sub["high_hz"]) == ("Sub", 20.0, 60.0)
    assert sub["mix"]["against_reference_db"] is not None and sub["master"] is not None
    assert (page["key"], round(page["tempo_bpm"]), page["key_by_hand"]) == ("F minor", 140, None)
    assert set(page["short_term_lufs"]) == {"mix", "master"} and page["duration_s"] > 10
    assert set(page["stereo"]) == {"mix", "master", "reference"}
    sharp = [note for note in page["low_end"]["notes"] if abs(note["cents"]) > 15]
    assert [round(note["cents"]) for note in sharp] == [35]
    assert page["notes"] is None and "claude-haiku-5-5" in page["notes_setup"]["models"]

    saved = client.put(f"/api/runs/{run_id}/key", json={"key": "g minor"}).json()
    assert saved["key"] == "G minor" and "again to apply" in saved["message"]
    assert client.get(f"/api/runs/{run_id}/analysis").json()["key_by_hand"] == "G minor"
    assert client.put(f"/api/runs/{run_id}/key", json={"key": "H flat"}).status_code == 422
    assert client.put(f"/api/runs/{run_id}/key", json={"key": ""}).json()["key"] is None

    marked = client.put(f"/api/runs/{run_id}/sections", json={"text": "0 intro, 3.4 verse, 8 hook"})
    assert marked.status_code == 200 and marked.json()["markers"] == "0 intro, 3.4 verse, 8 hook"
    assert client.put(f"/api/runs/{run_id}/sections", json={"text": "nonsense"}).status_code == 422
    assert client.put(f"/api/runs/{run_id}/sections", json={"text": " "}).json()["markers"] == ""

    low = finish(client, client.post(f"/api/runs/{run_id}/low-end"))
    assert low["state"] == "done" and len(low["result"]["notes"]) == len(page["low_end"]["notes"])


def test_changes_since_the_last_bounce_and_against_a_run_that_is_named(
    client: TestClient, paths: Paths, settings: Settings, fx: dict[str, Path]
) -> None:
    first = pipeline.analyze(fx["clipped"], paths, settings, title="song").manifest.id
    alone = client.get(f"/api/runs/{first}/changes").json()
    assert alone["against"] is None and "first bounce" in alone["reason"]
    assert alone["headline"] is None and alone["findings"] == [] and alone["others"] == []

    second = pipeline.analyze(fx["loop"], paths, settings, title="song").manifest.id
    found = client.get(f"/api/runs/{second}/changes").json()
    assert found["against"]["run_id"] == first and found["against"]["file"] == "clipped.wav"
    assert found["run"] == {**found["run"], "run_id": second, "file": "loop.wav"}
    cleared = [f for f in found["findings"] if f["state"] == "cleared"]
    assert "clipping" in {f["code"] for f in cleared} and found["counts"]["cleared"] == len(cleared)
    assert found["headline"].startswith("Since the last bounce: ")
    assert set(cleared[0]) == {
        "code",
        "state",
        "severity",
        "message",
        "before",
        "at_s",
        "was",
        "now",
    }
    assert [other["run_id"] for other in found["others"]] == [first]
    assert found["loudness"]["lufs_i"] < -10 and found["warnings"] == []

    # The other way round, by name: what was cleared is new.
    back = client.get(f"/api/runs/{first}/changes", params={"against": second}).json()
    assert back["against"]["run_id"] == second
    assert "clipping" in {f["code"] for f in back["findings"] if f["state"] == "new"}

    missing = client.get(f"/api/runs/{second}/changes", params={"against": "20000101-000000-0000"})
    assert missing.status_code == 404 and "no run with id" in missing.json()["detail"]


def test_notes_show_what_would_be_sent_before_anything_is(
    client: TestClient, paths: Paths, run: RunResult, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = FakeAPI(REPLY)
    monkeypatch.setattr(mix_notes, "make_client", api.client)
    run_id = run.manifest.id
    asked = {"intent": "Dark and heavy", "model": "claude-haiku-5-5"}

    quote = client.post(f"/api/runs/{run_id}/notes/preview", json=asked).json()
    assert api.requests == []
    assert quote["model"] == "claude-haiku-5-5" and 0 < quote["cost_usd"] < 0.05
    assert (quote["spent_this_month_usd"], quote["cap_usd"], quote["over_cap"]) == (0.0, 5.0, False)
    sent = json.loads(quote["payload"])
    assert sent["intent"] == "Dark and heavy"
    assert (
        str(paths.root) not in quote["payload"]
        and run.manifest.input_sha256 not in quote["payload"]
    )

    unseen = client.post(f"/api/runs/{run_id}/notes", json=asked)
    assert unseen.status_code == 422 and "what would be sent first" in unseen.json()["detail"]
    other = {**asked, "intent": "Bright and wide", "previewed": quote["payload_hash"]}
    changed = finish(client, client.post(f"/api/runs/{run_id}/notes", json=other))
    assert changed["state"] == "failed" and "has changed since you looked" in changed["error"]
    assert api.requests == [], "nothing is sent without its own preview"

    seen = {**asked, "previewed": quote["payload_hash"]}
    done = finish(client, client.post(f"/api/runs/{run_id}/notes", json=seen))
    assert done["state"] == "done" and done["result"]["body"] == REPLY, done
    assert len(api.requests) == 1
    assert json.loads(api.body()["messages"][0]["content"]) == sent
    stored = client.get(f"/api/runs/{run_id}/analysis").json()["notes"]
    assert stored["body"]["summary"] == REPLY["summary"] and stored["cost_usd"] > 0
    assert client.post(f"/api/runs/{run_id}/notes/preview", json=asked).json()[
        "spent_this_month_usd"
    ] == pytest.approx(stored["cost_usd"])


def test_notes_past_the_cap_are_refused(
    paths: Paths, run: RunResult, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = FakeAPI(REPLY)
    monkeypatch.setattr(mix_notes, "make_client", api.client)
    client = TestClient(create_app(paths, Settings(notes_monthly_cap_usd=0.0)), base_url=HOME)
    run_id = run.manifest.id
    quote = client.post(f"/api/runs/{run_id}/notes/preview", json={}).json()
    assert quote["over_cap"] is True
    seen = {"previewed": quote["payload_hash"]}
    refused = finish(client, client.post(f"/api/runs/{run_id}/notes", json=seen))
    assert refused["state"] == "failed" and "monthly cap" in refused["error"]
    assert api.requests == []
