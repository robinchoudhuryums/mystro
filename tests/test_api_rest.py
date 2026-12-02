"""Routes for Batch, Release, Progress, Library and Settings."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import FakeAPI
from masterbench import config, fixtures
from masterbench.api.app import create_app
from masterbench.config import Paths, Settings
from masterbench.master import chain, pipeline
from masterbench.master.chain import PluginInfo
from masterbench.master.pipeline import MasterOptions
from masterbench.notes import mix_notes
from masterbench.references.library import Reference
from masterbench.stems import workflow as stem_workflow
from test_stems import FILE_NAMES, write_song

HOME = "http://127.0.0.1:7860"
TREND = {
    "summary": "The sub keeps coming in light.",
    "habits": [
        {
            "title": "Light sub",
            "evidence": "sub is under on most tracks",
            "why_it_matters": "the low end carries the genre",
            "exercise": "match the sub to a reference before bouncing",
            "how_to_tell_it_worked": "the sub band sits within a dB",
        }
    ],
    "caveats": [],
}


@pytest.fixture
def client(paths: Paths, settings: Settings) -> TestClient:
    return TestClient(create_app(paths, settings), base_url=HOME)


def finish(client: TestClient, started) -> dict:
    assert started.status_code == 202, started.text
    last = {}
    with client.stream("GET", f"/api/jobs/{started.json()['id']}/events") as stream:
        for line in stream.iter_lines():
            if line.startswith("data: "):
                last = json.loads(line.removeprefix("data: "))
    return last


def part(field: str, file: Path) -> tuple[str, tuple[str, bytes, str]]:
    return field, (file.name, file.read_bytes(), "audio/wav")


def test_a_set_is_mastered_and_compared(
    client: TestClient, paths: Paths, reference: Reference, fx: dict[str, Path], tmp_path: Path
) -> None:
    assert client.get("/api/batches").json() == []
    second = fixtures.write_wav(tmp_path / "second.wav", fixtures.drum_808_loop(seed=7)[0] * 0.5)
    broken = tmp_path / "broken.wav"
    broken.write_bytes(b"not audio at all")
    files = [part("files", fx["loop"]), part("files", second), part("files", broken)]
    asked = {"name": "Demo EP", "genre": "hip-hop", "reference": reference.spec}
    assert client.post("/api/batches", files=files[:1], data=asked).status_code == 422
    assert client.post("/api/batches", files=files, data={"name": "x"}).status_code == 422

    done = finish(client, client.post("/api/batches", files=files, data=asked))
    result = done["result"]
    assert done["state"] == "done" and result["name"] == "Demo EP", done
    assert len(result["run_ids"]) == 2 and [f["file"] for f in result["failures"]] == ["broken.wav"]
    report = result["report"]
    assert [track["title"] for track in report["tracks"]] == ["loop", "second"]
    assert all(track["reference"] == reference.spec for track in report["tracks"])
    assert report["loudness_spread_lu"] <= 0.5 and report["max_true_peak_dbtp"] <= -0.95
    assert client.get("/api/batches").json()[0]["id"] == result["id"]
    assert not any((paths.root / "uploads").iterdir())


def test_release_checks_and_alternate_versions(
    client: TestClient, paths: Paths, settings: Settings, reference: Reference, tmp_path: Path
) -> None:
    folder, mix = write_song(tmp_path / "song")
    assert set(FILE_NAMES) == {"drums", "bass", "other", "vocals"}
    stem_workflow.import_logic_stems(paths, folder, "Night Drive", "hip-hop", mix)
    options = MasterOptions.from_settings(
        settings, reference.spec, genre="hip-hop", title="Night Drive"
    )
    run = pipeline.master(mix, options, paths, settings)

    page = client.get(f"/api/runs/{run.manifest.id}/release").json()
    assert page["has_master"] and page["has_stems"] and page["versions"] is None
    passed = [item["text"] for item in page["checklist"] if item["passed"] is True]
    waiting = [item["text"] for item in page["checklist"] if item["passed"] is None]
    assert any(text.startswith("Loudness -14") for text in passed)
    assert any(text.startswith("True peak") for text in passed)
    assert any("Streaming previews not rendered" in text for text in waiting)
    assert [file["name"] for file in page["files"]] == ["master_24", "master_16"]

    (offered,) = page["sets"]
    assert not offered["separated"] and offered["source"] == "logic" and offered["created_at"]

    made = finish(client, client.post(f"/api/runs/{run.manifest.id}/versions"))
    versions = made["result"]
    assert versions["stem_set"] == offered["name"]
    named = client.post(f"/api/runs/{run.manifest.id}/versions", json={"set": offered["name"]})
    assert finish(client, named)["result"] == versions, "the set can be named"
    wrong = client.post(f"/api/runs/{run.manifest.id}/versions", json={"set": "logic-nope"})
    assert finish(client, wrong)["state"] == "failed"
    assert made["state"] == "done" and not versions["separated"], made
    assert {v["name"] for v in versions["versions"]} == {"instrumental", "acapella"}
    assert versions["sum_error_db"] <= -25
    for version in versions["versions"]:
        assert client.get(version["url"], headers={"Range": "bytes=0-9"}).status_code == 206
    assert client.get(f"/api/runs/{run.manifest.id}/release").json()["versions"] == versions

    bare = pipeline.analyze(
        fixtures.write_wav(tmp_path / "bare.wav", fixtures.pink_noise()), paths, settings
    )
    alone = client.get(f"/api/runs/{bare.manifest.id}/release").json()
    assert not alone["has_master"] and alone["checklist"] == [
        {"passed": False, "text": "This run has no master yet."}
    ]
    refused = finish(client, client.post(f"/api/runs/{bare.manifest.id}/versions"))
    assert refused["state"] == "failed" and not refused["error"].startswith("Unexpected")


def test_progress_gathers_tracks_tests_and_a_trend_summary(
    client: TestClient,
    paths: Paths,
    settings: Settings,
    reference: Reference,
    fx: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty = client.get("/api/progress").json()
    assert empty["tracks"] == [] and empty["habits"] == [] and empty["trend"] is None

    run = pipeline.analyze(fx["loop"], paths, settings, genre="hip-hop")
    pipeline.analyze(fx["clipped"], paths, settings, genre="hip-hop")
    result = {
        "track": run.manifest.track.slug,
        "candidates": [{"id": "mix", "label": "Mix"}, {"id": "master", "label": "Master"}],
        "ranking": ["B", "A"],
        "revealed": {"A": "mix", "B": "master"},
    }
    assert client.post("/api/blind-tests", json=result).status_code == 201

    page = client.get("/api/progress").json()
    assert [track["title"] for track in page["tracks"]] == ["loop", "clipped"]
    assert page["considered"] == 2 and "sub" in page["tracks"][0]["band_deltas"]
    assert page["blind_wins"] == {"Master": 1} and page["blind_tests"][0]["winner"] == "Master"
    assert any(flag["code"] == "clipping" for flag in page["flags"])

    api = FakeAPI(TREND)
    monkeypatch.setattr(mix_notes, "make_client", api.client)
    asked = {"model": "claude-haiku-5-5"}
    quote = client.post("/api/progress/trends/preview", json=asked).json()
    assert api.requests == [] and quote["cost_usd"] > 0 and not quote["over_cap"]
    sent = json.loads(quote["payload"])
    assert str(paths.root) not in quote["payload"]
    assert client.post("/api/progress/trends", json=asked).status_code == 422
    assert api.requests == [], "a trend summary is only sent after its preview"
    seen = {**asked, "previewed": quote["payload_hash"]}
    done = finish(client, client.post("/api/progress/trends", json=seen))
    assert done["state"] == "done" and done["result"]["body"] == TREND, done
    assert json.loads(api.body()["messages"][0]["content"]) == sent
    spent = client.post("/api/progress/trends/preview", json=asked).json()["spent_this_month_usd"]
    assert spent == pytest.approx(done["result"]["cost_usd"]) and spent > 0
    assert client.get("/api/progress").json()["trend"]["body"]["summary"] == TREND["summary"]


def test_the_library_is_listed_and_changed(
    client: TestClient, paths: Paths, reference: Reference, fx: dict[str, Path], tmp_path: Path
) -> None:
    page = client.get("/api/library").json()
    hip_hop = next(genre for genre in page["genres"] if genre["name"] == "hip-hop")
    assert [(r["name"], r["is_default"]) for r in hip_hop["references"]] == [(reference.name, True)]
    assert hip_hop["curve"] is None and not page["pick_closest"]
    assert {chain["name"] for chain in page["chains"]} >= {"streaming-safe", "warm", "gentle-glue"}
    assert {speaker["name"] for speaker in page["speakers"]} >= {"phone", "car", "mono"}
    assert "modern-rap" in page["vocal_chains"] and "natural" in page["tuning_styles"]

    other = fixtures.write_wav(tmp_path / "other ref.wav", fixtures.reference_master() * 0.8)
    added = finish(
        client,
        client.post(
            "/api/library/references", files=[part("file", other)], data={"genre": "hip-hop"}
        ),
    )
    assert added["state"] == "done" and added["result"]["name"] == "other ref", added
    assert not added["result"]["is_default"]
    assert (
        client.put("/api/library/references/hip-hop/other ref/default", json={}).status_code == 200
    )
    names = {
        r["name"]: r["is_default"]
        for r in client.get("/api/library").json()["genres"][1]["references"]
    }
    assert names == {"other ref": True, reference.name: False}

    built = finish(client, client.post("/api/library/curves/hip-hop"))
    assert built["state"] == "done" and built["result"]["references"] == 2
    assert client.get("/api/master/choices").json()["genres"][1]["has_curve"] is True
    empty = finish(client, client.post("/api/library/curves/house"))
    assert empty["state"] == "failed" and "no references" in empty["error"]

    assert client.delete(f"/api/library/references/hip-hop/{reference.name}").status_code == 200
    assert client.delete("/api/library/references/hip-hop/nope").status_code == 422
    left = client.get("/api/library").json()["genres"][1]["references"]
    assert [r["name"] for r in left] == ["other ref"]

    text = client.get("/api/library/chains/warm").json()["toml"]
    assert "[[module]]" in text
    saved = client.put("/api/library/chains/my-warm", json={"toml": text})
    assert saved.status_code == 200 and saved.json()["name"] == "my-warm"
    assert (paths.chain_presets / "my-warm.toml").is_file()
    broken = client.put("/api/library/chains/bad", json={"toml": '[[module]]\ntype = "nope"\n'})
    assert broken.status_code == 422 and "nope" in broken.json()["detail"]
    assert client.get("/api/library/chains/missing").status_code in (404, 422)


def test_plugins_are_listed_without_loading_them_here(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stand-in scan: hosting a real plugin on a request thread would leave this process
    unable to load plugins on its main thread, where the engine's own plugin tests run."""
    found = [
        PluginInfo(Path("/Library/Audio/Plug-Ins/VST3/Decapitator.vst3"), "VST3", ("Decapitator",))
    ]
    monkeypatch.setattr(chain, "scan_plugins", lambda: found)
    assert client.get("/api/library/plugins").json() == [
        {
            "path": "/Library/Audio/Plug-Ins/VST3/Decapitator.vst3",
            "format": "VST3",
            "names": ["Decapitator"],
        }
    ]
    missing = client.post(
        "/api/library/plugins/capture", json={"toml": "", "path": "/nowhere/Missing.vst3"}
    )
    assert missing.status_code == 422 and "plugin not found" in missing.json()["detail"]


def test_settings_round_trip_through_the_file(client: TestClient, paths: Paths) -> None:
    start = client.get("/api/settings").json()
    assert (start["target_lufs"], start["ceiling_dbtp"]) == (-14.0, -1.0)
    assert start["default_reference"] == "default" and start["settings_file"] == str(paths.settings)
    assert not paths.settings.exists()

    saved = client.put(
        "/api/settings",
        json={"target_lufs": -12, "default_reference": "auto", "break_interval_min": 40},
    ).json()
    assert (saved["target_lufs"], saved["default_reference"]) == (-12.0, "auto")
    on_disk = tomllib.loads(paths.settings.read_text(encoding="utf-8"))
    assert on_disk == {
        "targets": {"lufs_i": -12.0},
        "default_reference": "auto",
        "break_interval_min": 40,
    }
    assert config.load_settings(paths).targets.lufs_i == -12.0
    assert config.load_settings(paths).targets.true_peak_dbtp == -1.0

    client.put("/api/settings", json={"ceiling_dbtp": -2, "mcp_allow_writes": True})
    again = tomllib.loads(paths.settings.read_text(encoding="utf-8"))
    assert again["targets"] == {"lufs_i": -12.0, "true_peak_dbtp": -2.0}
    assert again["default_reference"] == "auto" and again["mcp_allow_writes"] is True

    assert client.get("/api/master/choices").json()["targets"] == {
        "lufs": -12.0,
        "true_peak_dbtp": -2.0,
    }
    assert client.get("/api/master/choices").json()["prefer_closest"] is True
    assert client.get("/api/session").json()["break_interval_min"] == 40

    for bad in (
        {"target_lufs": 3},
        {"default_reference": "random"},
        {"default_genre": "polka"},
        {"notes_model": "gpt"},
        {"break_interval_min": 1},
    ):
        refused = client.put("/api/settings", json=bad)
        assert refused.status_code == 422 and isinstance(refused.json()["detail"], str), bad
    assert tomllib.loads(paths.settings.read_text(encoding="utf-8")) == again
