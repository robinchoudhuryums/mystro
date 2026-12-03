from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pytest

from masterbench import audio_io, fixtures
from masterbench.audio_io import AudioError
from masterbench.config import Paths, Settings
from masterbench.references import library
from masterbench.references.library import Reference, ReferenceError
from masterbench.stems import workflow as stem_workflow


def test_first_reference_becomes_the_genre_default(paths: Paths, reference: Reference) -> None:
    assert reference.is_default and reference.spec == "hip-hop/reference"
    assert reference.path == paths.references / "hip-hop" / "reference.wav"
    assert reference.report.role == "reference"
    assert reference.report.loudness.lufs_i == pytest.approx(-8.7, abs=0.1)
    assert (paths.references / "hip-hop" / "reference.wav.analysis.json").is_file()


def test_listing_reads_cached_analyses(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path]
) -> None:
    library.add(paths, fx["pink_noise"], "house", settings, notes="flat")
    library.add(paths, fx["sine_sweep"], "hip-hop", settings)
    listed = library.list_references(paths)
    assert [(r.genre, r.name, r.is_default) for r in listed] == [
        ("hip-hop", "reference", True),
        ("hip-hop", "sine_sweep", False),
        ("house", "pink_noise", True),
    ]
    assert listed[2].notes == "flat"
    assert [r.name for r in library.list_references(paths, "house")] == ["pink_noise"]


@pytest.mark.parametrize("spec", ["hip-hop/default", "hiphop/default", "Hip Hop/reference"])
def test_resolve_accepts_loose_genre_spelling(
    paths: Paths, settings: Settings, reference: Reference, spec: str
) -> None:
    assert library.resolve(paths, spec, settings).path == reference.path


def test_resolve_accepts_a_file_outside_the_library(
    paths: Paths, settings: Settings, fx: dict[str, Path]
) -> None:
    adhoc = library.resolve(paths, str(fx["reference"]), settings)
    assert adhoc.genre == "" and adhoc.spec == str(fx["reference"])
    assert library.list_references(paths) == []


@pytest.mark.parametrize("spec", ["hip-hop/missing", "nope/default", "just-a-name"])
def test_resolve_explains_what_is_missing(
    paths: Paths, settings: Settings, reference: Reference, spec: str
) -> None:
    with pytest.raises(ReferenceError):
        library.resolve(paths, spec, settings)


def test_default_can_be_changed_and_survives_removal(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path]
) -> None:
    library.add(paths, fx["pink_noise"], "hip-hop", settings)
    library.set_default(paths, "hiphop", "pink_noise")
    assert library.get(paths, "hip-hop", "default").name == "pink_noise"
    library.remove(paths, "hip-hop", "pink_noise")
    assert library.get(paths, "hip-hop", "default").name == "reference"
    with pytest.raises(ReferenceError):
        library.set_default(paths, "hip-hop", "pink_noise")


def test_add_refuses_a_different_file_with_the_same_name(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path], tmp_path: Path
) -> None:
    impostor = tmp_path / "reference.wav"
    shutil.copy(fx["pink_noise"], impostor)
    with pytest.raises(ReferenceError, match="already exists"):
        library.add(paths, impostor, "hip-hop", settings)
    again = library.add(paths, fx["reference"], "hip-hop", settings, notes="updated")
    assert again.notes == "updated" and len(library.list_references(paths)) == 1


def test_new_genres_are_created_on_demand(paths: Paths, settings: Settings, fx) -> None:
    ref = library.add(paths, fx["reference"], "UK Garage", settings)
    assert ref.genre == "uk-garage" and "uk-garage" in library.genres(paths)
    with pytest.raises(ReferenceError, match="not an audio file"):
        library.add(paths, fx["truth"], "house", settings)


def test_a_reference_that_is_refused_leaves_nothing_behind(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path], tmp_path: Path
) -> None:
    def held() -> list[str]:
        return sorted(str(f.relative_to(paths.references)) for f in paths.references.rglob("*"))

    before = held()
    short = audio_io.save_wav(tmp_path / "take.wav", fixtures.pink_noise(1.5), fixtures.SR)
    for genre in ("hip-hop", "UK Garage"):
        with pytest.raises(AudioError, match="at least 3 s"):
            library.add(paths, short, genre, settings)
    assert held() == before and "hip-hop/reference.wav" in before
    assert not (paths.references / "uk-garage").exists(), "nor is a folder made for it left"

    # The name is free again: a sound file called the same is taken.
    sound = tmp_path / "sound" / "take.wav"
    sound.parent.mkdir()
    shutil.copy(fx["pink_noise"], sound)
    assert library.add(paths, sound, "hip-hop", settings).name == "take"

    # One that is already in the library is not removed because looking at it again failed.
    stored = paths.references / "hip-hop" / "take.wav"
    audio_io.save_wav(stored, fixtures.pink_noise(1.5), fixtures.SR)
    with pytest.raises(AudioError):
        library.add(paths, stored, "hip-hop", settings)
    assert stored.is_file() and library.get(paths, "hip-hop", "take").name == "take"


def test_removing_a_reference_removes_the_stems_made_from_it(
    paths: Paths, settings: Settings, reference: Reference, fx: dict[str, Path], tmp_path: Path
) -> None:
    def separator(staged: Path, model_file: str, out_dir: Path) -> list[Path]:
        audio, info = audio_io.load(staged)
        parts = (("Vocals", audio * 0.25), ("Instrumental", audio * 0.75))
        return [
            audio_io.save_wav(out_dir / f"x_({n})_m.wav", p, info.sample_rate, 32) for n, p in parts
        ]

    other = library.add(paths, fx["pink_noise"], "hip-hop", settings)
    twin_file = tmp_path / "same recording.wav"
    shutil.copy(fx["pink_noise"], twin_file)
    twin = library.add(paths, twin_file, "hip-hop", settings)
    theirs = stem_workflow.separate_reference(reference, runner=separator)
    kept = stem_workflow.separate_reference(other, runner=separator)
    cache = library.stems_cache(reference)
    # What a separation that broke off would leave: a folder with no list of its stems.
    broken = cache / f"another-model-{reference.report.sha256[:8]}"
    (broken / "vocals.wav").parent.mkdir()
    (broken / "vocals.wav").write_bytes(b"")
    assert theirs.dir.is_dir() and len(list(cache.iterdir())) == 3

    library.remove(paths, "hip-hop", "reference")
    assert [folder.name for folder in cache.iterdir()] == [kept.dir.name]

    # The same recording under two names shares its stems: they go with the last of the two.
    library.remove(paths, "hip-hop", other.name)
    assert kept.dir.is_dir() and np.any(kept.load("vocals"))
    library.remove(paths, "hip-hop", twin.name)
    assert list(cache.iterdir()) == []
