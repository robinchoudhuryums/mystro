from __future__ import annotations

import json
import os
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import anthropic
import httpx2
import numpy as np
import pytest

from masterbench import config, fixtures
from masterbench.config import Paths, Settings
from masterbench.references import library

# What the numeric libraries read, when they load, for how many threads to start.
THREAD_LIMITS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "NUMBA_NUM_THREADS",
)

# The files that take longest, longest first (worker seconds on 2026-12-04, from 168 down
# to 45). Any file not named here follows them in its usual place.
LONGEST_FILES = (
    "test_vocal_mix.py",
    "test_auto_reference.py",
    "test_cli.py",
    "test_api_stems_vocal.py",
    "test_ui.py",
    "test_versions.py",
    "test_pipeline.py",
    "test_reference_quality.py",
    "test_track.py",
    "test_vocal_workflow.py",
    "test_curves.py",
    "test_batch.py",
)


def pytest_configure(config: pytest.Config) -> None:
    """Side by side, each worker keeps to one thread.

    A library that starts a thread for every core, in every worker, has the workers fight
    over the cores. The workers are started after this and take the limits with them; a
    run in one process (`-n 0`) is left as it was.
    """
    if config.getoption("numprocesses", None):
        for name in THREAD_LIMITS:
            os.environ.setdefault(name, "1")
    # numba keeps what it compiles on disk, beside librosa by default. Workers that fill
    # that one folder at the same moment crash (a new install has it empty, as CI does), so
    # each worker has a folder of its own, kept from run to run. numba is not loaded yet.
    worker = getattr(config, "workerinput", {}).get("workerid")
    if worker:
        os.environ["NUMBA_CACHE_DIR"] = str(config.rootpath / ".pytest_cache" / "numba" / worker)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Side by side, the longest files are handed out first.

    A file is one worker's job (`--dist loadfile`) and files go out in the order they were
    collected, so a long one that came last would leave one worker busy and the rest idle.
    """
    if not hasattr(config, "workerinput"):
        return
    rank = {name: place for place, name in enumerate(LONGEST_FILES)}
    items.sort(key=lambda item: rank.get(item.path.name, len(rank)))


@pytest.fixture(scope="session")
def fx(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Generated audio fixtures, written once per test session (so once by each worker)."""
    return fixtures.write_all(tmp_path_factory.mktemp("fixtures"))


@pytest.fixture(scope="session")
def truth(fx: dict[str, Path]) -> dict:
    return json.loads(fx["truth"].read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def isolated_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Tests never read or write the real machine's state folder or data root pointer."""
    state = tmp_path / "state"
    monkeypatch.setenv("MASTERBENCH_STATE", str(state))
    monkeypatch.delenv("MASTERBENCH_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return state


@dataclass(frozen=True)
class Shared:
    """A data folder that a file's tests all start from: made once, put back before each.

    Analyzing the same song again for every test was most of what some files did. The
    fixture that fills the folder ends with `keep()`. A test that asks for that fixture gets
    this folder as its data folder (`data_root`), as it was kept, so it can change what it
    likes. The folder stays where it is, and so the paths stored in it stay true.
    """

    paths: Paths
    # For what the fixture makes outside the data folder: bounces, stems to bring in.
    work: Path
    kept: Path

    def keep(self) -> None:
        """Remember the folder as it is now. Once: a file has one such fixture."""
        shutil.copytree(self.paths.root, self.kept)

    def fresh(self) -> Path:
        assert self.kept.is_dir(), "the fixture that fills a shared folder ends with keep()"
        shutil.rmtree(self.paths.root)
        shutil.copytree(self.kept, self.paths.root)
        return self.paths.root


@pytest.fixture(scope="module")
def shared(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Shared]:
    """Where a file keeps what its tests start from.

    What fills it runs before any test's `isolated_state`, so the state folder and the home
    folder are set here as well, for as long as the file's tests run.
    """
    base = tmp_path_factory.mktemp("shared")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MASTERBENCH_STATE", str(base / "state"))
        patch.delenv("MASTERBENCH_HOME", raising=False)
        patch.setenv("HOME", str(base / "home"))
        paths = Paths(base / "MasterBench")
        paths.ensure()
        (base / "work").mkdir()
        yield Shared(paths, base / "work", base / "kept")


@pytest.fixture
def data_root(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """The test's data folder: its own and empty, or the one its file's tests start from."""
    root = tmp_path / "MasterBench"
    if "shared" in request.fixturenames:
        root = request.getfixturevalue("shared").fresh()
    monkeypatch.setenv("MASTERBENCH_HOME", str(root))
    return root


@pytest.fixture
def paths(data_root: Path) -> Paths:
    paths = config.get_paths()
    paths.ensure()
    return paths


@pytest.fixture
def settings() -> Settings:
    return Settings()


@pytest.fixture
def reference(paths: Paths, settings: Settings, fx: dict[str, Path]) -> library.Reference:
    """The fixture reference, added to the library as the hip-hop default."""
    return library.add(paths, fx["reference"], "hip-hop", settings)


def peak_hz(segment: np.ndarray, sr: float, low_hz: float, high_hz: float) -> float:
    """Frequency of the strongest spectral peak in a range (zero-padded, interpolated)."""
    n = 1 << 19
    spectrum = np.abs(np.fft.rfft(segment * np.hanning(len(segment)), n))
    freqs = np.fft.rfftfreq(n, 1 / sr)
    window = np.flatnonzero((freqs >= low_hz) & (freqs <= high_hz))
    k = window[np.argmax(spectrum[window])]
    a, b, c = np.log(spectrum[k - 1 : k + 2])
    return float(freqs[k] + 0.5 * (a - c) / (a - 2 * b + c) * (freqs[1] - freqs[0]))


def cents(freq_hz: float, ref_hz: float) -> float:
    return float(1200 * np.log2(freq_hz / ref_hz))


class FakeAPI:
    """An HTTP stand-in behind the real SDK client, so request building is exercised."""

    def __init__(self, reply: dict, status: int = 200, stop_reason: str = "end_turn") -> None:
        self.requests: list[httpx2.Request] = []
        self.reply, self.status, self.stop_reason = reply, status, stop_reason
        self.text: str | None = None
        # Set to a category (or "none") for a request declined before any output.
        self.declined: str | None = None

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.status != 200:
            error = {
                "type": "error",
                "error": {"type": "authentication_error", "message": "bad key"},
            }
            return httpx2.Response(self.status, json=error)
        body = json.loads(request.content)
        text = self.text if self.text is not None else json.dumps(self.reply)
        message = {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": body["model"],
            "content": [
                {"type": "thinking", "thinking": "", "signature": "sig"},
                {"type": "text", "text": text},
            ],
            "stop_reason": self.stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 4000, "output_tokens": 1500},
        }
        if self.declined is not None:
            category = None if self.declined == "none" else self.declined
            details = {"type": "refusal", "category": category, "explanation": None}
            message |= {"content": [], "stop_reason": "refusal", "stop_details": details}
            message["usage"] = {"input_tokens": 4000, "output_tokens": 0}
        return httpx2.Response(200, json=message)

    def client(self) -> anthropic.Anthropic:
        http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(self))
        return anthropic.Anthropic(api_key="test-key", http_client=http, max_retries=0)

    def body(self, number: int = -1) -> dict:
        return json.loads(self.requests[number].content)
