"""Paths, defaults and targets. User overrides live in <data root>/settings.toml.

The data root holds audio, runs and presets and may live in a synced folder such as iCloud
Drive. The SQLite index must not: sync services copy database files mid-write and corrupt
them. For a synced root the index goes to a local state folder instead; it is rebuilt from
the files on disk whenever it is missing.
"""

from __future__ import annotations

import difflib
import hashlib
import os
import sys
import tomllib
from dataclasses import dataclass, field, fields, is_dataclass, replace
from pathlib import Path
from typing import Any

import tomli_w

# Problem regions that do not line up with the named bands.
REGIONS: dict[str, tuple[float, float]] = {"mud": (200.0, 500.0), "harsh": (2000.0, 5000.0)}

DATA_ROOT_ENV = "MASTERBENCH_HOME"
STATE_DIR_ENV = "MASTERBENCH_STATE"
# Folders a sync client owns. A client may add to its folder's name ("Dropbox (Personal)",
# "OneDrive - Work"), so those are matched by how the name starts.
_SYNCED_FOLDERS = ("Mobile Documents", "CloudStorage")
_SYNCED_PREFIXES = ("Dropbox", "OneDrive", "Google Drive")
DEFAULT_GENRES = ("hip-hop", "house", "electronic")

# Named bands for frequency-balance deltas (Hz, low inclusive, high exclusive).
BANDS: dict[str, tuple[float, float]] = {
    "sub": (20.0, 60.0),
    "bass": (60.0, 250.0),
    "low_mids": (250.0, 500.0),
    "mids": (500.0, 2000.0),
    "upper_mids": (2000.0, 6000.0),
    "presence": (6000.0, 10000.0),
    "air": (10000.0, 20000.0),
}


@dataclass(frozen=True)
class Targets:
    lufs_i: float = -14.0
    true_peak_dbtp: float = -1.0


@dataclass(frozen=True)
class Thresholds:
    """Pre-flight warnings on input mixes (spec 5.1)."""

    already_mastered_lufs: float = -12.0
    near_full_scale_dbtp: float = -0.3
    low_crest_db: float = 8.0
    clip_run_samples: int = 3
    dc_offset: float = 0.001
    edge_silence_s: float = 2.0
    band_delta_db: float = 3.0
    low_correlation: float = 0.3
    phase_correlation: float = -0.2
    low_end_mono_corr: float = 0.9
    codec_peak_dbtp: float = -1.0
    stem_balance_db: float = 2.0
    ep_loudness_lu: float = 0.7
    ep_band_db: float = 2.5
    min_hook_contrast_lu: float = 1.5
    hook_contrast_gap_lu: float = 1.0
    sibilance_db: float = -6.0
    resonance_db: float = 8.0
    harsh_share: float = 0.5
    region_excess_db: float = 2.5
    vocal_jump_db: float = 4.0
    bass_tune_cents: float = 15.0
    bass_harmonics_db: float = -30.0
    kick_clash_db: float = -6.0
    small_speaker_hz: float = 150.0
    curve_margin_db: float = 1.0
    reference_min_s: float = 45.0
    reference_low_crest_db: float = 6.0
    lossy_cutoff_hz: float = 19500.0
    habit_band_db: float = 1.5
    habit_share: float = 0.6


@dataclass(frozen=True)
class Settings:
    targets: Targets = field(default_factory=Targets)
    thresholds: Thresholds = field(default_factory=Thresholds)
    notes_model: str = "claude-sonnet-5-5"
    notes_monthly_cap_usd: float = 5.0
    default_genre: str = "hip-hop"
    default_reference: str = "default"
    tempo_low_bpm: float = 80.0
    tempo_high_bpm: float = 160.0
    watch_auto_master: bool = False
    watch_stable_s: float = 2.0
    ui_port: int = 7860
    mcp_allow_writes: bool = False
    mcp_allowed_dirs: tuple[str, ...] = ()
    spl_target_db: float = 78.0
    break_interval_min: int = 50


@dataclass(frozen=True)
class Paths:
    root: Path

    @property
    def settings(self) -> Path:
        return self.root / "settings.toml"

    @property
    def synced(self) -> bool:
        """True when the data root sits inside a cloud-synced folder, by its own path or by
        where a symlink on the way to it leads.

        This errs toward yes. A wrong yes only keeps the index in the state folder, where it
        is rebuilt from the files; a wrong no puts a live SQLite file where a sync client
        copies it mid-write.
        """
        root = self.root.expanduser().absolute()
        return any(_in_synced_folder(path) for path in {root, root.resolve()})

    @property
    def db(self) -> Path:
        if not self.synced:
            return self.root / "masterbench.db"
        tag = hashlib.sha256(str(self.root.expanduser().absolute()).encode()).hexdigest()[:8]
        return state_dir() / f"index-{tag}.db"

    @property
    def inbox(self) -> Path:
        return self.root / "Inbox"

    @property
    def references(self) -> Path:
        return self.root / "references"

    @property
    def target_curves(self) -> Path:
        return self.root / "target_curves"

    @property
    def chain_presets(self) -> Path:
        return self.root / "presets" / "chains"

    @property
    def tuning_presets(self) -> Path:
        return self.root / "presets" / "tuning"

    @property
    def vocal_chains(self) -> Path:
        return self.root / "presets" / "vocal"

    @property
    def projects(self) -> Path:
        return self.root / "projects"

    def ensure(self) -> None:
        for directory in (
            self.inbox,
            self.references,
            self.target_curves,
            self.chain_presets,
            self.projects,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        for genre in DEFAULT_GENRES:
            (self.inbox / genre).mkdir(exist_ok=True)
            (self.references / genre).mkdir(exist_ok=True)


def icloud_drive() -> Path:
    """Where iCloud Drive is on a Mac, set up or not. Worked out when asked, from the home
    folder as it is then: a test that redirects HOME must never be handed the real one."""
    return Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs"


def _in_synced_folder(path: Path) -> bool:
    if any(part in _SYNCED_FOLDERS or part.startswith(_SYNCED_PREFIXES) for part in path.parts):
        return True
    # With iCloud Drive on, macOS can sync Desktop and Documents too, and their paths do
    # not say so. Where iCloud Drive exists, both are taken to be synced.
    home = Path.home()
    own = any(path.is_relative_to(home / name) for name in ("Documents", "Desktop"))
    return own and icloud_drive().is_dir()


def state_dir() -> Path:
    """Local, never-synced folder for the data-root pointer and, when needed, the index."""
    override = os.environ.get(STATE_DIR_ENV)
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "MasterBench"
    base = os.environ.get("XDG_STATE_HOME")
    return (Path(base) if base else Path.home() / ".local" / "state") / "masterbench"


def _pointer() -> Path:
    return state_dir() / "home"


def set_data_root(root: Path) -> Path:
    """Remember where the data root is, for every later command and the UI."""
    root = root.expanduser().absolute()
    _pointer().parent.mkdir(parents=True, exist_ok=True)
    _pointer().write_text(f"{root}\n", encoding="utf-8")
    return root


def data_root() -> Path:
    """$MASTERBENCH_HOME, else the root saved by `masterbench init --home`, else ~/MasterBench."""
    override = os.environ.get(DATA_ROOT_ENV)
    if override:
        return Path(override).expanduser()
    if _pointer().is_file():
        saved = _pointer().read_text(encoding="utf-8").strip()
        if saved:
            return Path(saved)
    return Path.home() / "MasterBench"


def get_paths() -> Paths:
    return Paths(data_root())


class SettingsError(ValueError):
    """settings.toml cannot be used as it stands. The message names the file and the fault."""


def _merge(instance: Any, overrides: dict[str, Any], where: str) -> Any:
    known = {f.name: f for f in fields(instance)}
    changes: dict[str, Any] = {}
    for key, value in overrides.items():
        if key not in known:
            near = difflib.get_close_matches(key, known, n=1)
            hint = f" (did you mean {where}{near[0]}?)" if near else ""
            raise ValueError(f"unknown setting {where}{key}{hint}")
        current = getattr(instance, key)
        if is_dataclass(current):
            if not isinstance(value, dict):
                raise ValueError(f"setting {where}{key} must be a table")
            changes[key] = _merge(current, value, f"{where}{key}.")
        elif isinstance(current, tuple):
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                raise ValueError(f"setting {where}{key} must be a list of strings")
            changes[key] = tuple(value)
        elif isinstance(value, bool) != isinstance(current, bool) or not isinstance(
            value, (int, float) if isinstance(current, float) else type(current)
        ):
            raise ValueError(f"setting {where}{key} must be {type(current).__name__}")
        else:
            changes[key] = type(current)(value)
    return replace(instance, **changes)


def load_settings(paths: Paths | None = None) -> Settings:
    """The settings: the defaults, with what settings.toml says laid over them.

    A file that is not TOML, or that names a setting that does not exist or gives one the
    wrong kind of value, raises SettingsError.
    """
    paths = paths or get_paths()
    if not paths.settings.exists():
        return Settings()
    try:
        with paths.settings.open("rb") as handle:
            return _merge(Settings(), tomllib.load(handle), "")
    except tomllib.TOMLDecodeError as exc:
        raise SettingsError(f"{paths.settings} is not valid TOML: {exc}") from exc
    except ValueError as exc:
        raise SettingsError(f"{paths.settings}: {exc}") from exc


def _layered(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in changes.items():
        both = isinstance(value, dict) and isinstance(merged.get(key), dict)
        merged[key] = _layered(merged[key], value) if both else value
    return merged


def save_settings(paths: Paths, changes: dict[str, Any]) -> Settings:
    """Merge changes into settings.toml and return the settings as they now stand.

    Only what the file already said, plus the changes, is written, so defaults stay
    defaults. Unknown names and wrong types are refused before anything is written.
    Comments in a hand-edited file are not kept.
    """
    stored: dict[str, Any] = {}
    if paths.settings.exists():
        with paths.settings.open("rb") as handle:
            stored = tomllib.load(handle)
    merged = _layered(stored, changes)
    settings = _merge(Settings(), merged, "")
    paths.settings.parent.mkdir(parents=True, exist_ok=True)
    paths.settings.write_text(tomli_w.dumps(merged), encoding="utf-8")
    return settings
