from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from masterbench import progress
from masterbench.api.app import create_app
from masterbench.config import Paths, Settings
from masterbench.index import open_index
from masterbench.references.library import Reference

HOME = "http://127.0.0.1:7860"


@pytest.fixture
def client(paths: Paths, settings: Settings) -> TestClient:
    return TestClient(create_app(paths, settings), base_url=HOME)


def finish(client: TestClient, started) -> dict:
    """Follow a started job to its last state."""
    assert started.status_code == 202, started.text
    last = {}
    with client.stream("GET", f"/api/jobs/{started.json()['id']}/events") as stream:
        for line in stream.iter_lines():
            if line.startswith("data: "):
                last = json.loads(line.removeprefix("data: "))
    return last


def upload(file: Path) -> dict:
    return {"file": (file.name, file.read_bytes(), "audio/wav")}


def test_choices_list_each_genre_with_its_references(
    client: TestClient, reference: Reference
) -> None:
    body = client.get("/api/master/choices").json()
    assert body["default_genre"] == "hip-hop" and body["prefer_closest"] is False
    assert body["targets"] == {"lufs": -14.0, "true_peak_dbtp": -1.0}
    hip_hop = next(genre for genre in body["genres"] if genre["name"] == "hip-hop")
    assert hip_hop["closest"] == "hip-hop/auto" and hip_hop["has_curve"] is False
    assert [(r["spec"], r["is_default"]) for r in hip_hop["references"]] == [(reference.spec, True)]
    assert hip_hop["references"][0]["lufs"] == round(reference.report.loudness.lufs_i, 1)
    house = next(genre for genre in body["genres"] if genre["name"] == "house")
    assert house["references"] == [] and "streaming-safe" in body["chains"]


def test_a_dropped_bounce_is_mastered_and_read_back(
    client: TestClient, paths: Paths, reference: Reference, fx: dict[str, Path]
) -> None:
    started = client.post(
        "/api/master",
        files=upload(fx["loop"]),
        data={"genre": "hip-hop", "reference": reference.spec},
    )
    done = finish(client, started)
    assert done["state"] == "done" and done["kind"] == "master", done
    assert not any((paths.root / "uploads").iterdir())

    run = client.get(f"/api/runs/{done['result']['run_id']}").json()
    assert (run["kind"], run["genre"], run["selected"]) == ("master", "hip-hop", "master")
    assert (run["key"], round(run["tempo_bpm"])) == ("F minor", 140)
    assert abs(run["loudness"]["master"]["lufs"] - -14.0) <= 0.2
    assert run["loudness"]["master"]["true_peak_dbtp"] <= -0.95
    assert run["target_lufs"] == -14.0 and run["limiter_db"] >= 0
    assert run["reference"] == {
        "spec": reference.spec,
        "name": reference.name,
        "picked": False,
        "why": None,
        "similarity": None,
        "others": [],
    }
    assert [source["id"] for source in run["sources"]] == ["mix", "master", "reference"]
    assert [source["lufs"] for source in run["sources"]] == [
        round(run["loudness"][role]["lufs"], 2) for role in ("mix", "master", "reference")
    ]
    for item in [*run["sources"], *run["files"]]:
        assert client.get(item["url"], headers={"Range": "bytes=0-9"}).status_code == 206, item
    assert [file["name"] for file in run["files"]] == ["master_24", "master_16"]
    assert all(finding["role"] in ("mix", "master") for finding in run["findings"])
    assert all(part["end_s"] > part["start_s"] for part in run["sections"])

    listed = client.get("/api/runs").json()
    assert (listed[0]["id"], listed[0]["title"], listed[0]["kind"]) == (
        run["id"],
        run["title"],
        "master",
    )

    again = finish(client, client.post("/api/analyze", data={"run_id": run["id"]}))
    measured = client.get(f"/api/runs/{again['result']['run_id']}").json()
    assert (measured["kind"], measured["selected"], measured["files"]) == (
        "analysis_only",
        "mix",
        [],
    )
    assert measured["track"] == run["track"] and measured["limiter_db"] is None
    assert [source["id"] for source in measured["sources"]] == ["mix", "reference"]

    result = {
        "track": run["track"],
        "candidates": [{"id": s["id"], "label": s["label"]} for s in run["sources"]],
        "ranking": ["B", "A", "C"],
        "revealed": {"A": "mix", "B": "master", "C": "reference"},
    }
    saved = client.post("/api/blind-tests", json=result)
    assert saved.status_code == 201 and saved.json()["winner"] == "master"
    with open_index(paths) as conn:
        assert [test.winner for test in progress.blind_results(conn)] == ["Master"]
    assert client.post("/api/blind-tests", json={**result, "ranking": ["A"]}).status_code == 422
    assert client.post("/api/blind-tests", json={**result, "track": "nope"}).status_code == 404


def test_the_closest_reference_can_be_asked_for(
    client: TestClient, reference: Reference, fx: dict[str, Path]
) -> None:
    done = finish(
        client,
        client.post("/api/master", files=upload(fx["loop"]), data={"reference": "hip-hop/auto"}),
    )
    assert done["state"] == "done", done
    used = client.get(f"/api/runs/{done['result']['run_id']}").json()["reference"]
    assert used["picked"] is True and used["name"] == reference.name
    assert used["why"] == "the only reference in the genre"


def test_bad_requests_are_refused_before_any_work(
    client: TestClient, paths: Paths, reference: Reference, fx: dict[str, Path], tmp_path: Path
) -> None:
    lossy = tmp_path / "song.mp3"
    lossy.write_bytes(b"not audio")
    refused = [
        client.post("/api/master", data={"reference": reference.spec}),
        client.post("/api/master", files=upload(lossy), data={"reference": reference.spec}),
        client.post("/api/master", files=upload(fx["loop"])),
        client.post("/api/master", files=upload(fx["loop"]), data={"mode": "magic"}),
        client.post("/api/analyze"),
    ]
    assert [response.status_code for response in refused] == [422] * 5
    assert refused[0].json() == {"detail": "Choose a bounce first."}
    assert "not a lossless audio file" in refused[1].json()["detail"]
    assert client.post("/api/analyze", data={"run_id": "nope"}).status_code == 404
    assert client.get("/api/runs/nope").status_code == 404
    assert client.get("/api/jobs").json() == []
    assert not (paths.root / "uploads").exists()


def test_a_failed_master_says_why_and_leaves_no_upload(
    client: TestClient, paths: Paths, fx: dict[str, Path]
) -> None:
    started = client.post(
        "/api/master", files=upload(fx["loop"]), data={"reference": "hip-hop/missing"}
    )
    failed = finish(client, started)
    assert failed["state"] == "failed" and "missing" in failed["error"]
    assert not failed["error"].startswith("Unexpected")
    assert not any((paths.root / "uploads").iterdir())


def test_references_are_suggested_for_a_bounce(
    client: TestClient, paths: Paths, reference: Reference, fx: dict[str, Path]
) -> None:
    done = finish(
        client,
        client.post("/api/master/suggest", files=upload(fx["loop"]), data={"genre": "hip-hop"}),
    )
    assert done["state"] == "done", done
    found = done["result"]["suggestions"]
    assert [(s["spec"], s["name"]) for s in found] == [(reference.spec, reference.name)]
    assert found[0]["why"] and -1 <= found[0]["similarity"] <= 1
    assert not any((paths.root / "uploads").iterdir())
    assert client.post("/api/master/suggest", files=upload(fx["loop"])).status_code == 422
    none = client.post("/api/master/suggest", files=upload(fx["loop"]), data={"genre": "house"})
    assert none.status_code == 422 and "no references in house" in none.json()["detail"]
    assert client.post("/api/master/suggest", data={"genre": "hip-hop"}).status_code == 422
