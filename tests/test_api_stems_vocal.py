"""The Stems and Vocal screens' routes. Each flow is checked against the engine call the
command line makes: the same settings must give the same file."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from masterbench import audio_io, fixtures
from masterbench.api.app import create_app
from masterbench.api.context import Context
from masterbench.config import Paths, Settings
from masterbench.master import pipeline
from masterbench.master.pipeline import MasterOptions
from masterbench.references.library import Reference
from masterbench.stems import separate
from masterbench.stems import workflow as stem_workflow
from masterbench.vocal import mix_assistant, presets, workflow
from masterbench.vocal.mix_assistant import MixOptions
from test_audio_io import encode
from test_stems import FILE_NAMES, FakeSeparator, write_song

HOME = "http://127.0.0.1:7860"
WAV = "audio/wav"


@pytest.fixture
def client(paths: Paths, settings: Settings) -> TestClient:
    return TestClient(create_app(paths, settings), base_url=HOME)


def context(client: TestClient) -> Context:
    return cast(FastAPI, client.app).state.context


def finish(client: TestClient, started) -> dict:
    assert started.status_code == 202, started.text
    last = {}
    with client.stream("GET", f"/api/jobs/{started.json()['id']}/events") as stream:
        for line in stream.iter_lines():
            if line.startswith("data: "):
                last = json.loads(line.removeprefix("data: "))
    return last


def part(field: str, file: Path) -> tuple[str, tuple[str, bytes, str]]:
    return field, (file.name, file.read_bytes(), WAV)


def test_logic_stems_are_imported_measured_and_rebalanced(
    client: TestClient, paths: Paths, settings: Settings, reference: Reference, tmp_path: Path
) -> None:
    folder, mix = write_song(tmp_path / "song")
    stems = [part("files", folder / name) for name in FILE_NAMES.values()]
    imported = finish(
        client,
        client.post(
            "/api/stems/import",
            files=[*stems, part("mix", mix)],
            data={"title": "Night Drive", "genre": "hip-hop"},
        ),
    )
    assert imported["state"] == "done", imported
    run_id, set_name = imported["result"]["run_id"], imported["result"]["set"]
    assert not any((paths.root / "uploads").iterdir())

    page = client.get(f"/api/runs/{run_id}/stems").json()
    assert page["selected"] == set_name and page["gain_limit_db"] == 6.0
    found = page["sets"][0]
    assert not found["separated"] and len(found["stems"]) == 4
    assert {stem["role"] for stem in found["stems"]} == {"drums", "bass", "other", "vocals"}
    for stem in found["stems"]:
        assert client.get(stem["url"], headers={"Range": "bytes=0-9"}).status_code == 206
    diagnosis = page["diagnosis"]
    assert set(diagnosis["levels_db"]) == {stem["name"] for stem in found["stems"]}
    assert diagnosis["ratios"][0]["label"] == "Vocal against the beat"
    assert not diagnosis["compared"] and diagnosis["warning"] is None
    assert "mdx-2" in {model["key"] for model in page["models"]}

    asked = {"set": set_name, "gains_db": {"lead-vox": 2.0, "drums": 0.0}}
    assert client.post(f"/api/runs/{run_id}/stems/rebalance", json=asked).status_code == 422
    done = finish(
        client,
        client.post(
            f"/api/runs/{run_id}/stems/rebalance", json={**asked, "reference": reference.spec}
        ),
    )
    assert done["state"] == "done" and done["result"]["separated"] is False, done
    by_page = pipeline.load_run(paths, done["result"]["run_id"])
    assert by_page.manifest.track.slug == "night-drive"

    stem_set = stem_workflow.find_set(paths, "night-drive", set_name)
    options = MasterOptions.from_settings(
        settings, reference.spec, genre="hip-hop", title="Night Drive"
    )
    _, by_engine = stem_workflow.rebalance_and_master(
        paths, settings, stem_set, {"lead-vox": 2.0}, options
    )
    assert audio_io.file_sha256(by_page.output("master_24")) == audio_io.file_sha256(
        by_engine.output("master_24")
    )

    too_far = {"set": set_name, "gains_db": {"lead-vox": 9.0}, "reference": reference.spec}
    refused = finish(client, client.post(f"/api/runs/{run_id}/stems/rebalance", json=too_far))
    assert refused["state"] == "failed" and "limited to" in refused["error"]
    assert client.get(f"/api/runs/{run_id}/stems", params={"set": "nope"}).status_code == 404
    short = client.post("/api/stems/import", files=stems[:1], data={"title": "One"})
    assert short.status_code == 422
    squeezed = tmp_path / "Drums.wav"
    shutil.copy(encode(folder / "Drums.wav", tmp_path / "drums.mp3"), squeezed)
    lossy = client.post(
        "/api/stems/import", files=[*stems[1:], part("files", squeezed)], data={"title": "Two"}
    )
    assert lossy.status_code == 422 and "Drums.wav holds lossy audio" in lossy.json()["detail"]
    assert not any((paths.root / "uploads").iterdir())


def test_the_newest_stems_are_the_ones_shown_and_soloed(
    client: TestClient, paths: Paths, tmp_path: Path
) -> None:
    """Stems and Compare take the set Release takes when none is named."""
    folder, mix = write_song(tmp_path / "song")
    stems = [part("files", folder / name) for name in FILE_NAMES.values()]
    sent = client.post(
        "/api/stems/import", files=[*stems, part("mix", mix)], data={"title": "Night Drive"}
    )
    first = finish(client, sent)["result"]
    run = pipeline.load_run(paths, first["run_id"])
    for name in FILE_NAMES.values():
        audio, _ = audio_io.load(folder / name)
        fixtures.write_wav(tmp_path / "later" / name, audio * (0.5 if "Vox" in name else 1.0))
    later = separate.import_stems(tmp_path / "later", run.run_dir.parent.parent / "stems")

    page = client.get(f"/api/runs/{run.manifest.id}/stems").json()
    assert later.name != first["set"] and later.created_at > page["sets"][0]["created_at"]
    assert [found["name"] for found in page["sets"]] == [first["set"], later.name]
    assert page["selected"] == later.name == stem_workflow.find_set(paths, "night-drive").name
    named = client.get(f"/api/runs/{run.manifest.id}/stems", params={"set": first["set"]})
    assert named.json()["selected"] == first["set"], "an older set can still be asked for"

    soloed = client.get(f"/api/runs/{run.manifest.id}/compare", params={"stems": "true"}).json()
    urls = [source["url"] for source in soloed["sources"] if source["group"] == "stem"]
    assert len(urls) == 4 and all(f"/{later.name}/" in url for url in urls)


def test_separation_runs_through_the_app_s_separator(
    client: TestClient, paths: Paths, settings: Settings, fx: dict[str, Path]
) -> None:
    run = pipeline.analyze(fx["loop"], paths, settings, genre="hip-hop")
    fake = FakeSeparator({"vocals": 0.3, "instrumental": 0.7})
    context(client).separator = fake
    run_id = run.manifest.id
    assert client.get(f"/api/runs/{run_id}/stems").json()["sets"] == []
    bad = client.post(f"/api/runs/{run_id}/stems/separate", json={"model": "nope"})
    assert bad.status_code == 422

    done = finish(client, client.post(f"/api/runs/{run_id}/stems/separate", json={}))
    assert done["state"] == "done" and fake.calls == 1, done
    page = client.get(f"/api/runs/{run_id}/stems").json()
    assert page["selected"] == done["result"]["set"] and page["sets"][0]["separated"] is True
    assert page["diagnosis"]["separated"] is True and page["diagnosis"]["warning"]
    compare = client.get(f"/api/runs/{run_id}/compare", params={"stems": "true"}).json()
    assert [s["id"] for s in compare["sources"] if s["group"] == "stem"] == [
        "stem_vocals",
        "stem_instrumental",
    ]


def test_a_vocal_is_checked_edited_and_tuned(
    client: TestClient, paths: Paths, fx: dict[str, Path]
) -> None:
    start = client.get("/api/vocal").json()
    assert start["sources"] == [] and start["default_preset"] == "natural"
    assert {preset["name"] for preset in start["presets"]} >= {"natural", "tight", "hard-tune"}
    assert {"minor pentatonic", "chromatic"} <= set(start["scales"])
    assert client.post("/api/vocal/open").status_code == 422

    opened = finish(
        client,
        client.post("/api/vocal/open", files=[part("file", fx["vocal"])], data={"title": "Demo"}),
    )
    assert opened["state"] == "done", opened
    source_id = opened["result"]["source_id"]
    base = f"/api/vocal/sources/{source_id}"
    assert [s["id"] for s in client.get("/api/vocal").json()["sources"]] == [source_id]
    assert client.get(base).json()["report"] is None

    checked = finish(client, client.post(f"{base}/report", json={"key": "F minor"}))
    report = checked["result"]
    assert checked["state"] == "done" and report["key"] == "F minor" and len(report["notes"]) == 8
    sharp = [note["index"] for note in report["notes"] if abs(note["cents"]) > 20]
    assert len(sharp) == 2 and len(report["curve"]) > 100

    edits = {str(sharp[1]): {"bypass": True, "target": None}}
    saved = client.put(f"{base}/edits", json={"edits": edits}).json()
    assert saved == {"edits": edits}

    tuned = finish(client, client.post(f"{base}/tune", json={"preset": "natural"}))
    version = tuned["result"]
    assert tuned["state"] == "done" and version["label"].startswith("Natural (rubberband"), tuned
    assert version["corrected"] == 1 and version["settings"]["key"] == "F minor"
    assert client.get(version["url"], headers={"Range": "bytes=0-9"}).status_code == 206

    source = workflow.load_source(paths, source_id)
    assert source is not None
    by_engine = workflow.tune(source, presets.get(paths, "natural").settings("F minor"))
    assert by_engine.cached and by_engine.id == version["id"]

    harder = finish(
        client,
        client.post(f"{base}/tune", json={"preset": "natural", "amount": 1.0, "label": "Full"}),
    )
    assert harder["result"]["settings"]["amount"] == 1.0 and harder["result"]["id"] != version["id"]
    page = client.get(base).json()
    assert [v["label"].split(" (")[0] for v in page["tuned"]] == ["Full", "Natural"]
    assert [s["id"] for s in page["sources"]][0] == "original" and len(page["sources"]) == 3
    assert page["edits"] == edits and page["report"]["key"] == "F minor"

    scaled = finish(
        client, client.post(f"{base}/tune", json={"scale": "minor pentatonic", "label": "Penta"})
    )
    assert scaled["result"]["settings"]["scale"] == "minor pentatonic"
    tuned_file = source.folder / by_engine.file
    outside = client.post(
        f"{base}/external", files=[part("file", tuned_file)], data={"label": "Waves Tune"}
    )
    assert outside.status_code == 201
    assert [s["label"] for s in outside.json()["sources"]][-1] == "Waves Tune"
    unnamed = client.post(f"{base}/external", files=[part("file", tuned_file)], data={"label": " "})
    assert unnamed.status_code == 422

    wrong = finish(client, client.post(f"{base}/tune", json={"engine": "magic"}))
    assert wrong["state"] == "failed" and "unknown engine" in wrong["error"]
    assert client.get("/api/vocal/sources/demo/nope").status_code == 404
    stored = client.post(
        "/api/vocal/presets", json={"name": "mine", "settings": version["settings"]}
    )
    assert stored.status_code == 201
    assert "mine" in {preset["name"] for preset in stored.json()["presets"]}


def test_vocal_and_beat_are_mixed_and_mastered(
    client: TestClient, paths: Paths, settings: Settings, reference: Reference, tmp_path: Path
) -> None:
    vocal, beat, _ = fixtures.vocal_over_song()
    vocal_file = fixtures.write_wav(tmp_path / "Night Drive vox.wav", vocal)
    beat_file = fixtures.write_wav(tmp_path / "Night Drive.wav", beat)
    choices = client.get("/api/vocal/mix/choices").json()
    assert choices["default_chain"] == "modern-rap" and choices["genre_targets_db"]["hip-hop"] == -2
    assert {chain["name"] for chain in choices["chains"]} >= {"gentle", "modern-rap", "aggressive"}

    asked = {"title": "Night Drive", "genre": "hip-hop", "chain": "gentle"}
    files = [part("vocal", vocal_file), part("instrumental", beat_file)]
    done = finish(client, client.post("/api/vocal/mix", files=files, data=asked))
    result = done["result"]
    assert done["state"] == "done" and result["mastered"], done
    assert result["target_db"] == -2.0
    sung = [s for s in result["sections"] if s["after_db"] is not None]
    assert sung and all(abs(s["after_db"] - -2.0) <= 1.0 for s in sung)
    assert {file["name"] for file in result["files"]} >= {"mix", "lead_vocal", "instrumental"}
    for file in result["files"]:
        assert client.get(file["url"], headers={"Range": "bytes=0-9"}).status_code == 206
    run = client.get(f"/api/runs/{result['run_id']}").json()
    assert run["kind"] == "master" and abs(run["loudness"]["master"]["lufs"] - -14.0) <= 0.2
    assert not any((paths.root / "uploads").iterdir())

    # The job's result is shown once. What it wrote can be found again afterwards.
    (kept,) = client.get("/api/vocal/mixes").json()
    assert (kept["id"], kept["run_id"], kept["title"]) == (
        result["id"],
        result["run_id"],
        "Night Drive",
    )
    assert (kept["chain"], kept["target_db"], kept["mastered"]) == ("gentle", -2.0, True)
    assert kept["final_ratio_db"] == result["final_ratio_db"] and kept["created_at"]
    assert kept["files"] == result["files"]

    options = MixOptions(chain="gentle", title="Night Drive", genre="hip-hop")
    by_engine = mix_assistant.mix(paths, settings, vocal_file, beat_file, options)
    assert by_engine.id == result["id"]
    assert len(client.get("/api/vocal/mixes").json()) == 1, "the same mix again is the same mix"

    missing = client.post("/api/vocal/mix", files=files[1:], data=asked)
    assert missing.status_code == 422 and missing.json() == {"detail": "Choose a vocal first."}
    wide = client.post("/api/vocal/mix", files=files, data={**asked, "max_ride_db": "40"})
    assert wide.status_code == 422 and "rider" in wide.json()["detail"]
