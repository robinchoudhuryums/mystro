"""The errors the engine raises on purpose: bad input, missing files, refused requests.

Front ends show these to the user as they are. Anything else is a bug.
"""

from __future__ import annotations

from masterbench import audio_io
from masterbench import track as track_tools
from masterbench.master import chain
from masterbench.master.matchering_engine import MasteringError
from masterbench.notes import mix_notes
from masterbench.preview import streaming
from masterbench.references import library, target_curve
from masterbench.release import versions as alternate_versions
from masterbench.stems import separate as stem_separation
from masterbench.vocal import engines as vocal_engines
from masterbench.vocal import mix_assistant
from masterbench.vocal import scales as vocal_scales
from masterbench.vocal import tuning as vocal_tuning
from masterbench.vocal import workflow as vocal_workflow

ENGINE_ERRORS: tuple[type[Exception], ...] = (
    MasteringError,
    library.ReferenceError,
    audio_io.AudioError,
    streaming.PreviewError,
    chain.ChainError,
    stem_separation.StemError,
    mix_notes.NotesError,
    track_tools.TrackError,
    target_curve.CurveError,
    alternate_versions.VersionError,
    vocal_workflow.VocalError,
    vocal_tuning.TuningError,
    vocal_scales.ScaleError,
    vocal_engines.EngineError,
    mix_assistant.MixError,
    LookupError,
)
