from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from masterbench import config


def test_defaults_match_streaming_targets(data_root: Path) -> None:
    settings = config.load_settings()
    assert settings.targets.lufs_i == -14.0
    assert settings.targets.true_peak_dbtp == -1.0
    assert settings.watch_auto_master is False
    assert settings.mcp_allow_writes is False


def test_data_root_env_override_and_layout(data_root: Path) -> None:
    paths = config.get_paths()
    assert paths.root == data_root
    paths.ensure()
    assert (data_root / "Inbox" / "hip-hop").is_dir()
    assert (data_root / "references" / "house").is_dir()
    assert paths.chain_presets == data_root / "presets" / "chains"
    assert paths.db == data_root / "masterbench.db"


def test_settings_toml_overrides_nested_values(data_root: Path) -> None:
    data_root.mkdir()
    (data_root / "settings.toml").write_text(
        'notes_model = "claude-haiku-5-5"\n[targets]\nlufs_i = -10\n', encoding="utf-8"
    )
    settings = config.load_settings()
    assert settings.notes_model == "claude-haiku-5-5"
    assert settings.targets.lufs_i == -10.0 and isinstance(settings.targets.lufs_i, float)
    assert settings.targets.true_peak_dbtp == -1.0


@pytest.mark.parametrize(
    "toml",
    ["typo_key = 1\n", "[targets]\nlufs = -9\n", 'watch_auto_master = "yes"\n', "targets = 3\n"],
)
def test_bad_settings_are_rejected(data_root: Path, toml: str) -> None:
    data_root.mkdir()
    (data_root / "settings.toml").write_text(toml, encoding="utf-8")
    with pytest.raises(config.SettingsError, match="setting") as refused:
        config.load_settings()
    assert str(data_root / "settings.toml") in str(refused.value), "the file is named"


def test_a_settings_file_that_cannot_be_read_says_where_and_what(data_root: Path) -> None:
    data_root.mkdir()
    file = data_root / "settings.toml"

    file.write_text("watch_stabel_s = 3\n", encoding="utf-8")
    with pytest.raises(config.SettingsError) as typo:
        config.load_settings()
    assert str(typo.value) == (
        f"{file}: unknown setting watch_stabel_s (did you mean watch_stable_s?)"
    )

    file.write_text("[targets]\nlufs_j = -9\n", encoding="utf-8")
    with pytest.raises(config.SettingsError, match=r"did you mean targets\.lufs_i\?"):
        config.load_settings()

    file.write_text("ui_port = = 7861\n", encoding="utf-8")
    with pytest.raises(config.SettingsError) as broken:
        config.load_settings()
    assert str(broken.value).startswith(f"{file} is not valid TOML: ")
    assert "line 1" in str(broken.value)


def test_bands_are_contiguous() -> None:
    edges = list(config.BANDS.values())
    assert edges[0][0] == 20.0 and edges[-1][1] == 20000.0
    assert all(a[1] == b[0] for a, b in itertools.pairwise(edges))


def test_data_root_precedence(tmp_path: Path, isolated_state: Path, monkeypatch) -> None:
    assert config.data_root() == Path.home() / "MasterBench"
    chosen = config.set_data_root(tmp_path / "elsewhere")
    assert config.data_root() == chosen == tmp_path / "elsewhere"
    assert (isolated_state / "home").read_text().strip() == str(chosen)
    monkeypatch.setenv("MASTERBENCH_HOME", str(tmp_path / "env"))
    assert config.data_root() == tmp_path / "env", "the environment variable wins"


@pytest.mark.parametrize(
    "folder",
    [
        "Library/Mobile Documents/com~apple~CloudDocs/MasterBench",
        "Library/CloudStorage/Dropbox/MB",
        "Dropbox (Personal)/MasterBench",
        "OneDrive - Work/Music/MasterBench",
        "Google Drive/My Drive/MasterBench",
    ],
)
def test_index_stays_local_when_the_data_root_is_synced(
    tmp_path: Path, isolated_state: Path, folder: str
) -> None:
    synced = config.Paths(tmp_path / folder)
    assert synced.synced and synced.db.parent == isolated_state
    assert synced.db != config.Paths(tmp_path / folder / "other").db, "one index per data root"
    assert synced.references == tmp_path / folder / "references", "audio still syncs"
    local = config.Paths(tmp_path / "MasterBench")
    assert not local.synced and local.db == tmp_path / "MasterBench" / "masterbench.db"


def test_a_data_root_reached_through_a_link_or_in_documents_counts_as_synced(
    tmp_path: Path, isolated_state: Path
) -> None:
    drive = config.icloud_drive()
    assert drive.is_relative_to(Path.home()), "worked out from the home folder of the moment"
    assert Path.home().is_relative_to(tmp_path.parent), "which in a test is never the real one"

    documents = config.Paths(Path.home() / "Documents" / "MasterBench")
    assert not documents.synced, "Documents is only synced where iCloud Drive is set up"
    (drive / "MasterBench").mkdir(parents=True)
    assert documents.synced and config.Paths(Path.home() / "Desktop" / "MB").synced
    assert not config.Paths(Path.home() / "Music" / "MasterBench").synced

    link = tmp_path / "Shortcut"
    link.symlink_to(drive / "MasterBench", target_is_directory=True)
    linked = config.Paths(link)
    assert linked.synced and linked.db.parent == isolated_state


def test_list_settings_are_read_from_toml(data_root: Path) -> None:
    data_root.mkdir()
    (data_root / "settings.toml").write_text(
        'mcp_allow_writes = true\nmcp_allowed_dirs = ["~/Music/Bounces", "/Volumes/Audio"]\n'
        "[thresholds]\nhabit_band_db = 2\n",
        encoding="utf-8",
    )
    settings = config.load_settings()
    assert settings.mcp_allow_writes is True
    assert settings.mcp_allowed_dirs == ("~/Music/Bounces", "/Volumes/Audio")
    assert settings.thresholds.habit_band_db == 2.0
    (data_root / "settings.toml").write_text('mcp_allowed_dirs = "~/Music"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="must be a list of strings"):
        config.load_settings()
