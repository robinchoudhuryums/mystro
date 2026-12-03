"""Loading, saving and describing audio files."""

from __future__ import annotations

import hashlib
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

LOSSLESS_EXTENSIONS = frozenset({".wav", ".aif", ".aiff", ".flac"})
LOSSY_EXTENSIONS = frozenset({".mp3", ".m4a", ".aac", ".ogg", ".opus"})
AUDIO_EXTENSIONS = LOSSLESS_EXTENSIONS | LOSSY_EXTENSIONS

_BIT_DEPTHS = {"PCM_S8": 8, "PCM_U8": 8, "PCM_16": 16, "PCM_24": 24, "PCM_32": 32}
_BIT_DEPTHS |= {"FLOAT": 32, "DOUBLE": 64}
# What libsndfile calls the lossy codecs it can decode, whatever the file is named.
_LOSSY_SUBTYPES = frozenset({"VORBIS", "OPUS", "MPEG_LAYER_I", "MPEG_LAYER_II", "MPEG_LAYER_III"})
# Decoded through ffmpeg: a format libsndfile cannot open, which here means AAC.
_DECODED = "LOSSY"
# A size a writer leaves when it does not know the length yet (a stream, or not finished).
_UNKNOWN_SIZES = (0, 0xFFFFFFFF)


class AudioError(RuntimeError):
    pass


@dataclass(frozen=True)
class AudioInfo:
    format: str
    subtype: str
    sample_rate: int
    channels: int
    frames: int
    duration_s: float
    bit_depth: int | None
    lossy: bool


def is_audio(path: Path) -> bool:
    return path.suffix.lower() in AUDIO_EXTENSIONS


def is_lossy(path: Path) -> bool:
    return path.suffix.lower() in LOSSY_EXTENSIONS


def holds_lossy(path: Path) -> bool:
    """Whether a file holds lossy audio, whatever it is named. Only its start is read.

    A file that is not audio at all is not called lossy: loading it says what is wrong.
    """
    try:
        with sf.SoundFile(path) as handle:
            return handle.subtype in _LOSSY_SUBTYPES
    except sf.LibsndfileError:
        with path.open("rb") as handle:
            head = handle.read(12)
        # An MP4 container (AAC in an .m4a), a tagged MP3, Ogg, or a bare MPEG or AAC frame.
        framed = len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0
        return head[4:8] == b"ftyp" or head[:3] == b"ID3" or head[:4] == b"OggS" or framed


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _decode_with_ffmpeg(path: Path, out: Path) -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(path)]
    try:
        subprocess.run([*cmd, "-c:a", "pcm_f32le", str(out)], check=True, capture_output=True)
    except FileNotFoundError as exc:
        raise AudioError(f"cannot read {path.name}: ffmpeg is not installed") from exc
    except subprocess.CalledProcessError as exc:
        raise AudioError(f"cannot read {path.name}: {exc.stderr.decode().strip()}") from exc


def _incomplete(path: Path) -> AudioError:
    return AudioError(
        f"{path.name} is incomplete: part of the audio is missing. Wait for the bounce or the "
        "copy to finish, or make the file again."
    )


def _refuse_cut_short(path: Path) -> None:
    """Refuse a WAV or AIFF that is shorter than its own header says.

    libsndfile reads what is there and reports a shorter song, so a bounce still being
    written, or a copy that stopped, would otherwise be mastered as if it were whole.
    """
    with path.open("rb") as handle:
        head = handle.read(12)
    if len(head) < 12:
        return
    if head[:4] == b"RIFF" and head[8:] == b"WAVE":
        size = int.from_bytes(head[4:8], "little")
    elif head[:4] == b"FORM" and head[8:] in (b"AIFF", b"AIFC"):
        size = int.from_bytes(head[4:8], "big")
    else:
        return
    # One byte of slack: some writers count a final padding byte they do not write.
    if size not in _UNKNOWN_SIZES and size + 8 > path.stat().st_size + 1:
        raise _incomplete(path)


def load(path: Path) -> tuple[np.ndarray, AudioInfo]:
    """Read a file as float64 with shape (frames, channels).

    Formats libsndfile cannot open (AAC/M4A) are decoded through ffmpeg. Whether the audio
    is lossy is read from what the file holds, not from its name, and a file that stops
    before its end is refused.
    """
    if not path.is_file():
        raise AudioError(f"no such file: {path}")
    _refuse_cut_short(path)
    try:
        handle = sf.SoundFile(path)
    except sf.LibsndfileError:
        with tempfile.TemporaryDirectory() as tmp:
            decoded = Path(tmp) / "decoded.wav"
            _decode_with_ffmpeg(path, decoded)
            audio, sr = sf.read(decoded, dtype="float64", always_2d=True)
        # A name that claims a lossless format is wrong about what is inside.
        fmt = path.suffix.lstrip(".").upper() if is_lossy(path) else "AAC or similar"
        subtype = _DECODED
    else:
        with handle:
            fmt, subtype, sr = handle.format, handle.subtype, handle.samplerate
            try:
                audio = handle.read(dtype="float64", always_2d=True)
            except sf.LibsndfileError as exc:
                raise _incomplete(path) from exc
            if len(audio) < handle.frames:
                raise _incomplete(path)
    lossy = subtype in _LOSSY_SUBTYPES or subtype == _DECODED
    info = AudioInfo(
        format=fmt,
        subtype=subtype,
        sample_rate=int(sr),
        channels=audio.shape[1],
        frames=len(audio),
        duration_s=len(audio) / sr,
        bit_depth=None if lossy else _BIT_DEPTHS.get(subtype),
        lossy=lossy,
    )
    return audio, info


def tpdf_dither(audio: np.ndarray, bit_depth: int, seed: int) -> np.ndarray:
    """Quantize to integers at the given depth with triangular (TPDF) dither of ±1 LSB."""
    rng = np.random.default_rng(seed)
    scale = float(2 ** (bit_depth - 1))
    noise = rng.random(audio.shape) - rng.random(audio.shape)
    return np.clip(np.round(audio * scale + noise), -scale, scale - 1)


def save_wav(path: Path, audio: np.ndarray, sample_rate: int, bit_depth: int = 24) -> Path:
    """Write a WAV. 16-bit output is TPDF-dithered, seeded from the audio so it is repeatable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if bit_depth == 16:
        seed = int.from_bytes(hashlib.sha256(audio.tobytes()).digest()[:8], "big")
        sf.write(path, tpdf_dither(audio, 16, seed).astype(np.int16), sample_rate, subtype="PCM_16")
    elif bit_depth == 24:
        sf.write(path, audio, sample_rate, subtype="PCM_24")
    elif bit_depth == 32:
        sf.write(path, audio, sample_rate, subtype="FLOAT")
    else:
        raise ValueError(f"unsupported bit depth: {bit_depth}")
    return path
