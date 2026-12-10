from __future__ import annotations

import json
import os
import signal
import threading
import time
from pathlib import Path
from typing import cast

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from masterbench import doctor, fixtures, monitoring, notify
from masterbench.api import frontend, uploads
from masterbench.api.app import Server, create_app
from masterbench.api.context import Context
from masterbench.api.jobs import CANCELLED, DONE, FAILED, QUEUED, RUNNING, JobRunner
from masterbench.config import Paths, Settings

HOME = "http://127.0.0.1:7860"


@pytest.fixture
def client(paths: Paths, settings: Settings) -> TestClient:
    return TestClient(create_app(paths, settings), base_url=HOME)


def context(client: TestClient) -> Context:
    return cast(FastAPI, client.app).state.context


def finished(client: TestClient, job_id: str) -> list[dict]:
    """Every state the event stream reports, up to and including the last."""
    states = []
    with client.stream("GET", f"/api/jobs/{job_id}/events") as stream:
        for line in stream.iter_lines():
            if line.startswith("data: "):
                states.append(json.loads(line.removeprefix("data: ")))
    return states


def test_system_reports_targets_and_data_root(client: TestClient, paths: Paths) -> None:
    body = client.get("/api/system").json()
    assert body["data_root"] == str(paths.root)
    assert body["targets"] == {"lufs": -14.0, "true_peak_dbtp": -1.0}
    assert body["default_genre"] in body["genres"]


def test_uploads_left_by_an_app_that_stopped_are_removed_at_the_next_start(
    paths: Paths, settings: Settings
) -> None:
    waiting = paths.root / "uploads"
    left, stray, fresh = waiting / "left-behind", waiting / "stray.wav", waiting / "just-sent"
    for folder in (left, fresh):
        folder.mkdir(parents=True)
        (folder / "bounce.wav").write_bytes(b"RIFF")
    stray.write_bytes(b"RIFF")
    two_days_ago = time.time() - 2 * 24 * 3600
    for old in (left, stray):
        os.utime(old, (two_days_ago, two_days_ago))

    create_app(paths, settings)

    # What another copy of the app may still be working on is left alone.
    assert sorted(entry.name for entry in waiting.iterdir()) == ["just-sent"]
    assert (fresh / "bounce.wav").exists()
    assert uploads.sweep(paths) == 0
    assert uploads.sweep(paths, older_than_s=-1) == 1 and not any(waiting.iterdir())


def test_jobs_run_one_at_a_time_in_order() -> None:
    runner = JobRunner()
    release = threading.Event()
    order: list[str] = []

    def held(progress):
        progress("holding", 0.5)
        release.wait(5)
        order.append("first")
        return {"n": 1}

    def quick(progress):
        order.append("second")
        return {"n": 2}

    first = runner.submit("test", "first", held)
    second = runner.submit("test", "second", quick)
    deadline = time.monotonic() + 5
    while runner.get(first.id).stage != "holding" and time.monotonic() < deadline:
        time.sleep(0.01)
    assert runner.get(first.id).state == RUNNING and runner.get(first.id).fraction == 0.5
    assert runner.get(second.id).state == QUEUED
    release.set()
    last = [job for job in runner.follow(second.id, quiet_s=5) if job is not None][-1]
    assert last.state == DONE and last.result == {"n": 2} and last.fraction == 1.0
    assert order == ["first", "second"]
    assert runner.get(first.id).result == {"n": 1}
    runner.shutdown()


def test_expected_errors_are_shown_as_written_and_bugs_are_marked() -> None:
    runner = JobRunner(expected=(LookupError,))

    def missing(progress):
        raise LookupError("no run abc")

    def bug(progress):
        raise ZeroDivisionError("division by zero")

    def last(job_id: str):
        return [job for job in runner.follow(job_id, quiet_s=5) if job is not None][-1]

    told = last(runner.submit("test", "missing", missing).id)
    assert (told.state, told.error) == (FAILED, "no run abc")
    broken = last(runner.submit("test", "bug", bug).id)
    assert broken.state == FAILED and broken.error == "Unexpected error: division by zero"
    with pytest.raises(LookupError):
        runner.get("nope")
    runner.shutdown()


def _last(runner: JobRunner, job_id: str):
    return [job for job in runner.follow(job_id, quiet_s=5) if job is not None][-1]


def _at_stage(runner: JobRunner, job_id: str, stage: str) -> None:
    deadline = time.monotonic() + 5
    while runner.get(job_id).stage != stage and time.monotonic() < deadline:
        time.sleep(0.01)
    assert runner.get(job_id).stage == stage


def test_a_running_job_stops_at_its_next_stage_and_a_waiting_one_is_taken_out() -> None:
    runner = JobRunner(expected=(LookupError,))
    release = threading.Event()
    did: list[str] = []

    def staged(progress):
        progress("one", 0.2)
        release.wait(5)
        try:
            progress("two", 0.5)
        except Exception:  # what a batch does with one track's failure
            did.append("carried on")
        finally:
            did.append("cleared up")
        did.append("two")
        return {"n": 1}

    def never(progress):
        did.append("ran the cancelled job")
        return {}

    def after(progress):
        did.append("next")
        return {"n": 3}

    first = runner.submit("test", "first", staged, lambda: did.append("first's upload"))
    second = runner.submit("test", "second", never, lambda: did.append("second's upload"))
    third = runner.submit("test", "third", after)
    _at_stage(runner, first.id, "one")

    # One that waits is taken out at once, and what was kept for it is dropped.
    taken = runner.cancel(second.id)
    assert (taken.state, taken.finished, taken.error) == (CANCELLED, True, None)
    assert taken.finished_at and did == ["second's upload"]
    assert _last(runner, second.id).state == CANCELLED

    # One that runs is marked, and carries on until it next reports a stage.
    marked = runner.cancel(first.id)
    assert (marked.state, marked.stopping, marked.stage) == (RUNNING, True, "one")
    assert runner.cancel(first.id) == marked, "asking twice changes nothing"
    release.set()
    stopped = _last(runner, first.id)
    assert (stopped.state, stopped.stage, stopped.fraction) == (CANCELLED, "one", 0.2)
    assert stopped.result is None and stopped.error is None and stopped.stopping is False
    # The queue goes on with the job after, and an ended job is left as it ended.
    assert _last(runner, third.id).result == {"n": 3}
    # Its own cleanup ran, nothing carried on past the stop, and the job taken out never ran.
    assert did == ["second's upload", "cleared up", "next"]
    assert runner.cancel(first.id) == stopped and runner.cancel(third.id).state == DONE
    with pytest.raises(LookupError):
        runner.cancel("nope")
    runner.shutdown()


def test_a_job_in_its_last_stage_finishes_although_it_was_asked_to_stop() -> None:
    runner = JobRunner()
    release = threading.Event()

    def one_stage(progress):
        progress("separating", 0.1)
        release.wait(5)
        progress("Done", 1.0)
        return {"stems": 4}

    job = runner.submit("test", "one stage", one_stage)
    _at_stage(runner, job.id, "separating")
    assert runner.cancel(job.id).stopping is True
    release.set()
    done = _last(runner, job.id)
    assert (done.state, done.result, done.stopping) == (DONE, {"stems": 4}, False)
    runner.shutdown()


def test_closing_the_app_stops_the_running_job_and_takes_out_the_waiting_one(
    paths: Paths, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Ctrl-C: asked at the signal, before the server waits for the page that follows the
    job, which would otherwise hold it open until the job was done."""
    app = create_app(paths, settings)
    runner = app.state.context.jobs
    release = threading.Event()
    did: list[str] = []

    def held(progress):
        progress("Matching to the reference", 0.3)
        release.wait(5)
        progress("Limiting", 0.8)
        did.append("mastered")

    running = runner.submit("master", "Mastering loop.wav", held)
    waiting = runner.submit(
        "master",
        "Mastering other.wav",
        lambda progress: did.append("ran"),
        lambda: did.append("upload gone"),
    )
    _at_stage(runner, running.id, "Matching to the reference")
    server = Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"), runner)

    server.handle_exit(signal.SIGINT, None)
    assert server.should_exit and not server.force_exit
    said = capsys.readouterr().err
    assert (
        "Mastering loop.wav: stopping when this stage is done (Matching to the reference)" in said
    )
    assert "other.wav" not in said, "a job that had not started has nothing to wait for"
    assert runner.get(waiting.id).state == CANCELLED and did == ["upload gone"]
    assert runner.get(running.id).stopping is True

    # A second Ctrl-C is the server's own "quit now"; the jobs are not asked again.
    server.handle_exit(signal.SIGINT, None)
    assert server.force_exit and capsys.readouterr().err == ""

    release.set()
    assert _last(runner, running.id).state == CANCELLED
    assert did == ["upload gone"], "neither job did any more work"


def test_following_a_quiet_job_yields_keepalives() -> None:
    runner = JobRunner()
    release = threading.Event()

    def held(progress) -> dict:
        release.wait(5)
        return {}

    job = runner.submit("test", "held", held)
    seen = []
    for state in runner.follow(job.id, quiet_s=0.05):
        seen.append(state)
        if state is None:
            release.set()
    assert None in seen and seen[-1] is not None and seen[-1].state == DONE
    runner.shutdown()


def test_the_install_check_streams_progress_to_a_result(
    client: TestClient, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The route runs the doctor's list as a job. The checks are stood in for here, so no
    plugin is scanned on a job's thread; tests/test_doctor.py runs the real ones."""

    def works(bench: doctor.Bench) -> doctor.Finding:
        assert bench.paths.root == paths.root
        return doctor.Finding("pass", "measured")

    def fails(bench: doctor.Bench) -> doctor.Finding:
        return doctor.Finding("fail", "not installed", "brew install it")

    stand_ins = (doctor.Check("one", "First", works), doctor.Check("two", "Second", fails))
    monkeypatch.setattr(doctor, "CHECKS", stand_ins)
    started = client.post("/api/system/check")
    assert started.status_code == 202
    states = finished(client, started.json()["id"])
    stages = [state["stage"] for state in states]
    assert "Second" in stages and states[-1]["state"] == DONE
    assert states[-1]["result"] == {
        "checks": [
            {"name": "one", "label": "First", "state": "pass", "found": "measured", "fix": ""},
            {
                "name": "two",
                "label": "Second",
                "state": "fail",
                "found": "not installed",
                "fix": "brew install it",
            },
        ],
        "failed": True,
    }
    assert client.get(f"/api/jobs/{states[-1]['id']}").json()["state"] == DONE
    assert [job["kind"] for job in client.get("/api/jobs").json()] == ["self-check"]
    assert client.get("/api/jobs/nope").status_code == 404
    assert client.get("/api/jobs/nope/events").status_code == 404


def test_audio_is_served_from_the_data_root_with_ranges(client: TestClient, paths: Paths) -> None:
    audio, _ = fixtures.drum_808_loop()
    file = fixtures.write_wav(paths.projects / "demo" / "mix.wav", audio)
    url = context(client).file_url(file)
    assert url == "/api/files/projects/demo/mix.wav"
    whole = client.get(url)
    assert whole.status_code == 200 and len(whole.content) == file.stat().st_size
    part = client.get(url, headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and part.content == whole.content[:100]


def test_files_outside_the_data_root_are_refused(
    client: TestClient, paths: Paths, tmp_path: Path
) -> None:
    audio, _ = fixtures.drum_808_loop()
    outside = fixtures.write_wav(tmp_path / "elsewhere" / "private.wav", audio)
    paths.settings.write_text("default_genre = 'house'\n", encoding="utf-8")
    link = paths.projects / "link.wav"
    os.symlink(outside, link)
    escape = os.path.relpath(outside, paths.root).replace("..", "%2e%2e")
    for url in (
        f"/api/files/{escape}",
        f"/api/files/{outside}",
        "/api/files/projects/link.wav",
        "/api/files/settings.toml",
        "/api/files/projects",
        "/api/files/",
    ):
        assert client.get(url).status_code == 404, url
    with pytest.raises(ValueError):
        context(client).file_url(outside)


def test_requests_from_other_sites_and_hosts_are_refused(client: TestClient) -> None:
    assert client.post("/api/session/heartbeat").status_code == 200
    assert client.post("/api/session/heartbeat", headers={"Origin": HOME}).status_code == 200
    for headers in (
        {"Origin": "https://example.com"},
        {"Origin": "http://127.0.0.1:9999"},
        {"Origin": "null"},
        {"Host": "example.com"},
        {"Host": "example.com:7861", "Origin": "http://example.com:7861"},
    ):
        refused = client.post("/api/session/heartbeat", headers=headers)
        assert refused.status_code == 403, headers
        assert client.get("/api/system", headers=headers).status_code == 403, headers

    # An image, audio or frame on another site's page sends no Origin; the browser marks it.
    for site in ("cross-site", "same-site"):
        embedded = {"Sec-Fetch-Site": site, "Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "audio"}
        assert client.get("/api/system", headers=embedded).status_code == 403, site
        followed = {
            "Sec-Fetch-Site": site,
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Dest": "document",
        }
        assert client.get("/api/system", headers=followed).status_code == 403, site
        assert client.get("/compare", headers=followed).status_code != 403, "a link to a page"
        framed = {**followed, "Sec-Fetch-Dest": "iframe"}
        assert client.get("/compare", headers=framed).status_code == 403, site
    for site in ("same-origin", "none"):
        assert client.get("/api/system", headers={"Sec-Fetch-Site": site}).status_code == 200


def test_session_tracks_level_and_breaks(
    client: TestClient, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []
    monkeypatch.setattr(notify, "notify", lambda title, message, url=None: sent.append(message))
    start = client.get("/api/session").json()
    assert (start["calibrated"], start["break_due"], start["break_interval_min"]) == (
        False,
        False,
        50,
    )
    assert client.post("/api/session/calibrated").json()["calibrated"] is True

    session = monitoring.load_session(paths, start["id"])
    early = session.started_at.replace(session.started_at[:4], str(int(session.started_at[:4]) - 1))
    file = monitoring.sessions_dir(paths) / f"{session.id}.json"
    file.write_text(file.read_text().replace(session.started_at, early, 1), encoding="utf-8")

    due = client.post("/api/session/heartbeat").json()
    assert due["break_due"] is True and due["minutes_since_break"] > 50
    client.post("/api/session/heartbeat")
    assert len(sent) == 1
    noise = client.get("/api/session/calibration").json()
    assert noise["level_dbfs"] == -20.0 and client.get(noise["url"]).status_code == 200
    rested = client.post("/api/session/break").json()
    assert rested["break_due"] is False and rested["minutes_since_break"] == 0


def test_front_end_routes_fall_back_to_the_page(
    paths: Paths, settings: Settings, tmp_path: Path
) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<title>MasterBench</title>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("no", encoding="utf-8")
    client = TestClient(create_app(paths, settings, dist), base_url=HOME)
    for route in ("/", "/compare", "/vocal/mix"):
        assert "MasterBench" in client.get(route).text
    assert client.get("/assets/app.js").text == "console.log(1)"
    assert client.get("/favicon.svg").text == "<svg/>"
    assert "MasterBench" in client.get("/%2e%2e/secret.txt").text
    missing = client.get("/api/nope")
    assert missing.status_code == 404 and missing.json() == {"detail": "no such route"}


def test_without_a_build_the_page_says_so(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 503 and "has not been built" in page.text
    assert client.get("/api/system").status_code == 200


def test_a_build_is_stale_when_a_source_is_newer(tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "src").mkdir(parents=True)
    for name in ("index.html", "package.json", "vite.config.ts", "tsconfig.json", "src/main.tsx"):
        (web / name).write_text("x", encoding="utf-8")
    assert frontend.needs_build(web)
    (web / "dist").mkdir()
    built = web / "dist" / "index.html"
    built.write_text("built", encoding="utf-8")
    later = built.stat().st_mtime + 10
    os.utime(built, (later, later))
    assert not frontend.needs_build(web)
    os.utime(web / "src" / "main.tsx", (later + 10, later + 10))
    assert frontend.needs_build(web)


def test_a_missing_node_is_explained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "package.json").write_text("{}", encoding="utf-8")
    (web / "package-lock.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(frontend, "web_dir", lambda: web)
    monkeypatch.setattr(frontend.shutil, "which", lambda name: None)
    with pytest.raises(frontend.FrontendError, match="brew install node"):
        frontend.ready()
    with pytest.raises(frontend.FrontendError, match="not built"):
        frontend.ready(build_if_stale=False)
