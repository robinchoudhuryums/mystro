# Build notes

Working versions, API differences from the plan, and things still to verify on the Mac.
Updated at the end of each phase.

## Phase 0: verification spike (2026-11-24)

Run with `uv run python scripts/verify_stack.py`. It generates the fixtures, exercises each
library on them, and prints PASS / SKIP / FAIL per check.

**Where it ran:** a Linux x86_64 container, not the MacBook. 13 checks passed and 1 skipped
(plugin loading: no VST3/AU plugins exist there). Everything in
[Still to verify on the Mac](#still-to-verify-on-the-mac) is untested until the spike is
re-run there.

### Versions that work together

One uv environment on Python 3.12 holds everything; no subprocess environments were needed.

| Package | Version | | Package | Version |
|---|---|---|---|---|
| python | 3.12 | | audio-separator | 0.48.0 |
| matchering | 2.0.6 | | torch | 2.15.0 |
| pedalboard | 0.9.26 | | onnxruntime | 1.32.0 |
| pyloudnorm | 0.2.0 | | mcp | 2.3.0 |
| librosa | 1.0.1 | | gradio | 6.32.0 |
| numpy | 2.5.5 | | typer | 0.29.2 |
| scipy | 1.18.1 | | watchdog | 7.1.1 |
| numba | 0.68.1 | | anthropic | 2.13.0 |
| soundfile | 0.14.0 | | plotly | 7.1.0 |
| pyworld | 0.3.5 | | ffmpeg (Ubuntu) | 6.1.1 |
| pyrubberband | 0.4.0 | | rubberband CLI | 3.3.0 |

Exact pins are in `uv.lock`.

### Findings that change the plan

| Area | Finding | Consequence |
|---|---|---|
| MCP SDK | 2.x renamed `FastMCP` to `MCPServer` (`from mcp.server.mcpserver import MCPServer`). `mcp.server.fastmcp` no longer exists. | Phase 7 uses `MCPServer`. `server.run("stdio")` and the `@server.tool()` decorator are unchanged. |
| MCP SDK | A tool returning bare `dict` sends text only. A typed return (`dict[str, float]`, a TypedDict or a pydantic model) is needed for `structured_content` and an output schema. | Give every MCP tool a typed return. |
| MCP SDK | `mcp.Client` accepts an `MCPServer` instance directly and connects in-process. | Tool-schema tests need no subprocess. |
| Matchering | The 16-bit result is a plain `sf.write(..., "PCM_16")`: no dither. | We write the 16-bit file ourselves with TPDF dither from the 24-bit/float result (5.2 step 4). |
| Matchering | `Result(use_limiter=False, normalize=False)` peaked at +6.2 dBFS on the fixture. | That path must be written as float and always followed by our limiter. Never write it as PCM. |
| Pedalboard | `Limiter(threshold_db=-1.0)` still produced a 0.00 dBFS sample peak and +1.72 dBTP after a +12 dB push. It is not a ceiling and not true-peak aware. | The final limiter needs our own true-peak stage: measure 4x-oversampled peak after the chain and trim, or build a lookahead limiter. Decide in Phase 1. |
| pYIN on 808s | On the bass fixture, raw `librosa.pyin` slipped an octave low on 1 of 8 notes and read about +5 cents on the rest. | 5.17 uses pYIN for note finding, then a zero-padded FFT peak per note (checking the octave above). That gave under 0.1 cents error. The spike has the reference implementation (`refine_pitch`). |
| Tempo | `librosa.beat.beat_track` returned 69.8 BPM for the 140 BPM loop. | Tempo needs a half/double-time rule (genre prior or onset density) in Phase 6. |
| pyworld | 0.3.5 imports `pkg_resources`, which setuptools 81+ removed. | `setuptools<81` is pinned as a dependency. |
| pyworld | Synthesis output was 220 samples longer than the input (padding to a frame boundary). Rubber Band returned the exact length. | Phase 8 trims or pads WORLD output to meet the sample-exact criterion. |
| audio-separator | 0.48.0 imports `audioread` without declaring it (librosa 1.0 dropped it). | `audioread` is an explicit dependency. |
| Loudness | pyloudnorm matched `ffmpeg ebur128` within 0.06 LU on all five fixtures; the 4x `resample_poly` true peak matched within 0.10 dB. | The Phase 2 criterion (±0.1 LU) is reachable with the planned approach. |
| SQLite | `references` is an SQL keyword. | The table is named `reference_tracks`. |

### Layout decisions

- The repo root is the project root (`pyproject.toml` at the top), not a nested `masterbench/`.
- Migrations live in `src/masterbench/migrations/` and load through `importlib.resources`,
  so they ship inside the package instead of depending on the repo checkout.
- Run IDs are text primary keys (the run folder name), since the manifests are the source
  of truth and the DB is rebuilt from them.
- Fixtures come from `masterbench.fixtures` and are generated per test session into a temp
  folder. No audio is committed; `.gitignore` blocks audio extensions repo-wide.
- Stem separation is a normal dependency, not an extra, so `uv run` never uninstalls it.
- `MASTERBENCH_HOME` overrides the `~/MasterBench` data root (tests use it).

### Other observations

- Separation: `UVR-MDX-NET-Inst_HQ_3.onnx` split the 14 s loop in 13.7 s on 4 CPU cores
  (about real time). Models download from GitHub releases on first use.
- Codecs: the true-peak change after an encode/decode round trip on the fixture reference was
  +0.05 dB (Vorbis q9), +0.01 dB (AAC 256k) and -0.33 dB (Opus 160k). Real masters will move
  more; this only proves the measurement path.
- Rubber Band: `pyrubberband.pitch_shift(..., rbargs={"--fine": "", "--formant": ""})` selects
  the R3 engine with formant preservation and hit the requested shift exactly.
- Matchering imports `scipy.ndimage.filters`, which SciPy 2.0 will remove. It works on
  1.18 with a deprecation warning; hold SciPy below 2 when that release arrives.

## Phase 1: mastering MVP (2026-11-24)

### What was built

`masterbench master|analyze|reindex|watch|ui|ref`, the engine behind them, and a Gradio app
with Master and Library tabs. 110 tests pass.

### Decisions

- **Final limiter:** our own (`master/limiter.py`), because Pedalboard's does not hold a
  ceiling. Per-sample required gain comes from the 4x-oversampled peak across both channels
  (linked, so the stereo image does not move), is held over a 5 ms lookahead, released at
  40 dB/s and smoothed. A last static trim absorbs the overshoot the gain changes themselves
  cause, which makes the ceiling a guarantee. The release is deliberately slow for a peak
  limiter: 808 material distorts when gain recovers inside a bass cycle.
- **Loudness targeting:** `finalize()` applies make-up gain, limits, measures, and corrects
  until within 0.05 LU. If the target would need more than 6 dB of limiting it backs off and
  the master comes out quieter than asked, with `off_target` and `heavy_limiting` flags.
- **Matchering always runs with its limiter and normalization off.** One path, one limiter.
  Its internal sample rate is set to the mix's rate, so a 48 kHz bounce stays 48 kHz.
- **Short-term, momentary and LRA** are computed here (K-weighting from pyloudnorm's filter
  class, sliding windows at a 100 ms hop, EBU Tech 3342 gating for LRA). Integrated loudness
  still comes from pyloudnorm.
- **Takes of a song share a track:** `Song v3.wav`, `Song_mix2.wav` and `Song bounce 4.wav`
  all land in project `song`. Only suffixes introduced by v/ver/mix/bounce/master are
  stripped, so `Track 7.wav` stays `track-7`. `--title` overrides it.
- **Watch folder dedupes by content hash**, so restarting the watcher or re-copying a file
  does not create another run.
- **16-bit export** is TPDF-dithered here, seeded from the audio so identical input gives an
  identical file.

### Measurements

| Check | Result |
|---|---|
| Loudness vs `ffmpeg ebur128`, six fixtures | integrated ±0.1 LU, short-term and momentary max ±0.15, LRA ±0.2, true peak ±0.15 dB (ffmpeg prints one decimal) |
| Fixture loop mastered to the default target | -14.0 LUFS, -1.0 dBTP, 0.7 dB of limiting, one limiter pass |
| Ceiling under heavy limiting (+18 dB push) | held at 4x oversampling; an 8x measurement read up to 0.09 dB higher |
| 206 s, 48 kHz track end to end (4 CPU cores, Linux) | 20 s: validate 5, Matchering 4, limiter 7, export and analysis 4 |
| Same input and settings twice | byte-identical 24-bit and 16-bit files |

### Known gaps

- The limiter's true peak is a 4x estimate, as BS.1770 asks for and as ffmpeg measures. A
  finer meter can read higher. How much was put too low here at first ("under 0.1 dB");
  measured on 2026-12-02 with a 16x meter, an ordinary master at the -14 LUFS target reads
  0.002 dB over the -1.0 dBTP ceiling and the fixture pushed 18 dB into the limiter
  0.036 dB over (an earlier reading with another interpolator gave up to 0.3 dB). Decided
  on 2026-12-03: 4x stays. The ceiling is a promise on a 4x meter, the default ceiling
  leaves a full dB under 0, and limiting against a finer meter would cost time on every
  master to move a figure nothing downstream reads. `OVERSAMPLE` in `master/limiter.py`
  is the one number to raise if that ever changes.
- `mg.log` is process-global, so two masters in parallel threads would share Matchering's
  log handlers. Jobs run one at a time today.
- The UI stores an uploaded file's Gradio temp path as `original_path` in the manifest.
  The copy under `projects/<slug>/input/` is what matters.

## Phase 2: compare, analyze, streaming previews, progress (2026-11-24)

### What was built

Spectrum, band and stereo analysis with flags; codec previews and platform gains
(`masterbench preview RUN_ID`); the A/B/C player; Compare, Analyze and Progress tabs.
140 tests pass.

### Decisions

- **One spectral pass per file:** Welch auto- and cross-spectra (32768-sample segments) feed
  the smoothed spectrum, the band levels and every stereo figure. Band correlation is the
  real part of the cross-spectrum over the band, so no per-band filtering is needed.
- **Equal-loudness comparison by construction:** band levels and spectra are stored in dB
  relative to the file's integrated loudness. A delta between two files is a subtraction.
- **Stereo flags have a dead zone:** correlation below -0.2 is a phase problem; between
  there and +0.3 it is "wide". Uncorrelated noise sits near 0 and must not read as broken.
- **Player:** every source is decoded up front and all play together from one start time,
  each through a gain node. The selected one is audible; switching is a 15 ms crossfade.
  That makes sync exact and removes the need for seeking on a switch. Matching plays every
  source at the level of the quietest one, so nothing clips. Cost: decoded audio for all
  sources sits in memory (about 90 MB per 4-minute stereo source at 48 kHz).
- **Blind mode** shuffles the order, hides names and levels, forces level matching, and
  records the ranking and the mapping.
- **Analysis-only runs compare against the genre's default reference** when there is one,
  so watch-folder results already say where the balance is off.

### Measurements

| Check | Result |
|---|---|
| Pink noise band levels | equal energy per octave within 0.6 dB across the seven bands |
| Matchering on the fixture loop | worst band delta vs the reference drops from 2.5 dB (mix) to 1.2 dB (master) |
| Codec round trip of the -14 LUFS fixture master (-1.05 dBTP) | Vorbis -0.98, AAC -0.88, Opus 128k -0.64 dBTP; all within 2 samples of the master's timing |
| Player in headless Chromium | playhead +9 ms across a switch, one audible source, matched loudness spread 0.000 LU |
| Full analysis of a 206 s, 48 kHz file | 6.6 s |

The Opus result is worth knowing: even a master held to -1 dBTP came back at -0.64 dBTP on
this fixture, and the preview then suggests a -1.5 dBTP ceiling.

### Known gaps

- Spotify's rules were first taken from search-result quotes; they were checked against
  the live article in Phase 4 and match.
- The player has only been run headless. Crossfade clicks, the feel of the loop buttons and
  memory use with long tracks need ears and a real browser.
- Loop points are set at the playhead with two buttons; there is no waveform or drag.
- Platform normalization is reported, not auditioned. Spotify's Loud-mode limiter is
  described in the message but not simulated.
- Runs made in Phase 1 have no stored spectrum; the Analyze tab says so and a new
  `analyze` or `master` run fills it in.

## Phase 3: chains and plugins (2026-11-24)

### What was built

`master/chain.py` and `master/presets.py`, three packaged presets (`streaming-safe`,
`gentle-glue`, `warm`), `--pre` / `--post` (alias `--preset`) on `master`,
`masterbench preset list|show|add-plugin`, `masterbench plugins`, chain pickers on the
Master tab and a preset editor with plugin scan in the Library tab. 172 tests pass.

### Findings

Plugin hosting was tested for real with free VST3s (`zam-plugins`, `dragonfly-reverb-vst3`
from the Ubuntu archive), which the Phase 0 spike had to skip.

| Finding | Consequence |
|---|---|
| `load_plugin`, `.parameters` (min, max, units), `.raw_state` and processing all work headless. Output was bit-identical between two fresh instances of each stereo plugin tried. | A preset stores `path`, `parameters` and base64 `state`; reloading reproduces the audio within 1e-6. |
| Mono-only plugins (ZamComp, ZamEQ2, ZamTube) raise `ValueError` on stereo input. | The chain runs them once per channel (dual mono). |
| ZamEQ2 returns NaN at its own default settings. | Every stage's output is checked; NaN or infinity stops the chain with a clear error instead of reaching the limiter. |
| DPF-based plugins expose host values (`buffer_size_frames`, `sample_rate_frames`) as parameters. | They are captured like any other parameter; setting them back was harmless here. |
| Scanning loads each bundle to read its names, and some plugins print to stderr while loading. | Scanning is on demand (button or `masterbench plugins`), never at startup. |
| Pedalboard's compressor with a 1 ms attack raises the crest factor of the 808 loop: the click passes, the body is squashed. | Expected behaviour, noted because the packaged `gentle-glue` uses a 30 ms attack for that reason. |

### Decisions

- The packaged presets are starting points made up for this project, not tuned by ear.
- Preset names are restricted to `[a-z0-9_-]`, so a name can never leave the presets folder.
- The full resolved preset (modules and plugin state) is written into `run.json`, so a run
  stays reproducible after the preset file changes.
- Built-in modules run in float32 inside Pedalboard; the pipeline converts back to float64.

### Known gaps

- Robin's own plugins, Audio Units and Waves WaveShell are untested (no macOS, no licences).
- No slider UI for plugin parameters and no native editor window.
- A hosted plugin's reported latency is left to Pedalboard; only length preservation is
  checked. A plugin with lookahead that Pedalboard does not compensate would shift the audio.

## Phase 4: stems (2026-11-24)

### What was built

`masterbench separate`, `stems import|list`, `rebalance`; the Stems tab; stem solos in the
A/B/C player; iCloud-safe data root (`init --icloud`). 204 tests pass.

### Findings

| Finding | Consequence |
|---|---|
| audio-separator scales any output stem that peaks above its `normalization_threshold` (0.9 by default), each stem on its own. | That silently changes the balance between stems. The wrapper stages the input at a 0.5 peak, sets the threshold to 1.0, and scales the stems back. |
| It always works and writes at 44.1 kHz, whatever the input. | Stems are resampled and trimmed to the source's rate and length. For a 48 kHz bounce the stems then sum to within about -33 dB of the mix, because content above 22 kHz is gone. |
| With `use_soundfile=True` the output keeps the input's subtype. | The staged input is float, so stems come back as float and nothing is clipped. |
| Demucs weights come from `dl.fbaipublicfiles.com`, MDX and Roformer weights from GitHub. | Both hosts must be reachable on first use of a model. |
| On the fixture song, `demucs-4-fast` measured drums at -7.61 dB and bass at -3.69 dB relative to the mix; the true stems give -7.56 and -3.60. | Drum and bass ratios from separation look trustworthy. |
| Neither model treats the synthetic sawtooth "vocal" as a voice (Demucs filed it under "other"). | Vocal-to-beat on separated stems cannot be validated with fixtures. Needs a real song. |
| Separation ran at about real time on 4 CPU cores (14 s of audio in 14 to 16 s). | An M2 with CoreML should be several times faster; unmeasured. |

### Decisions

- **Reference comparison uses separated reference stems**, cached in
  `references/<genre>/.stems/`. When the mix's stems are real (from Logic) and the
  reference's are separated, the comparison mixes exact and estimated numbers; the flag
  threshold is 2 dB to leave room for that.
- **Rebalance never limits.** Gains are capped at ±6 dB per stem; if the new sum would peak
  above -1 dBFS the whole mix is turned down and the amount reported.
- **A rebalanced mix is mastered as a new run of the same track**, so it lines up next to
  the original master in the Compare tab.
- **Role guessing** for Logic stems is by file name (vocal/vox/lead/adlib, drum/kick/snare/hat,
  bass/808/sub, beat/instrumental; everything else is "other") and can be overridden.

### Spotify's article, read directly

`support.spotify.com` is now reachable from the build environment, and the article matches
what Phase 2 implemented. Two additions came out of it: the `loud_for_spotify` flag (masters
louder than -14 LUFS should peak under -2 dBTP), and a note that album playback uses one
gain for the whole album, which the EP mode in Phase 5 should report.

### Known gaps

- Stem diagnostics are stored as `diagnosis.json` beside the stems but are not in the
  SQLite index yet, so the progress tracker cannot trend them. That belongs with habit
  detection in Phase 7.
- `roformer-2` and `demucs-4` were not run (large and slow on CPU).
- Manifests store absolute paths, so a data root shared between two Macs with different
  user names would need those rewritten.

## Phase 5: batch, AI notes, Quick Action (2026-11-24)

### What was built

`masterbench batch`, `masterbench notes`, `master --notify`, a Batch tab, AI mix notes in
the Analyze tab, `quick_action/`. Robin's cycle workflow commands were added under
`.claude/commands/`. 222 tests pass.

### Findings

| Finding | Consequence |
|---|---|
| anthropic SDK 2.13 sends the key as `Authorization: Bearer` under API version `2026-10-21`, not `x-api-key`. | Nothing to do in our code; noted because older examples show the other header. |
| Claude Sonnet 5.5 rejects forced tool choice and disabled thinking. | Notes use structured output (`output_config.format` with a JSON schema) and leave thinking adaptive, steering depth with `effort: medium`. |
| Sonnet 5.5 can decline a request (`stop_reason: "refusal"`). | The request opts into the API's server-side fallback (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`). A refusal that survives it is an error and nothing is saved. Haiku has no server-side fallback, so it is called without one. |
| Matching every track of a set to one reference pulls their tone together. | In a batch, band outliers are rare by construction; the report mostly earns its keep on loudness, peaks, and tracks given different chains or references. |
| A full payload for one run is about 12 kB of JSON. | Roughly 4k input tokens: about 2 to 4 cents per run on Sonnet 5.5, under a tenth of a cent on Haiku 5.5. |

### Decisions

- **What is sent:** track title and genre, targets and chain module names, loudness, band
  levels and deltas, a third-octave spectrum, stereo figures, a short loudness curve, the
  flags, and stem and streaming figures when they exist. Paths, hashes and file names are
  left out. *(2026-12-01: that was untrue for stems, whose names are file names; they now
  go by role. See "Broad scan".)*
- **Cost control:** an offline estimate before sending, the real cost from the response's
  token counts, a monthly cap (`notes_monthly_cap_usd`, default $5) checked against the
  notes stored on disk, and reuse of a stored answer when measurements, intent, model and
  prompt version are all unchanged. *(2026-12-01: the cap is now counted from one record
  per paid request in `spend/`, because a run's single `notes.json` is replaced by the
  next question.)*
- **Prices are a table in the code** (`PRICES`), from the published per-token rates on
  2026-11-24. They need updating by hand if rates change.
- **Batch consistency** compares each master with the set's median: loudness beyond 0.7 LU,
  a band beyond 2.5 dB, or a loudest section beyond 1.4 LU is flagged. "Loudest section" is
  the short-term loudness maximum until real sections arrive in Phase 6.

### Known gaps

- **No live API call has been made.** There is no key in the build environment, and network
  secrets cannot be stored for Anthropic's own hosts. The first real `masterbench notes`
  run is the test.
- The Quick Action script and its Automator steps are untried.
- Album-mode normalization is described in the batch report but not computed, because
  Spotify's article does not say how the album gain is derived.

## Phase 6: deep analysis (2026-11-24)

### What was built

Key and tempo, sections, problem detectors, 808 tools, reference quality and suggestions,
genre target curves with curve-match mastering, speaker simulation.
New commands: `master --curve`, `curve build|show`, `ref suggest|refresh`, `sections`, `key`,
`lowend`, `speakers`. The Analyze tab shows key, tempo, sections and the low-end table and
lets them be corrected; the player has jump buttons for sections and flagged moments.
291 tests pass.

### Findings

| Finding | Consequence |
|---|---|
| Comparing a few seconds either side of a point splits a looped beat at every bar where the 808 note changes. | Section boundaries are judged over eight bars either side (from the detected tempo; 12 s without one). A 15-times-repeated loop then reads as one section. |
| Deciding hook versus verse by level alone fails exactly when it matters: a hook 1 LU over its verse looks like the verse. | Sections are grouped by timbre first; the loudest group is the hook. The weak hook is then recognised and flagged. |
| A level-step search alone finds boundaries to within 0.5 s; timbre clustering alone is 1 to 2 s off. | Level steps place the boundary; timbre boundaries are kept only where no step is within 2.5 s. |
| On a full mix the sibilance detector fires on every hi-hat. | Sibilance runs on vocal stems only (in the stem diagnosis). |
| A held note and a resonance are the same thing in a long-term spectrum. | Narrow peaks within 20 cents of a musical pitch are skipped; others must be present 60% of the time their region sounds. A resonance that lands on a note is missed. |
| A kick landing on a held 808 breaks the pitch track in two. | Consecutive notes of the same pitch within 0.3 s are rejoined. |
| Low-passed noise looks pitched to pYIN. | A note needs its spectral peak 32 dB above the low band's median, and a fundamental under about 160 Hz. |
| MP3 at 128 kbps cuts off at 17 kHz on the fixture; at 320 kbps the cutoff is 20.5 kHz. | A cutoff under 19.5 kHz is called a lossy rip, whatever the file extension. High-bitrate lossy files pass on spectrum and are only cautioned for their format. |
| EQ changes loudness, and levels are relative to loudness. | The matching EQ is refined over up to four passes; on pink noise it ends within 0.05 dB of the curve. |
| The loop fixture's planted detuned note is now found everywhere. | Tests that expected "no flags" on the loop now expect exactly that one. |

### Measurements

| Check | Result |
|---|---|
| Detuned 808 note (planted +35 cents) | read as +35.0 to +35.1 cents, from the full mix |
| Section boundaries on the 69 s fixture song | within 0.75 s of the truth, kinds all correct, at both strong and weak contrast |
| Curve match on pink noise, three-reference curve | within 0.05 dB in every band (criterion: 1 dB); bit-identical on repeat |
| Full analysis of a 206 s, 48 kHz mix (4 CPU cores) | 16 s, up from 7 s before this phase |
| Whole test suite | 291 tests, about 10 minutes |

### Known gaps

- **Nothing here has been run on real music.** Thresholds for section grouping, the
  detectors and reference quality came from synthetic fixtures.
- Section kinds are guesses. A song whose hook is quieter than its verse will be labelled
  backwards; hand-set sections fix that per track.
- 808 glides and slides are not modelled; a sliding note is dropped or read at one pitch.
- The kick/808 clash needs drum and bass stems (Logic stems or a four-stem separation).
- Speaker profiles are plausible EQ shapes, not measurements of real devices.
- Section markers are typed, not dragged on a waveform.
- With two or three references a curve's range is narrow, so small differences fall
  outside it. It becomes meaningful with five or more.
- essentia was not evaluated as an alternative key detector.
- Stem diagnostics and low-end results are still not in the SQLite index.

## Phase 7: MCP server, alternate versions, listening sessions, habits (2026-11-24)

### What was built

`release/versions.py` (instrumental and a cappella), habit detection in `progress.py`,
`notes/trends.py` (AI trend summary), `monitoring.py` (calibration noise, sessions, break
reminders, fresh-ears queue) and `mcp_server.py` (ten tools).
New commands: `versions`, `habits`, `trends`, `calibrate`, `mcp`. New tabs: Release and
Settings; Progress gained habits, a song-shape chart and the trend summary; Compare gained
the fresh-ears queue. Migration 004 adds hook contrast and in-tune share to the index.
320 tests, about 13 minutes.

### Findings

| Finding | Consequence |
|---|---|
| The plan's static transfer (master spectrum over mix spectrum, smoothed) reproduces a Matchering master only to -18.7 dB. Matchering's mid and side EQs differ, and smoothing throws away what it did. | The locked process is fitted by least squares on mid and side separately (cross-spectrum over mix spectrum, 8192-tap FIR). That reaches about -35 dB. |
| A curve-match master is EQ plus gain, both stored in `run.json`. | It is replayed exactly on each part; the remaining -38 dB before limiting is the limiter's own work, and with the same limiter on the sum the difference is under -70 dB. |
| Saturation and compression depend on level, so no process applied to the parts separately can add up to the master. | Chains made only of filters and gain stay exact; anything else is fitted and flagged `fitted_processing`. With the `warm` post-chain the fit still reaches -30 dB. |
| Three out of three is weak evidence. | Confidence is the Wilson lower bound: 0.44 for 3 of 3, 0.57 for 5 of 5, 0.68 for 8 of 8. |
| Band levels are relative to integrated loudness, and on the loop the sub carries much of the loudness. An 8 dB sub cut moved the sub delta from -0.7 to -3.9 dB and every band from low-mids to presence from about +2 to about +5 dB. | **A habit list does not say which band is the cause.** The seeded cut is reported as sub under, and also as four bands over plus `mud` and `harsh` on 5 of 5, all at the same confidence. A control run of the same loops has no sub habit. See the known gaps. |
| MCP SDK 2.x turns an unexpected exception into "Error executing tool" plus a traceback. | Engine errors the user can act on are re-raised as `ToolError` with the engine's own message. |
| The fixture loop cannot be pushed to -10 LUFS within the limiter's 6 dB budget; it lands near -10.5. | Nothing changed; the run carries `off_target` and `heavy_limiting`. Noted because a test assumed otherwise. |

### Measurements

| Check | Result |
|---|---|
| Instrumental + a cappella vs master, before limiting, Matchering run | -34.7 dB (set error: -25 dB) |
| The same, curve-match run | -38.1 dB; with a linear pre-chain -46.6 dB; with a saturating post-chain (fitted) -30.3 dB |
| Calibration noise | -20.00 dBFS RMS, over 99% of its power between 500 Hz and 2 kHz |
| `compare_runs` reply | under 3 kB of JSON; `get_analysis` under 12 kB |

### Known gaps

- **No Claude model has called the MCP tools in a conversation.** The SDK client has, in
  process and over stdio, and `claude mcp list` reports the server connected.
- The trend summary, like the mix notes, has only met a stand-in for the API.
- Versions are files beside the project, not runs: not indexed, not in the player, 24-bit
  only, and remade from scratch each time.
- Stems exported from Logic through a processed mix bus will not add up to the bounce. The
  tool reports by how much and carries on; the versions are then only as close as that.
- **One cause can show up as several habits.** A cut in the band that carries the loudness
  reads as that band under and the others over (see the findings). The list is ordered by
  confidence, then count, then name, so the cause is not necessarily first. Worth a rethink
  once there are real tracks: for example judging bands after removing the overall tilt.
- The fixture loops already sit about 2 dB over the fixture reference from low-mids to
  presence, so those four habits appear in the control too. That is the fixtures, not a
  detection fault, but it means the seeded test shows one new habit among existing ones.
- Habits are unconditional. "Over on vocal-heavy tracks" is out of reach until stem
  results are indexed. The yardstick can differ between tracks (curve for some, a single
  reference for others); the statement then says "the comparison".
- Sessions measure how long the UI was open, not how long anyone listened. Closing the
  tab ends the count at the last minute tick.
- The Settings tab shows settings; it does not edit them. `settings.toml` is edited by hand.
- `launchd/` (LaunchAgent for the watch folder) is still not written.

## Phase 8: vocal tuning (2026-11-24)

### What was built

`vocal/`: scales, pitch tracking and note segmentation, the pitch report, the correction
plan, two rendering engines, presets, and the on-disk workflow with the full-mix path and
an engine benchmark. New commands: `vocal report|tune|tune-mix|benchmark|presets`. A Vocal
tab with a simple view and, under Advanced, every control, a pitch editor and the engine
comparison. MCP gained `pitch_report`. Migration 005 indexes pitch reports.
364 tests, about 14 minutes. `scripts/check_vocal.js` drives the tab in a browser (15 checks).

### Findings

| Finding | Consequence |
|---|---|
| Rubber Band's command line applies a pitch map early: a change set for sample N is heard about 3,860 samples before it (44.1 kHz; 3,830 at 48 kHz; about 7,980 at 96 kHz). Uncorrected, a map meant to cancel vibrato doubles it. | The offset is measured on a test tone the first time the engine runs and the map is delayed by it. With that, Rubber Band follows frame-level targets too. |
| pyrubberband writes its temporary files as 16-bit. | The engine calls `rubberband` itself with 32-bit float files. pyrubberband is still a dependency for `verify_stack.py` only. |
| WORLD's output was about 1 dB louder than its input on the fixture. | Every replaced stretch is scaled back to the original's level (within a factor of two). |
| Neither engine returns the input when asked to change nothing: a phase vocoder and a vocoder both rebuild the waveform. | Only voiced stretches with a correction are replaced; consonants, breaths, silence and bypassed phrases are the original samples. |
| The median of a note with vibrato jumps by several cents with a few frames more on one side, because a sine spends its time at its extremes. A running mean or median leaked up to 10 cents of a 20-cent vibrato into the "sustained" pitch near the ends of a note. | The sustained pitch is the midpoint of the 10th and 90th percentile over 0.35 s (worst error about 2 cents), and a note's centre is its average. |
| With the plan's 70 to 85% for Natural, a 30-cent error ends 4.5 to 9 cents out; the criterion is 5. | Natural is 90%. |
| One frame an octave out (a tracker slip) split a note in two and was then "corrected" by a semitone. | Pitch is median-filtered over 5 frames before segmentation, and frames more than 0.7 semitones from their note's sustained pitch are not chased. |
| Rubber Band keeps formants in pitch-map mode only with the R3 engine (`--fine`); R2 with `--formant` moved them. | The engine always runs R3. Four semitones up, the fixture's 2.6 kHz formant stays put with both engines (tested), and travels when preservation is switched off. |
| Harvest calls a note voiced for 30 to 40 ms after the fixture's notes end. | Harmless, but tests take the voiced stretches from the tracker, not from the fixture's note times. |

### Measurements (fixtures, 4 Linux CPU cores)

| Check | WORLD | Rubber Band R3 |
|---|---|---|
| Natural: +30-cent notes, after the retune has arrived | 2.5 to 2.8 cents | 2.5 to 2.7 cents |
| Natural: vibrato depth kept | 100% | 100% |
| Hard-tune: movement left inside notes | 4% | 9% |
| Hard-tune: share of a slide spent on scale notes (26% before) | 90% | 81% |
| Change in long-term spectrum, 200 Hz to 8 kHz | 1.1 to 1.3 dB | 0.2 to 0.4 dB |
| Formant at 2.6 kHz after a 4-semitone shift, level against the band a third above (7.3 dB before) | 8.5 dB | 6.1 dB |
| Speed on an 8 s vocal, tracking included | 2.7 times real time | 4 to 5 times real time |

Note centres on the fixture are read to within a cent of what was synthesized. Pitch
tracking alone takes about a seventh of the audio's length.

### Known gaps

- **No real voice has been through any of this.** See the Phase 8 block in `HANDOFF.md`.
- **The engine defaults are a guess.** The numbers above favour neither for Natural; the
  blind test decides.
- Out-of-key notes are moved onto the scale like any other note (up to a semitone). The
  report flags them; a deliberate blue note has to be bypassed or the chromatic scale used.
- The correction is planned once, from the tracked pitch. Where tracking is wrong (noise,
  two voices, heavy reverb) the correction is wrong, and nothing checks the result against
  the plan beyond the before-and-after report.
- Rap and speech have pitch but no notes to speak of; the report will say few notes were
  found, and tuning does little.
- Notes cannot be split, merged or moved in time in the editor, and the editor has no
  playback of its own (the player above it has jump buttons for notes 20 cents or more out).
- Formant shift is WORLD only. Without "keep the formants", WORLD moves the envelope with
  the pitch; Rubber Band simply drops its `--formant` flag.
- Tuned versions are not runs: no manifest of library versions, not in the Compare tab.
- A vocal's pitch report reaches the Progress tab only if its track also has an analyzed mix.
- The Vocal tab's "vocal already here" list is filled when the page loads and after each
  check; a vocal added from the command line shows after a reload.
- `launchd/` is still not written.

## Phase 9: vocal mix assistant (2026-11-25)

### What was built

`vocal/dynamics.py` (de-esser, rider, dip and duck in the beat) and
`vocal/mix_assistant.py` (vocal chain presets, sends, ad-libs, summing, mastering, the
feedback numbers). New commands: `vocal mix`, `vocal chains`. A Vocal Mix sub-tab. AI notes
see the vocal mix's numbers. 385 tests, about 15 minutes; `scripts/check_vocal.js` now runs 19
browser checks, the last four on the Vocal Mix tab through to a mastered file.

### Findings

| Finding | Consequence |
|---|---|
| One capped gain cannot both set the vocal's level and ride it: the fixture needed -7.7 dB in the verses on top of ±3 dB of wander, past a ±6 dB cap. | The rider has a fader first (uncapped, one value for the song); the cap applies to the moves around it. |
| A rider that only follows 3 s windows leaves sections up to 0.7 dB off; a trim per section alone leaves phrases uneven. | Both: slow rider, then a trim per section, iterated three times. Sections land within 0.01 dB of target before the sends are added, about 0.1 dB after. |
| `audio - band + band * gain` is not the input where the gain is 1; rounding leaves dust in a fifth of the samples. | The change is added instead (`audio + band * (gain - 1)`), and gains under a millionth of a dB are zero. Away from sibilance, and in the beat where there is no vocal, the output is bit-identical. |
| One-second windows at a section boundary read a jump in the vocal that is only the beat changing level. | "Vocal louder/quieter than usual" findings within 1.5 s of a section boundary are left out of the mix's flags. |
| The resonance detector skips peaks within 20 cents of a musical pitch; 3100 Hz is exactly that, 3000 Hz is not. | Only a test changed, but it shows the rule's price: a resonance on a note is not cut. |
| With no API key anywhere, the Anthropic SDK builds a client and raises a bare `TypeError` when asked to send. `masterbench notes` would have ended in a traceback since Phase 5. | Caught and reported as "No Anthropic API key was found", with how to set one (tested). |

### Measurements (fixtures, 4 Linux CPU cores)

| Check | Result |
|---|---|
| Vocal against the beat by section, before (verse, hook, verse, hook) | +5.7, +0.6, +5.7, -0.3 LU |
| The same after riding to -2 LU, on the written files | -1.7 to -1.9 LU |
| Spread of that figure across 3 s windows (5th to 95th percentile) | 11.2 dB before, 2.4 dB after |
| Fastest the rider's gain moves | 6 dB per second |
| De-esser on bursts as loud as the voice / 6 dB quieter | 7.2 dB / 4.2 dB off the 5 to 10 kHz band |
| Dip in the beat's 1 to 4 kHz while the vocal sounds (3 dB asked) | 2.8 dB; nothing where there is no vocal |
| Exported vocal + instrumental against the mix | identical to 24-bit precision |
| Whole run, 69 s song: mix, then master and analysis | 11 s + 11 s |

### Known gaps

- **Unheard.** Every number above is a level or a spectrum. Whether the chain sounds good,
  the rider musical or the reverb usable is for Robin's ears.
- Chain presets, genre targets and ad-lib presets are invented starting points.
- Corrective EQ trusts the resonance detector (up to three cuts, 6 dB at most).
- The rider cannot tell a quiet line that should be quiet from one that should not.
- Reverb and delay are Pedalboard's built-in ones; their tails are cut at the end of the
  file. For better ones, put a plugin in a chain preset and name it as the vocal chain's
  `insert` (that puts it in series, not on a send).
- Ad-libs all get one preset; several files alternate sides under "left" or "right".
- The reference's vocal level is one number for the whole track, and only if its stems
  were separated before (`--target-from-reference` does that once, and takes minutes).
- The Vocal Mix tab offers the main settings; reverb and delay levels, the de-esser and
  the compressor are changed in a chain file under `presets/vocal/`.
- A vocal mix is not undone or redone in parts: changing one setting runs it all again.

## Automatic reference choice (2026-11-25)

Added after Phase 9. `references/suggest.py` gained `choose`, the pipeline takes `auto` and
`genre/auto` as a reference, and `default_reference` in `settings.toml` decides what an
unnamed reference means. 394 tests, about 17 minutes.

| Check (two synthetic references in one genre) | Result |
|---|---|
| A slow, light, dull loop against a fast, sub-heavy, bright one, each as a driven "reference"; a fresh loop of each feel as the mix | each mix picks its own feel: similarity 0.95 and 0.97, against -0.11 and -0.09 for the other reference |
| A clipped copy of the nearer reference in the bank | passed over while a sound reference exists; used when it is the only one |

Known gaps:

- **Only shown on synthetic loops that differ in everything at once.** Two real records in
  one genre may differ mainly in drum sounds and groove, which this measure does not see:
  it knows tempo, mode, tonal balance, dynamics and width. With close candidates the
  similarity figures in the run summary say how clear the pick was.
- The stated reason names the two closest features, which can include one that all
  candidates share (the fixtures are all in one key, and "key" is listed).
- `--target-from-reference` in the vocal mix needs a named reference: the closest one is
  only known once the mix exists.
- In batch mode each track picks its own reference, so an EP may be mastered against
  several. Name one reference for the whole set if it should be uniform.
- Analysis-only runs compare against the closest reference when the setting is `auto`, so
  "over the reference" in the progress view can mean different references on different
  tracks. A genre curve, where one exists, is still the yardstick used there.

## Phase 10a: foundation of the new app (2026-11-29)

### What was built

- `masterbench/api/`: a FastAPI app (`create_app`, `serve`), `jobs.py` (one worker thread,
  jobs in submission order, progress and results kept in memory), `context.py` (paths,
  settings, job runner, session, and the two functions that map audio files to URLs and
  back), `frontend.py` (find `web/`, rebuild when stale), and routes for the system, the
  listening session, jobs and audio files.
- `masterbench/errors.py`: the engine's deliberate errors in one tuple, used by the CLI and
  the API. The Gradio app keeps its own copy until it is removed.
- `web/`: Vite 8, React 19, TypeScript 7, React Router 7, Vitest 5, oxlint. Plain CSS
  modules on tokens in `src/styles/tokens.css`. Geist and Geist Mono come from the
  `@fontsource-variable` packages and are served from the app itself.
- `masterbench app` and the `app_port` setting (7861). Both were removed on 2026-11-30, when
  `masterbench ui` became the new app; see "Phase 10f" below.
- `scripts/check_app.js`.

### Decisions

- **Jobs are followed with a blocking generator**, not asyncio: each event stream holds a
  thread and waits on a condition with a 15 s keep-alive. Simple, and fine for one user.
  The generator notices a closed tab only at its next keep-alive.
- **The guard is the security boundary, not the bind address.** Binding to 127.0.0.1 does
  not stop a web page in the same browser from posting to the app, so every request is
  checked: the `Host` must be 127.0.0.1 or localhost, and an `Origin`, when present, must
  be the app's own. The Vite dev server passes because its proxy keeps the `Host` header.
- **One listening session per server start**, as in the Gradio app.
- **The theme is remembered in the browser** (`localStorage`), not in `settings.toml`.
- **The install check** (Settings) is a small real job rather than a demo: it measures a
  generated loop and looks for ffmpeg and Rubber Band. (Since 2026-12-06 it runs the
  doctor's whole list; see "The install check".)

### Known gaps

- Nine of ten screens are placeholders. Settings has only the three panels listed above;
  targets, the watch folder, notes and the Claude Code connection are still set in
  `settings.toml` or the Gradio app.
- A job's history is lost when the server stops. Results that matter are files and run
  manifests, so nothing of value is lost, but a page reload mid-job does not yet find the
  job again (the list route exists; the page does not use it).
- Nothing here was seen on a Mac or in Safari.

## Phase 10b: the Master screen and the player (2026-11-29)

### What was built

- `api/routes/runs.py`: choices for the form, starting a master or an analysis as a job,
  recent runs, one run as the page shows it, and saving a blind test. An upload goes to
  `uploads/<id>/` in the data root and is removed when its job ends either way; the engine
  has copied it into the track's project by then.
- `views.py`: `summarize`, `run_summary` and `compare`, moved out of `mcp_server.py` so the
  API builds its page from the same numbers.
- `web/src/player/`: `levels.ts` (the arithmetic), `engine.ts` (Web Audio), `usePlayer.ts`,
  `Waveform.tsx`, `PlayerPanel.tsx`. `web/src/master/` and `screens/Master.tsx`.
- `scripts/check_master.js`.

### Findings

- **The old player reported a playhead 20 ms before zero** for the first moments after
  play, because playback is scheduled 20 ms ahead and the position was measured from the
  scheduled start. The port clamps it. Nothing audible changes.
- **Hijacking the space bar is at odds with keyboard use.** The old player took space
  everywhere outside text fields, so a focused button could not be pressed with it. The new
  one leaves space alone while a button, link or field has focus.
- **A waveform leaks a blind test.** The master's picture is visibly fuller than the mix's,
  so in blind mode the picture stays on the first-loaded source, scaled to itself.

### Measurements (headless Chromium, Linux)

| Check | Result |
|---|---|
| Playhead across a version switch while playing | +20 ms |
| Loudness of mix, master and reference with matching on | spread 0.000 LU |

### Known gaps

- Every version is decoded into memory before anything plays, as before. A four-minute
  stereo file at 44.1 kHz is about 85 MB as 32-bit floats, so three versions come to a
  quarter of a gigabyte (arithmetic, not a measurement).
- A reload during a job loses sight of it: the job finishes and the run appears under
  Recent, but the page does not reattach.
- The reference's name is taken from the end of its spec, so a reference given by file path
  shows its file name.
- "Save a copy" downloads through the browser. "Show in Finder" would suit a local app
  better and needs a small route that runs `open -R`.

## Phase 10c: Compare and Analyze (2026-11-30)

### Findings

- **`@app.exception_handler(Exception)` is not a catch-all for expected errors.** Starlette
  treats a handler for bare `Exception` as the 500 handler and still re-raises, so the
  engine's deliberate errors were crashing requests. They are registered class by class.
  Jobs were never affected: the job runner catches them itself.
- **Matching to the quietest version makes a long list quiet.** With a phone-speaker
  simulation at -23 LUFS in the list, the master plays 13 dB down. That is the rule the old
  player had (nothing is ever boosted, so nothing clips), and each row now says what it is
  played at, but it means turning the monitors up for that comparison.
- **Speaker simulations can come out louder than the master** (the car profile measured
  -6.3 LUFS from a -10 master on the fixture, because it lifts the bass). Matching hides
  this while listening; the number is shown.
- Timestamps in labels are converted to the machine's local time on the server, which is
  right only because the browser is on the same machine.

### Known gaps

- Adding or removing a version reloads and decodes every version again.
- The Analyze chart clamps at 60 dB below its top, so a very dull file shows a flat line
  along the bottom where it has no highs.
- The fresh-ears "check it blind now" button opens the comparison; starting the blind test
  is still a second click.

## Phase 10d: Stems and Vocal (2026-11-30)

### Decisions

- **The separator is part of the API's context** (`Context.separator`), so tests can put a
  stand-in where the model would run. The engine functions already took a `runner`.
- **Uploads share one helper** (`api/uploads.py`): each request stages its files in
  `uploads/<id>/` and the job discards the folder when it ends. The Master route still has
  its own older version of this (`Bounce` in `routes/runs.py`).
- **"The same file as the command line" is tested through determinism**, not by shelling
  out: the engine call the command makes is repeated in the test and must give identical
  bytes (rebalance and master), the stored file (tune) or the same content id (vocal mix).
- **The pitch curve is drawn in strokes** that break where the tracker leaps more than a
  semitone and a half between frames, so a new note or a tracking slip is not drawn as a
  spike. The old editor only dropped out-of-range points.

### Known gaps

- The three places that show what a vocal chain did (the CLI text, the Gradio tab, the new
  screen) each word it themselves.
- `routes/vocal.py` is the largest route file (about 400 lines) and covers two screens.
- A tuned version's label comes from the engine ("Natural (rubberband, 90%, 1 edit)"),
  which is long for the player's version switch.

## Phase 10e: Batch, Release, Progress, Library, Settings (2026-11-30)

### Decisions

- **Settings are written by `config.save_settings`**, which merges the change into what
  `settings.toml` already says, validates the result the way loading does, and only then
  writes. Defaults are never written out, so a later change of a default still reaches the
  user. **Comments in a hand-edited `settings.toml` are lost on the first save from the
  app** (the TOML writer does not keep them).
- **The app's running settings are swapped in place** after a save. Jobs already queued
  keep the settings they were given.
- **Request validation errors are one line of text.** FastAPI's default is a list of
  objects; the page shows `detail` as a sentence, so the handler flattens the first error
  ("target_lufs: Input should be less than or equal to -5").
- **Every request to Claude is a preview, then a send.** A preview is tied to the request
  it was made for, so changing the model or the intent hides it until a new one is
  fetched. *(Corrected 2026-12-01: this said one component does it. There are two,
  `ui/AskClaude.tsx` for trends and `analyze/MixNotes.tsx` with its own copy for mix notes,
  and until that day Vocal Mix had a third path that sent with no preview at all.)*
- **`CLAUDE.md` was extended by hand** to cover the files added after `/setup-cycle` ran.

### Findings

- **Hosted plugins and threads.** Both apps run plugins on background threads (a web
  request or a job is never on the main thread). Pedalboard has allowed that since 0.8.8
  and warns that some plugins misbehave there. Measured here with ZamCompX2 on Linux:
  scanning, capturing, loading and running all work on one background thread and then on
  another, but **after any background use the same process's main thread can no longer
  load a plugin** ("must be reloaded on the main thread"). The servers never host on their
  main thread, so they are unaffected; the test suite was, when a new API test did a real
  scan ahead of the engine's own plugin tests (4 failures, fixed by a stand-in scan).
  Whether Robin's plugins behave on a background thread on macOS is unknown: if a chain
  with one of them fails from either app, the command line runs it on the main thread.

### Known gaps

- The Progress chart shows a few fixed measures (five bands, hook lift, vocal pitch), not
  every band or flag frequency over time, which the Gradio tab plotted.
- The Library's chain editor is a text box. There are no per-parameter controls, as before.
- A batch's failures name the file and the error class; the stored path is that of the
  upload, which no longer exists.

## Phase 10f: the new app becomes the default (2026-11-30)

- `masterbench ui` now builds (when stale) and serves the new app on `ui_port`. The old
  Gradio UI is `masterbench ui --classic`, on `ui_port + 1`, so both can be open at once.
- Notification links did not need to change: they were already `ui_port` and `/?run=<id>`,
  which the new Master screen answers.
- The old UI's code, its test and its two browser checks are still in the tree, and Gradio
  and Plotly are still dependencies. They go once the new app has been used on the Mac.
- The reference suggestions on Master appear only when the genre has two or more
  references; with one there is nothing to rank.

## Branches and CI (2026-11-30)

- **`main` exists from 2026-11-30**, created at the head of the branch all earlier work was
  pushed to. Changes now reach it by pull request.
- **`main` is the default branch on GitHub.** Robin set it; a session cannot change
  repository settings.
- **The macOS job does not always get a runner.** When GitHub has none free, the job is
  cancelled unrun and the whole run shows as failed, with the Linux jobs green (FO-8 under
  "Broad scan"). By 2026-12-02 that had happened on all four pushes to `main` since
  2026-12-01, so `main` shows a failed run after each merge although the same commit
  passed on macOS in its pull request.
- **The macOS job has found one real bug** (2026-12-02): "database is locked" when several
  connections opened a new index together. The switch to write-ahead mode takes a lock the
  busy timeout does not cover; `db._use_wal` now retries it. Linux never showed it in CI;
  here it took 300 rounds of twelve threads to see it seven times.
- **CI is `.github/workflows/ci.yml`:** two jobs on Ubuntu 24.04, the release this project
  was built on. "Python" installs ffmpeg, libsndfile, Rubber Band and the two free VST3
  packages the chain tests host (`zam-plugins`, `dragonfly-reverb-vst3`), then runs ruff,
  pyright and the whole pytest suite. "Front end" runs oxlint, Vitest and the build on
  Node 22.
- **A third job, "Python on macOS",** runs on GitHub's Apple Silicon runner: `brew install
  ffmpeg-full libsndfile rubberband`, `brew link ffmpeg-full`, `uv sync --locked` (which
  compiles `pyworld` and `diffq`),
  the whole pytest suite, and the front-end build as the first `masterbench ui` does it
  (`npm ci`, then the build). It prints the macOS, ffmpeg, Rubber Band and Node versions and
  which of the three encoders ffmpeg has.
- **A fourth job, "Browser checks"** (2026-12-07), runs the new app's five browser checks
  through `scripts/run_checks.sh` ("Browser checks in CI" below).
- **A macOS job that never started is asked for once more** (2026-12-09,
  `.github/workflows/retry-macos.yml`). It runs after a CI run that failed at its first
  attempt, looks for "Python on macOS" cancelled with no step run, and re-runs that job
  alone. A job that started and failed is a result and is left. Not yet seen to work: it
  can only run once it is on `main` (FO-77).
- **The browser checks keep the default stem model in a cache** (2026-12-09,
  `stem-model-mdx-2-v1`, 67 MB), so that the stems check separates a bounce for real.
- **What CI does not cover:** Safari, hosted plugins on macOS (the runner has none, so those
  tests skip there), real audio, notifications anyone sees, and the Keychain. The macOS
  runner is a clean machine with current Homebrew, not Robin's Mac.
- **The environment is large.** The lock file pulls PyTorch with its CUDA packages (through
  `audio-separator`), about 6 GB installed, on every run; uv's cache keeps the download
  short but not the unpacking.

## First run on macOS (GitHub's runner, 2026-11-30)

The first time any of this code ran on macOS: macOS 26.7 on Apple Silicon, Homebrew's
ffmpeg 9.0.2 and Rubber Band 4.0.0, Python 3.12 from uv. This is a clean hosted machine,
not Robin's Mac.

- **`pyworld` 0.3.5 and `diffq` 0.2.4 compiled** during `uv sync`, with the runner's Xcode
  tools.
- **423 of 430 tests passed, 3 skipped, 4 failed.** The skips are the tests that host a
  real VST3 (none is installed there). All four failures had one cause, below.
- **Homebrew's `ffmpeg` has no `libvorbis` encoder.** It has `aac_at` and `libopus`. With
  it, the Spotify-like preview is skipped (and reported as skipped), which is the preview
  for the platform the default target is set for. Homebrew moved the extra encoders into a
  second formula, `ffmpeg-full`, which is built with `libvorbis`. The README's setup now
  installs `ffmpeg-full` and links it, and the CI job does exactly that.
- **Second run, with `ffmpeg-full` 9.0.2: 427 passed, 3 skipped, none failed.** ffmpeg
  listed `aac_at`, `libopus` and `libvorbis`, so the round trips ran through Apple's AAC
  encoder for the first time and their alignment checks passed.
- **Whether `ffmpeg-full` needs linking depends on the Homebrew formula.** The bottle the
  runner got (9.0.2) was linked by `brew install`, and `brew link` only said "Already
  linked". The formula's current source (9.1) marks it keg-only, which is not linked. The
  setup keeps `brew link ffmpeg-full` because it is right in both cases.
- **The front end built on macOS the way the first `masterbench ui` does it:** `npm ci`
  and the build, through `frontend.ready()`, with the runner's Node 24. Until now only the
  rebuild path had run, and only with Node 22.
- **Passed there, so no longer Linux-only knowledge:** loudness against ffmpeg 9's
  `ebur128` (INV-12; it was built against ffmpeg 6), and tuning with Rubber Band 4.0.0,
  including the measured latency (it was built against 3.3.0).
- **Passed, but proves less than it seems:** the watcher test passed, yet it cannot tell a
  file event from the catch-up scan that follows, so item 5 below (FSEvents) stays open.
- **Three tests assume the machine has all three encoders** and fail without them:
  `test_streaming.py::test_codec_round_trips_are_measured_and_aligned`,
  `::test_missing_encoders_are_skipped_not_fatal` (it pretends `libopus` is missing but
  still really encodes Vorbis) and `test_ui.py::test_player_sources_carry_what_level_matching_needs`,
  plus the spike's codec check. They were left as they are: the setup now provides the
  encoders.

## Broad scan (2026-12-01)

A three-stage audit of the whole codebase at `9d41c51`. Four independent readers took the
engine and the front end (the session that wrote the code would have read it with its own
assumptions), the API, command line, watch folder, MCP server and docs were read directly,
and every finding was re-checked against the code before it was listed. "Reproduced" below
means an experiment showed it. Nothing ran on a Mac, in a real browser, or on real audio.

**Result:** 64 findings, none critical, twelve high. The mastering core held under
measurement: true peak at or under the ceiling on this project's meter and on ffmpeg's,
loudness within 0.05 LU of target over 24 runs, the 16-bit file under the ceiling after
dither, the same master from the same input. The defects are in the layers around it.

**Where it stands (2026-12-03):** all nine batches are done, 55 findings and half of one
more (F42), and after them six follow-on items, two more findings (F44, F35) and FO-41
were settled ("Settled after the batches"). The items that need the Mac, a decision or a
measurement are open, below. Since the faster tests of 2026-12-04: 513 Python
tests, 57 front-end tests, 114 browser checks.

### Fixed: batch 1, what leaves the machine

- **F36** Stem file names went to Claude. A stem is named after its file, and the notes
  payload carried `roles` and `levels_db` keyed by those names. Stems now go by role
  (`mix_notes.stem_labels`), and a reference's balance keeps only a model's stem names.
- **F37** The monthly cap undercounted: a second paid request on a run replaced the record
  of the first. Each paid request now writes `spend/<id>.json`, and the cap sums those.
- **F11** A send was not tied to its preview. The preview returns `payload_hash`; the
  app's send must carry it (`previewed`), and `generate` refuses a different payload.
- **F2** Vocal Mix could send notes inside the mix job, unseen. Removed from the app; the
  command line's `vocal mix --notes` is unchanged.
- **F4** The MCP `reference` argument took any file path. It now passes the same check as
  every other path.
- **F7** Cross-site requests with no `Origin` (an image, audio or frame on another site's
  page) were served. Requests the browser marks `cross-site` or `same-site` are refused,
  except following a link to a page of the app.
- **F12** The key order was documented wrongly; it is variable, Keychain, SDK profile.

### Fixed: batch 2, runs that will not open or play

- **F1** A run answered 500 on Master and Compare when its reference file was outside the
  data folder, or the folder had moved. The reference is now found in the library by its
  content, and a file the app will not serve is listed as `unavailable` instead of
  failing the page.
- **F50** One version that failed to load took the whole player down. The others now
  play, and the one that failed is named (`player/engine.ts`, `state.failed`).
- **F51** A `#`, `?` or `%` in a file name broke its audio URL. `file_url` escapes it.
- **F61** Failed first loads were swallowed on eight call sites. Each screen now shows the
  error, and the shell says when the server cannot be reached.
- **F62** No error boundary. Each screen now has one, cleared on the next screen.

### Fixed: batch 3, app flows that break

- **F46** After "Separate this bounce" or "Make them" the screen looped. A job's result is
  now acted on once (`useResult` in `web/src/api/jobs.ts`).
- **F47, F48** Choosing another vocal snapped back, and Check pitch and Tune reset the
  style, scale and advanced settings. The choices are held above the loaded vocal and
  are what Tune sends.
- **F52** A blind test with more than nine versions showed "undefined". There are 26
  letters now, a test is not started with more versions than that, and a save that
  failed can be tried again.
- **F53** The Vocal Mix result was lost on leaving the screen. Earlier mixes are listed
  with their files (`GET /api/vocal/mixes`, "Earlier" on the screen), and a job whose
  stream drops is asked after once before it is called lost. A job in progress is still
  known only to the screen that started it (G1, FO-9).
- **F54** Reference suggestions are tied to the genre and file they were asked for.
- **F55** The engine benchmark's versions reach the player.
- **F57** "N of M preferred a master" counts only tests with a master in them.
- **F58** Per-run state on Stems and Compare belongs to its run.

### Fixed: batch 4, the index and where data lives

- **F14** A first fill that failed left the index empty for good. The index is marked
  filled only when the fill ran to the end; a file that cannot be read is left out and
  named, and tried again a minute later. Every open also adds runs the index lacks and
  drops runs whose folder is gone. Listing the folders costs 18.5 ms for 1,000 runs here.
- **F24** A master whose index step failed was reported failed. It is kept and logged as
  "saved but not yet indexed"; the next open reads it in.
- **F15** Two first opens raced in `db.migrate`. Each migration takes the write lock and
  looks again before it runs. Each JSON write also has a temp file of its own.
- **F19** One test reached the real iCloud Drive. `config.icloud_drive()` is worked out
  when asked. See item 6r below.
- **F20** Synced-folder detection follows links, matches Dropbox, OneDrive and Google
  Drive folders by how their names start, and takes Documents and Desktop as synced where
  iCloud Drive exists. See item 6t below.
- **F21** A title in any script gets a folder of its own. An accented title's folder name
  changed with it: `Café` was `caf` and is now `café` (FO-15).

### Fixed: batch 5, vocal engine

- **F41** Lost pitch tracking inside a note keeps the note's correction; it used to drop
  to zero there for 5 to 20 ms.
- **F42, the planning half** A note left alone is not moved at all: the glide of the
  note before it no longer trails into it. The other half is open, under "Not batched".
- **F40** A vocal that points at a stem in place is refused once the file at that path
  has been replaced, instead of loading with the earlier take's pitch track.
- **F39** The vocal-level target comes from the chosen reference's own stems.
- **F22** A key the analysis was unsure of (confidence under 0.5) is flagged
  `key_uncertain` in the pitch report and beside bass notes called out of key.
- **F45** A blind-test record has to cover every candidate exactly once, each with a
  label.

### Fixed: batch 6, stems, versions, previews

- **F25** Alternate versions used the oldest stem set. They use the newest from Logic,
  else the newest separated (`workflow.preferred`), and Release offers "From which stems"
  when a track has more than one.
- **F32** Versions of a rebalanced or vocal-mix master were made from the unmodified
  stems. A rebalance now records its recipe under `made_from` and the versions repeat it;
  a vocal mix's versions come from its own parts, so its a cappella is the processed vocal.
- **F27** Both figures are graded: how closely the versions add up to the master, and the
  stems to the mix. A missing part is a problem, a small difference a warning.
- **F33** A stem import is checked before anything is written (rates, lossy files, the
  bounce's rate, duplicate names and roles), built beside the old set and moved into place,
  and named from the hashes of all its files.
- **F30** A codec skipped once is made as soon as its encoder is there; ffmpeg's encoder
  list is asked each time, and the app's "Encode again" always renders.
- **F31** No speaker simulation is written over full scale (`trim_db` says by how much it
  was turned down), and a preview is rendered again when its profile was edited.

### Fixed: batch 7, mastering and analysis correctness

- **F26** The 6 dB limiting cap holds with no loudness target too. Audio that arrives too
  hot is turned down first, `gain_db` records by how much, and the master carries a
  `loudness_held_back` warning. The loop against the fixture reference was such a case:
  7.3 dB before, 6.0 dB and 1.3 dB quieter now. An existing test had asserted the old gain.
- **F16** Loudness counts one channel for a mono file and two for a stereo one, while band
  power was averaged, so mono read 3.01 dB high in every band. `CrossSpectra.power` now
  takes half of what loudness sums either way. A mono reference analysed before this keeps
  its old figures (FO-27).
- **F17** Hand-set markers are fitted to the audio one by one (`sections.fit_markers`):
  one within 0.05 s of the start is the start, one past the end or overtaken at the start
  is dropped, and the rest keep their labels. The dropped ones are stored
  (`sections.dropped`) and raise `section_markers_dropped`.
- **F18** A mix or reference under 3 s, or with nothing above -70 LUFS, is refused with a
  plain message (`validate.require_measurable`). `detectors.phase_events` returns nothing
  for less than its two-second window instead of indexing past the end.
- **F28** In curve mode a named reference is what the result is compared with and what
  the run records. The audio is the same either way.
- **F23** "Lossy" comes from the codec the file holds, or from needing ffmpeg to decode
  it, so MP3 or AAC bytes named `.wav` are flagged. A WAV or AIFF shorter than its header
  says, and a FLAC that will not read to its end, are refused as incomplete. Unchecked on
  real Logic bounces: item 6v below.
- **F9** The release checklist uses the run's own target, and with none says "as matched
  (no target)"; the item fails only when the master was held back by the cap.

### Fixed: batch 8, player, interfaces, housekeeping

Nothing here was heard, and what macOS does was not seen: items 6s and 6w below.

- **F49** A second Play while the browser was still starting its audio started a second
  set of voices, about 6 dB louder, of which Pause could stop only the later one.
  `engine.play` now ignores a call while one is starting, gives up if other audio was
  loaded meanwhile, and `start` stops any running set first. `check_master.js` presses
  Play twice in a real browser and counts the voices.
- **F63** Play, pause, a seek and a loop change cut the sound in mid-wave. Voices now
  fade in and out over 15 ms. A drag on the waveform restarted every version on each
  pointer move; it is now silent (`scrub`), and playback picks up where the pointer lets
  go (`release`). Whether to hear audio while dragging is FO-36. The jump back at the end
  of a loop is still a plain cut (FO-31).
- **F56** A node cannot loop past the end of its buffer, so in a loop that ended after a
  shorter version did (a reference shorter than the mix), that version looped on a clock
  of its own. Inside such a loop it now plays a copy padded with silence to the longest
  version's length, made once per load: tens of megabytes and a brief pause the first
  time.
- **F64** The note editor drew a whole vocal across one width. It now opens showing about
  half a minute (`notes.openingZoom`), scrolls sideways, has Zoom in, Zoom out and Show
  all, each step halving what is in view down to about two seconds, and a time ruler. A
  finger on a note drags the note; elsewhere it scrolls.
- **F3** The watch folder heard only of files created or moved in. It now also takes
  "modified" and "closed", which is what writing over a file is, lets a path queue again
  once it is being worked on, and passes over a file whose size and time of writing are
  as they were when it was handled. Tested on Linux by rewriting a bounce in place.
- **F5** `uploads.sweep` runs when the app is made and removes entries in `uploads/` that
  are a day old. Younger ones stay, because a second copy of the app starting beside a
  running one would otherwise remove what that one is working on. Ctrl-C still waits for
  the running job (FO-32).
- **F6** `config.load_settings` raises `SettingsError`, which names the file and the
  fault, with the nearest real name for a misspelt one. Every command loads settings
  through `cli._loaded`, which prints that one line and exits 1.
- **F10** `index.recent_runs` takes a track, and "Other masters" and the MCP `list_runs`
  pass it, so the limit counts that track's runs. The callers are tested with a handful
  of runs only; the limit itself is tested at the index.
- **F65** The chosen theme swatch is marked by its edge, and its focus ring is drawn
  inside it in its own colours. A screen change sets the tab's title and moves focus to
  the screen (`Shell`). `theme.follow` watches the system's appearance from the start, on
  every screen.

One browser check was unsound and is fixed: `check_vocal_stems.js` counted the tuned
vocals on Vocal Mix before the list had arrived (FO-35 for the others).

### Fixed: batch 9, tests that guard the invariants

**F60** Tests named in the Verify lines passed with the invariant broken. This batch
changed tests and one browser check, no other code. Each new assertion was run against an
engine broken on purpose (nine breaks) and fails there; the suite then passed on Linux and
on the macOS runner.

- **INV-07** The old test passed with rectangular dither. The new one writes a steady
  level at four offsets from a step and measures the error: a quarter of a step squared
  whatever the offset, which only triangular dither gives.
- **INV-08** The limiter test and the master test also read the peak with ffmpeg, on the
  float audio and on the 16-bit file. ffmpeg reads about 0.03 dB above this project's
  meter and under the ceiling. Broken so that limiter and meter both saw sample peaks
  only, ffmpeg read -0.5 against a -1.0 ceiling while the project's own meter agreed with
  itself.
- **INV-09** The test of a target out of reach asserts the `off_target` warning, its size
  and its wording, that the release checklist fails the loudness item, and that a still
  louder target gives the same master.
- **INV-13** A reference is named that is neither the genre's default nor the automatic
  pick, with the default set each way; the run, the report and the audio are checked.
- **INV-15** Breath noise (-45 dB, above 1.5 kHz) runs under the whole take, where the
  fixture alone is digital silence between notes. Outside the corrected stretches the
  output is the original sample for sample; each switch is a fade, not a cut; the breath
  dips at most 2.5 dB through it. What the test brought out: sung runs closer together
  than 60 ms (after 20 ms of room each side) are one stretch, so the breath in so short a
  gap goes through the engine (its level stays within 1 dB). That is by design, since two
  fades that close would be worse, and INV-15 now says so.
- **INV-16** Each sung section's vocal level is also measured with ffmpeg, in the rider's
  test and on the files the assistant wrote. With the rider's own measure set 2 dB out,
  it still agreed with itself; ffmpeg did not.
- **INV-11, INV-17** Closed earlier: batch 6 asserts the grades of both sums, batch 1 a
  payload with named stems.
- **Browser check** `check_vocal_stems.js` presses "Make them" on Release after the
  rebalance: both versions are made by the real engine, add up to the master (-35 dB),
  and the page makes no further request. "Separate this bounce" is still not pressed
  (FO-12).

### Settled after the batches (2026-12-03)

Six follow-on items: one fix that was waiting for its turn and five decisions, each taken
as recommended.

- **FO-19** The Compare and Stems screens take the stems `workflow.preferred` names, the
  newest from Logic or else the newest separated, as Release has since batch 6. They took
  the oldest set, so stems imported again after a new bounce were not the ones soloed,
  rebalanced or offered in Compare. A set can still be named.
- **FO-1** A reply that was billed but cannot be used is counted toward the cap: one cut
  off at the token limit, one that is not valid JSON, one declined part-way, and one
  declined before any output in the three categories the API bills for
  (`mix_notes.BILLED_EMPTY_REFUSALS`, from the API's page on refusals as read that day).
  `mix_notes.read_reply` writes a record in `spend/` marked `"usable": false`, and the
  error names what was paid. No answer is stored, so asking again sends again. A request
  the API refused outright (no key, an error status) and one declined before any output
  in any other category cost nothing and leave nothing. INV-18 is reworded.
- **FO-4** `masterbench notes`, `masterbench trends` and `vocal mix --notes` print the
  cost and what was spent this month, then ask before sending. `--yes` skips the question;
  no answer (a script, a pipe) is a no, and the command ends with status 1. An answer that
  is already stored is shown without asking, since nothing is sent for it. `vocal mix`
  makes the mix first and asks afterwards, so a no or a failed request leaves the mix as
  it is. Scripts that called these commands unattended now need `--yes`.
- **FO-26** Lossy audio under a lossless name is refused where the app takes a file: a
  bounce to master or analyze, a batch, stems, a vocal, references. `audio_io.holds_lossy`
  reads the start of the file (what libsndfile says it holds, else the marks of MP4, MP3,
  Ogg and AAC). The answer is a 422 that names the file and says to bounce it again. A
  file that is not audio at all is not called lossy; loading it still says what is wrong.
  The command line and the watch folder take lossy files on purpose and still flag them
  (FO-41).
- **FO-15** Accepted: a title with accents gets its folder under the new name (`café`),
  and nothing looks for the old one (`caf`). Nothing has been mastered on the Mac yet, so
  no project is left behind.
- **FO-38** Decided: the 4x meter stays, and the Phase 1 note that claimed "under 0.1 dB"
  now gives the measured figures and the reason. That closes F29.

Three more followed the same day, again as recommended:

- **F44** A listening session ends when the page has not reported in for 30 minutes
  (`monitoring.SESSION_GAP_MIN`; the page reports once a minute while it is open). The
  next thing the page asks then opens a new session: not calibrated, the break clock at
  zero, and yesterday's fresh-ears picks due. Before, a session lasted as long as the app
  process, so an app left running overnight counted the night as listening and never
  offered the re-check. The old session keeps its file as it ended. Routes ask
  `ctx.session()`; the old Gradio app keeps its one session (frozen). Whether a browser
  keeps reporting from a tab in the background is for the Mac (item 6x).
- **F35, FO-25** A failure no longer leaves pieces behind, in the four places found:
  - A master or an analysis that fails removes its run folder, which had the two WAVs and
    no `run.json` and so was found by nothing (`pipeline._Attempt`).
  - The same failure, or a bounce that is refused (too short, silent, the reference
    itself), removes the copy of the bounce it had just put in the project, and the project
    if it was made for it (`projects.discard_unused`). What was there before stays, and so
    does everything once the run is whole.
  - A reference that cannot be analyzed is not left in the library as a file with no
    analysis, which was listed nowhere and still held its name against another file.
  - Removing a reference removes the stems separated from it (`separate.remove_sets`),
    unless the same recording is in the genre under another name.
  Not covered: a process that is stopped mid-master runs no cleanup (FO-46).
- **FO-41** Decided: the command line, the watch folder and the MCP server keep taking
  lossy audio under a lossless name and flagging it. They take an honest MP3 with the
  same warning, so refusing only the misnamed one would be inconsistent. The app, which
  takes lossless files only, refuses it. No code changed.

### Open

Every batch is done. Each item here needs a decision or a measurement. Severity in
brackets: M is medium, L low.

- F42 [L], the other half. Inside a corrected phrase a note left alone gets no pitch
  change, but the engine still passes over its samples. Putting the original samples back
  means a splice inside sung audio. Measured on the legato fixture where the correction is
  zero: Rubber Band's output correlates 0.81 with the input, WORLD's -0.33; an 8 ms
  crossfade would dip about 0.4 dB with Rubber Band and nearly 5 dB at its middle with
  WORLD. To be judged by ear (item 6h below); INV-15 says so.
- F34 [L] "Closest reference" ranks by angle, not distance. What should "closest" mean?
- F38 [M] The corrective EQ, on by default, notches the voice's own harmonics on
  synthetic input. Needs a real voice; whether it stays on by default is Robin's call.
- F43 [M] One mix fault is reported as many habits, the real one fourth. Planned as R8 in
  `ROADMAP.md`.
- F59 [L] Compare decodes every version in full: about 1.1 GB for twelve by arithmetic.
  Measure on the Mac first.
- F13 was a doc line (`launchd/`), corrected in `HANDOFF.md`. F8 was retracted. F29 (a
  finer meter reads over the ceiling) was closed on 2026-12-03 by keeping the 4x meter and
  correcting the claim (FO-38). F44 (what ends a session) and F35 (leftovers on failure)
  were fixed the same day.

### Follow-on items

Noticed while fixing, outside the batch at hand. Each has one way forward: a decision is
Robin's, "next audit" is a lead for the next audit that covers the file, "roadmap" is too
large for one session.

- FO-1 A reply that was billed but unusable was not counted as spend. Done 2026-12-03: it
  is counted, and INV-18 says so.
- FO-2 Cost is priced by the requested model even when a fallback model served it, and
  since FO-1 that holds for an unusable reply too; where the API tried twice, only the
  attempt that answered is counted. Next audit.
- FO-3 A run keeps one set of notes, so a second question replaces the first answer and
  asking the first again costs again. Next audit.
- FO-4 `masterbench notes` and `vocal mix --notes` sent without a preview unless
  `--payload` was used. Done 2026-12-03: they and `trends` show the cost and ask; `--yes`
  skips the question.
- FO-5 `analyze/MixNotes.tsx` duplicates the preview-and-send code of `ui/AskClaude.tsx`.
  Next audit.
- FO-6 Paths stored in run files other than the reference's (outputs, previews, stems)
  can go stale when the data folder moves, and `file_url` then raises. Next audit; ST5 is
  the larger answer.
- FO-7 A Compare version whose file is missing is still offered in the list. Next audit.
- FO-8 GitHub's macOS runner is sometimes not available: the job is cancelled unrun and
  the run shows as failed (at least five times by 2026-12-02: all four pushes to `main`
  since 2026-12-01 and one pull-request run; again on pull request 10). Settled on
  2026-12-09: the job stays on every pull request, since it is the only run on the machine
  the tool is for and has found one real bug ("Branches and CI"), and
  `.github/workflows/retry-macos.yml` asks for it once more when it never started. Whether
  that works shows at the next cancelled job (FO-77).
- FO-9 Reloading the page mid-job loses sight of the job. Roadmap (G1).
- FO-10 `mix_assistant.stored` repeats the file names `mix` writes. Next audit.
- FO-11 `Compare.tsx` (`AddVersions`) and `Library.tsx` still act on a finished job with
  an `if (done) handler()` effect, which depends on the handler keeping its identity.
  Done on 2026-12-09: both go through `useResult`, keyed by the job, so a reference added
  a second time refreshes the list too.
- FO-12 The browser checks never pressed "Separate this bounce" or "Make them", the two
  flows that looped (F46). "Make them" is pressed since batch 9; separating needs the
  model's weights. Settled on 2026-12-09: it is pressed, with the real model. The default
  model is 67 MB, not the several hundred first written here (that is the four-stem
  ones); CI keeps it in a cache, and a machine that has it gets it copied ("Before the Mac
  trial").
- FO-13 A run file edited by hand after it was indexed is not read again until
  `masterbench reindex`. Next audit.
- FO-14 An index file left in a data folder that now counts as synced is not removed or
  mentioned. Next audit.
- FO-15 Accented titles get a new folder name (F21). Decided 2026-12-03: accepted, the
  old name is not looked for.
- FO-16 F42's other half, above. Decision, after a listen.
- FO-17 Listening items for batch 5. Done: added to item 6h below.
- FO-18 The old app's Vocal tab was not checked against the `key_uncertain` flag and the
  "replaced" error. Not to be done: that UI is frozen and due for removal.
- FO-19 The Compare and Stems routes took `sets[0]`, the oldest stem set, where Release
  took the newest. Done 2026-12-03: both use `workflow.preferred`.
- FO-20 Release captions the versions of a vocal-mix master "From Logic stems". Next audit.
- FO-21 Each import or separation leaves the earlier stem sets in place; nothing removes
  them. Roadmap (G4).
- FO-22 A speaker simulation's `trim_db` is stored and shown nowhere. Next audit.
- FO-23 The test for the write-ahead retry catches the old behaviour about three runs in
  four. Next audit.
- FO-24 Importing stems loads the whole bounce to read its sample rate. Next audit.
- FO-25 A file that is refused (too short, silent, the same as the reference) had already
  been copied into a project folder with no run. Done 2026-12-03, with F35.
- FO-26 "Lossless only" at upload and at stem import went by the file's name. Done
  2026-12-03: the app refuses lossy audio under a lossless name.
- FO-27 A reference's stored analysis carries no version, so `ref refresh` cannot tell a
  mono reference measured before F16. Next audit.
- FO-28 Anything ffmpeg decodes is called lossy, Apple Lossless in an `.m4a` included, and
  a cut-short MP3 or AAC is not detected. Since FO-26 the app also refuses Apple Lossless
  renamed `.wav` as lossy, with a message that is then wrong about the file. Next audit.
- FO-29 The vocal workflow, the vocal mix assistant and `track.set_sections` load audio
  without the new length check; a very short vocal or instrumental may still crash in
  `sections._features`. Next audit.
- FO-30 The `heavy_limiting` message says "a lower target will sound cleaner" even when
  the run had no target. Next audit.
- FO-31 In the player, the jump back at the end of a loop is still a hard cut; every other
  start and stop fades. Next audit.
- FO-32 Ctrl-C on `masterbench ui` still waits for the running job (`JobRunner.shutdown`),
  the other half of F5. Since 2026-12-07 a job can be asked to stop, so this is now a
  choice and not a missing piece: see FO-71, settled on 2026-12-09.
- FO-33 The old app's "other masters" list (`ui/app.py`) still takes the newest 200
  masters and then picks out the track. Not to be done: that UI is frozen and due for
  removal.
- FO-34 A disabled "quiet" button looks the same as an enabled one
  (`ui/Button.module.css`). Next audit.
- FO-35 Other browser checks may read a value right after a heading appears, as the one
  fixed in batch 8 did. **Done with R3 (2026-12-07):** every such read waits for its value.
- FO-36 Dragging the waveform is silent. Decision: keep it, or play while dragging.
- FO-37 If `settings.toml` is broken by hand while the app runs, saving from the app ends
  in a 500 (`config.save_settings` reads the file without the new error). Next audit.
- FO-38 A 16x meter reads an ordinary master 0.002 dB over the ceiling, and a heavily
  limited one up to 0.036 dB over; ffmpeg and the project's 4x meter read under. It is
  F29 again, with smaller figures. Decided 2026-12-03: 4x stays, and the Phase 1 note
  says what a finer meter reads.
- FO-39 With room tone that has low-frequency content under a vocal (pink noise at -50 to
  -40 dB), the pitch tracker finds a note that is not there and bridges gaps, and the
  tone dips up to 4.8 dB through a switch between original and engine. With breath noise
  above 1.5 kHz neither happens. Next audit; it needs a real recording (item 6h).
- FO-40 The engine can still send in one step: `mix_assistant.mix(notes=True)` asks for
  notes with no question, and only the old app's Vocal tab uses it (`ui/vocal_tab.py`).
  Not to be done on its own: remove the parameter with that UI, at the end of slice 10f.
- FO-41 `masterbench master`, `analyze` and `batch` on the command line, the watch folder
  and the MCP server still take lossy audio under a lossless name and flag it
  (`lossy_source`), where the app now refuses it. Decided 2026-12-03: the flag stays,
  since they also take an honest MP3. Not to be done.
- FO-42 A batch upload with one lossy file among the bounces is refused as a whole, where
  a bounce that cannot be read fails alone and the rest are mastered
  (`uploads.Staging.add`). Next audit.
- FO-43 The command line's question shows the cost, not the payload; `--payload` prints
  it, as a separate run. The app shows both in one step. The question is also asked when
  no key is set, and the answer "yes" then ends in the missing-key error. Next audit.
- FO-44 The list of refusal categories that are billed with no output is copied from the
  API's documentation (`mix_notes.BILLED_EMPTY_REFUSALS`) and can go out of date; a
  category added later would be paid for and not counted. Next audit; the API's `usage`
  has no field that says "billed".
- FO-45 A session now ends after 30 minutes without a word from the page. If a browser
  stops a background tab's once-a-minute report for that long while Robin works in Logic,
  the break clock starts again although the listening went on. Next audit, after the Mac
  check (item 6x); the fix would be to report on returning to the tab and count the gap.
- FO-46 A master that is stopped rather than failing (the process killed, the power gone)
  still leaves a run folder with no `run.json` and the copy of its bounce. Roadmap: the
  repair command (G4).
- FO-47 The vocal mix assistant writes its own parts before it masters; whether a master
  that then fails leaves them was not looked at. Next audit, as a lead.
- FO-48 The old app's session never ends while it runs (`ui/app.py` holds one id). Not to
  be done: that UI is frozen and due for removal.
- FO-49 `mixed` in `tests/test_vocal_mix.py` is module-scoped and runs a whole vocal mix
  before any test's `isolated_state`, so the engine sees the real state folder and home
  while it runs. Nothing is known to be read from or written to them. Done on 2026-12-09:
  the fixture is `one_click`, filled in the file's `shared` folder, and `mixed` hands it
  to a test with the folder put back.
- FO-50 `tests/test_api_screens.py`, `test_speakers.py` and `test_streaming.py` master the
  same loop again for each test, about 80 worker seconds together. Not to be done now:
  some 20 s of a six-minute run. Take it with `shared` if those files grow.
- FO-51 `LONGEST_FILES` in `tests/conftest.py` is kept by hand and names `test_ui.py`,
  which R10 removes. Roadmap: R10 measures the files again and updates the list.
- FO-52 Side by side, the tests keep the numeric libraries to one thread, and so does CI.
  The app lets them use every core. Only `uv run pytest -n 0` covers that, and it is run
  by hand. A decision: accept it, or have CI run a few analysis tests in one process too.
- FO-53 The crash the tests met can happen to the tool itself. On a new install, two
  `masterbench` processes that analyze for the first time at the same moment (the watch
  folder and the app, or two Quick Actions) fill numba's folder together. Reproduced only
  through the tests. Since R1 (2026-12-06) `masterbench doctor` analyzes a loop first, which
  fills the folder, and the README says to run it before anything else. The tool itself is
  still not protected when that is skipped. A decision: accept that, or take a lock around
  the first analysis.
- FO-54 `doctor.py`: the plugin row tries the first three plugins the scan lists and stops
  at the first that hosts. It shows that hosting works here, not that one particular plugin
  does. A decision after the Mac trial: leave it, or add `--plugin PATH`.
- FO-55 The app's check scans for plugins on its job's thread, as "Find my plugins" does on
  a request's. Harmless in the app, whose main thread never hosts. A test that ran the real
  list through the route would spoil the plugin tests that follow in its process, so
  `tests/test_api.py` stands the checks in. Won't do: it is a gotcha in `CLAUDE.md` now.
- FO-56 The doctor does not separate a file or make a live request to Claude. Won't do:
  the first downloads a model and the second sends, and the check does neither by rule.
  Mac items 4 and 6a cover them.
- FO-57 The doctor does not start the MCP server. Next audit of Interfaces: is a row that
  lists the tools in-process worth having, given `tests/test_mcp.py`?
- FO-58 The doctor's fix lines are Homebrew's on any system. Won't do: the tool is for one
  Mac, and Linux is only where the tests run.
- FO-59 `scripts/verify_stack.py` and `tests/test_spike.py` (the slow test) overlap with
  the doctor now. A decision after the Mac trial: remove both, or keep them as the guard
  against a dependency bump that breaks an API the tool leans on.
- FO-60 Two browser checks cannot fail as written: `check_master.js` reports "a finding's
  button moves the playhead" whatever the playhead did, and `check_rest.js` counts one
  "Genre default" mark after "Make default", which is also the count before. Next audit
  of the front end.
- FO-61 The old app's two checks (`check_player.js`, `check_vocal.js`) are not in
  `scripts/run_checks.sh` or CI. Won't do: the Gradio UI is frozen and goes with R10, and
  its checks go with it.
- FO-62 The browser checks run in Chromium only. Playwright's WebKit runs on Linux and is
  the nearest thing to Safari a runner has. Decision, after the Mac trial has shown
  whether Safari differs: run the five in WebKit too (about two more minutes a run).
- FO-63 The "Browser checks" job installs the whole Python environment again (PyTorch
  included, about 6 GB). Won't do anything about it: from uv's cache that step took 28 s
  in the job's first run, and a job of its own fails for one kind of reason.
- FO-64 The MCP server has no tool for `progress.changes`; `compare_runs` gives the raw
  differences only. Done on 2026-12-09: `changes_since_last_bounce`.
- FO-65 The detectors keep a limited number of moments (`MAX_EVENTS`), so a finding that
  was left out of the earlier list can appear as new when another is cleared. Next audit
  of Analysis: say in the report how many were left out, and let `changes` say so.
- FO-66 `progress._head_shift` tries two ways only: cut at the end or cut at the start by
  the whole difference. A bounce cut at both ends, or a very even one, is lined up at the
  start. Decision, after two real bounces have been compared (Mac item 6aa): leave it, or
  search for the shift.
- FO-67 `progress.changes` does not warn when the thresholds in `settings.toml` or the
  tool's version changed between the two runs, though a finding can clear for that reason
  alone. Next audit of Learning Loop.
- FO-68 Some findings have no figure to grade by and are "as before" whenever they are in
  both bounces: `already_mastered`, `resonance`, `bass_out_of_key`, `silence_*`,
  `key_uncertain`, `lossy_target`, `mono`. Next audit of Learning Loop, with R7's
  thresholds.
- FO-69 The old app has no "since the last bounce". Won't do: the Gradio UI is frozen and
  goes with R10, and `masterbench changes` works beside it.
- FO-70 Cancel stops a job between stages only, and most kinds of job have one stage: a
  separation, the previews, alternate versions, a pitch report and tuning's engine pass
  cannot be stopped once they run. Roadmap: this is the reason R5's step B asked for
  (heavy jobs in a process of their own, ended on cancel).
- FO-71 Ctrl-C on `masterbench ui` still lets the running job finish (FO-32). With
  `JobRunner.cancel` it could stop at the next stage instead. Settled on 2026-12-09: it
  stops, and says so in the terminal ("Before the Mac trial").
- FO-72 A cancelled batch keeps the masters it finished as runs but writes no
  `batch.json`, so there is no batch record and no consistency report for them. Done on
  2026-12-09: the record is written, marked `stopped`, and the Batch screen shows it.
- FO-73 `stems.workflow.rebalance_and_master` writes the rebalanced mix before its master
  starts, and it stays when the master fails or is cancelled. The file is whole and is
  written again under the same name, so it only takes room. Done on 2026-12-09: the mix
  goes with the master that did not happen, unless an earlier rebalance had left it.
- FO-74 A vocal mix cancelled while "asking for AI mix notes" is kept as a run, but the
  Vocal Mix screen shows only "Cancelled" and not the mix. Closed on 2026-12-09 as not a
  fault: the app never asks for notes inside a vocal mix (`routes/vocal.py`; they are
  asked for on the finished run), and the command line, which does, has no Cancel. Nothing
  that can be cancelled reaches that stage.
- FO-75 The old app has no way to cancel. Won't do: the Gradio UI is frozen and goes with
  R10.
- FO-76 A survey has a figure for nine thresholds. The warnings judged moment by moment or
  note by note (`sibilance_db`, `resonance_db`, `harsh_share`, `vocal_jump_db`,
  `bass_tune_cents`), the edges of the file and the DC offset give a value only where
  they fired, so for those a survey says how often and how far past, not how near the
  songs that stayed under came. Roadmap: R7's step 3 decides whether the detectors
  should report their strongest moment whether or not it passes.
- FO-77 `.github/workflows/retry-macos.yml` runs from `main` and only after a macOS job
  that never started, so it cannot be tried before it is merged. Its query was run by
  hand against the cancelled job of pull request 10 and picked it out. Next audit of Core
  & Storage: look at the first run it makes.
- FO-78 The first browser-check run with an empty cache downloads the stem model from
  GitHub while the check waits (up to fifteen minutes). A failed download fails the job.
  Won't do anything about it unless it happens: one download per cache, and the failure
  says what it is.
- FO-79 A second Ctrl-C makes the server quit at once, but the process still waits for the
  job's thread to reach its stage, and a job of one stage (a separation) runs to its end
  first. Roadmap: step B of R5, as FO-70.
- FO-80 `masterbench survey` measures one song at a time. Two at once would halve the
  wait on a folder of forty, but two first analyses together are what FO-53 is about.
  Decision, after the Mac has timed a folder (`MAC_TRIAL.md`, part 7).

### Ideas, not fixes

Since 2026-12-04 the ones that are planned have their plans in `ROADMAP.md`: G2 is R1
(done on 2026-12-06), G5 is R3 (done on 2026-12-07), ST1 is R7 (its command done on 2026-12-09), ST3 is R5 (step A done on 2026-12-07; what is left is FO-70), ST4 is R8; G4's first half is in R4.

Gaps: a job indicator that survives a reload (G1); an install check that tests encoders,
Rubber Band and background-thread plugin hosting (G2); choosing what enters a blind test
(G3; its other half, which stem set versions come from, was done with F25); a repair
command for leftovers and index drift, old stem sets among them (G4, FO-21); the browser
checks in CI, with the flows they skip (G5). Larger: a calibration pass over a private
folder of real tracks (ST1); independent meters and trackers as test oracles (ST2; ffmpeg has checked the ceiling
and the vocal level since batch 9, a second pitch tracker is still an idea); heavy
jobs in a worker process (ST3); habits by root cause (ST4); run records with paths
relative to the data folder (ST5).

## Faster tests (R2 of the roadmap, 2026-12-04)

The Python suite took 22 min 43 s and used one core of four. It now takes about six
minutes. No test was skipped, removed or marked slow, and four were added.

### What was done

- **Side by side.** `pytest-xdist` is a dev dependency and `addopts` in `pyproject.toml`
  turns it on: one worker for each core, a whole file to a worker (`--dist loadfile`), so a
  file's own fixtures are made once as before. `uv run pytest -n 0` is one process again.
- **One thread for each worker.** The numeric libraries start a thread for every core. In
  four workers that is sixteen threads on four cores. `pytest_configure` in
  `tests/conftest.py` sets the usual limits (`OMP_NUM_THREADS` and its like) before the
  workers start; they inherit them. A run in one process is left as it was.
- **Longest files first.** xdist hands files out by how many tests they hold, which says
  little here: the file with the most tests takes 24 s and the longest takes 168 s.
  `--no-loadscope-reorder` turns that off, and `LONGEST_FILES` in `tests/conftest.py` puts
  the twelve longest files first, so that no worker is left alone with a long one.
- **A numba cache for each worker.** numba keeps what it compiles for librosa on disk,
  beside librosa. Workers that fill that folder at the same moment crash with a
  segmentation fault. Here the folder was already full, so nothing showed; CI starts with
  it empty and the first run there lost two workers within seconds. With an empty folder
  it crashed here three times out of three. Each worker now has a folder of its own under
  `.pytest_cache/numba/`, kept from run to run: four clean runs out of four from empty.
- **What a file's tests start from is made once.** Seven files analyzed or mastered the
  same material again for every test: `test_versions`, `test_notes`, `test_progress`,
  `test_mcp`, `test_habits`, `test_track` and `test_curves`. That was 28% of all worker
  time. Each now fills a data folder once (`shared` in `tests/conftest.py`), and every
  test that takes it gets the folder put back as it was made. The test bodies did not
  change.

### Decisions

- **The shared folder is put back in place, not copied to each test.** The roadmap's plan
  was to share results "as long as no test changes it". Nearly every test in those files
  changes the folder (notes, spend records, blind tests, hand corrections), so that rule
  would have shared almost nothing. A copy for each test would have carried stale paths,
  since run and reference files hold absolute ones (FO-6). So the folder stays where it
  was made and is restored from a kept copy before each test: about 50 ms against the 4 to
  11 s the setup took.
- **A test that does not take the shared data keeps an empty folder of its own.** Every
  one of the seven files has such tests, so `data_root` looks at what the test asks for.
- **`shared` sets the state folder and home itself.** pytest makes module-scoped fixtures
  before function-scoped ones, the autouse `isolated_state` included, so what fills a
  shared folder would otherwise meet the real machine's. A test holds that (INV-06).
- **The list of longest files is kept by hand.** A stale list costs seconds, never a
  wrong result. Measure again when the files change much (R10 removes `test_ui.py`).

### Measurements (4 Linux cores, each a full run of the suite)

| Run | Tests | Time | Worker seconds |
|---|---|---|---|
| One process, before | 509 | 22 min 43 s | |
| Four workers, nothing else changed | 509 | 10 min 18 s | |
| and one thread for each worker | 509 | 8 min 30 s | 1796, of them 506 in setup |
| and longest files first | 509 | 7 min 44 s | 1751 |
| and shared setup in seven files | 513 | 6 min 9 s, 5 min 54 s, 6 min 18 s | 1416, of them 216 in setup |
| The files named in a shuffled order | 513 | 6 min 54 s | |
| One process, after (`-n 0`) | 513 | 23 min 11 s | |

- The first row was measured in the morning and the rest later in the day, after the
  session's machine had been replaced. The two machines were not compared, so the last row
  says only that one process still works and takes about as long as it did.
- Four workers do not make it four times as fast. Beside three others, on one thread
  each, a test takes about 1.3 times as long as alone: the cores are not as separate as
  they look. Collecting the tests costs each worker about ten seconds as well.
- `tests/test_chain.py` hosts real plugins and needs its process's main thread. Beside
  the API tests, which host on background threads, it passed ten times in a row.
- CI, whole jobs: the Linux job went from 18 min 40 s to 8 min 20 s, and the macOS job
  from 24 min 57 s to 13 min 20 s. The tests alone took 6 min 45 s on Linux (four workers;
  16 min 54 s before) and 9 min 35 s on macOS (three workers, 510 passed and 3 skipped,
  as before: no plugins are installed there).
- Each of three deliberate breaks of the shared folder failed a test: a folder that is
  not put back, a test that gets an empty folder in its place, and state and home left
  unset while the folder is filled.

### Known gaps

- The Mac itself has not run the suite this way. The macOS runner has, but no plugins are
  installed there, so the chain tests that host one are skipped (item 6y).
- Three more files master the same loop for each test and were left: `test_api_screens`,
  `test_speakers` and `test_streaming`, about 80 worker seconds together, some 20 s of the
  run (FO-50).

## The install check (R1 of the roadmap, 2026-12-06)

`masterbench doctor` answers "which piece is missing or broken on this machine?", which
the first hour on the Mac would otherwise be spent finding out. It closes G2.

### What was built

- **`src/masterbench/doctor.py`.** Fifteen checks in a fixed order (`doctor.CHECKS`), each
  a function that returns a state, one line of what was found and one line of what to do.
  `doctor.run(paths, settings, only, progress)` returns a row for each. The states: `pass`;
  `warning` (it works with a lesser result, or something optional is not set up); `fail`
  (something the tool does will not work here); `skipped` (nothing to check).
- **Each check uses the real piece the way the engine does:** analysis of the 808 loop,
  compared with the loop's known key and tempo; ffmpeg; each codec's encoder through
  `streaming.round_trip` on one second of audio; Rubber Band through
  `engines.rubberband_latency`; four file formats written with libsndfile and read back
  through `audio_io.load`; a tone tracked, moved a semitone with the WORLD vocoder and
  tracked again; `matchering_engine.match` on the loop and the reference fixture; the data
  folder written to; the index opened; the front end's build compared with its sources;
  a file written into a folder watched with `watch.Handler`; where a key for Claude would
  come from; which notification tool there is; which stem models are downloaded; a plugin
  hosted on a main thread and on a background thread.
- **`masterbench doctor [--only NAME]... [--json]`**, status 1 when a row fails.
- **The app's "Check this install"** (`POST /api/system/check`) runs the same list as a
  job, one progress stage for each check, and Settings shows the rows. Its result changed
  shape: `{checks: [...], failed}` where it was one loop's figures and two tool names.
- **CI** runs `masterbench init` and `masterbench doctor` in both Python jobs before the
  tests. On Linux that hosts a real VST3 on a background thread in every run.

### Decisions

- **A plugin is never hosted in the process that asked.** Each attempt is a child process
  (`python -m masterbench.doctor main|thread PATH NAME`) with a 90 s limit. A process that
  has hosted on a background thread can no longer host on its main thread, and a plugin
  can crash or hang its host; neither may happen to the app or to a test run.
- **Up to three plugins are tried on a main thread;** the first that works is then tried
  on a background thread. The first in a folder may be one that wants a licence. A plugin
  that works on the main thread only is a fail: the app hosts on a background thread.
- **A missing encoder is a fail, not a warning,** although the preview only skips that
  codec and says so. The roadmap's "Done when" asked for it, and the Spotify-like preview
  is the one that goes.
- **A synced data folder is a pass.** It is the supported setup; the row says where the
  index lives. A data folder that does not exist yet is a warning and nothing is made.
- **No key for Claude is a warning,** since the two Claude features are optional. The row
  cannot tell whether an `ant auth login` profile exists and says so.
- **The fix lines are Homebrew's,** on any system: the tool is for one Mac.
- **Nothing is sent, downloaded or shown.** No request to Claude, no model download, no
  notification. So separation itself is not tried, only whether a model is there.
- **A check that raises is a failing row** and the others still run.
- **`streaming._round_trip` and `watch._Handler` lost their underscore,** so the check uses
  the previews' and the watch folder's own code instead of a copy of it.
- **`scripts/verify_stack.py` stays** as the record of Phase 0, with a pointer to the
  command. It tries the libraries themselves, some in ways the tool does not use, and
  `tests/test_spike.py` still guards a dependency bump with it (FO-59).

### Measurements (4 Linux cores)

- The whole list takes about 15 s: analysis 3 s, the two or more child processes for the
  plugin about 5 s, Rubber Band, WORLD and Matchering under a second each.
- 545 tests where there were 513: `tests/test_doctor.py` (32) and one in the front end
  (58 where there were 57). Of nine deliberate breaks of `doctor.py`, eight were caught
  by a test at once. The ninth was not: no test had the analysis hear another key than
  the loop's. It has its test now, which fails with that break in.
- The five browser checks pass; `scripts/check_app.js` waits for the rows and expects none
  to fail.
- CI, first run with the command (2026-12-06), both systems: 11 passed, 2 with a warning
  (the app's page not built in that job; no key for Claude), 0 failed, 2 skipped.
  - Linux: a Dragonfly VST3 hosted on a main thread and on a background thread; stem
    models and notifications skipped. Tests: 545 passed.
  - macOS runner: ffmpeg 9.1 (`ffmpeg-full`) encoded with `libvorbis`, `aac_at` and
    `libopus`; Rubber Band 4.0.0, with the same measured latency as 3.3.0 on Linux (3863
    samples at 44.1 kHz); the watch folder heard its file through `FSEventsObserver`;
    `terminal-notifier` is on the runner; plugins and stem models skipped. Tests: 541
    passed, 4 skipped (the three chain tests and the doctor's real-plugin test: no plugin
    there).

### Known gaps

- Nothing here has run on the Mac: Audio Units in a child process, plugins that open a
  window or ask for a licence, FSEvents, the Keychain and the notification row (item 6z).
- The plugin row says that hosting works, not that a particular plugin does (FO-54).
- The MCP server is not tried (FO-57).
- The tool is still not protected against two first analyses at once when the doctor was
  not run first (FO-53).

## Browser checks in CI (R3 of the roadmap, 2026-12-07)

The five browser checks of the new app ran only when someone ran them, by hand, through
the steps in each file's header. One script now runs them and CI runs the script. It
closes G5 and FO-35.

### What was done

- **`scripts/run_checks.sh`** runs `app`, `master`, `screens`, `vocal_stems` and `rest`,
  or the ones named. It generates the audio once (`masterbench fixtures FOLDER --extra`),
  analyzes a loop once (`masterbench doctor --only analysis`), and then for each check:
  a data folder and a state folder of its own, the references and masters the check's
  header asks for, the app on a free port, a wait for `/api/system`, the check, the app
  stopped. It ends with status 1 when a check fails and names the failed ones.
  `SHOTS=folder` keeps the screenshots and, for each check, the app's log and the log of
  its preparation.
- **`masterbench fixtures --extra`** (`fixtures.write_extra`) writes what two of the checks
  need beyond the usual files: a second reference (the loop driven hard, so brighter and
  denser than the first), a second bounce at another tempo, and a folder of four stems
  named as Logic might name them (`Lead Vox`, `Drums`, `808 Bass`, `Pads`), which add up
  to `song.wav`. Until now those were whatever files the person running the check had.
- **Playwright is pinned** in `web/package.json` (1.63.0, a dev dependency), and the
  script points Node at `web/node_modules`, so the checks and CI use one browser version.
- **The checks wait for what they read.** In about fifty places a check read a value
  straight after a click or after a fixed sleep; each now reads through a small helper,
  `settled(read, wanted)`, that reads until the value is the expected one or ten seconds
  have passed, or waits on the player itself (`waitForFunction`). Fixed sleeps went from
  17 to 9; the nine that are left wait for nothing that can be asked for (a resized
  window, two seconds in which the page must stay quiet, the gap between "Loop from here"
  and "Loop to here").
- **Switching while playing is compared with the clock.** The checks allowed the playhead
  0.1 s between the reading before a key press and the one after; on a busy machine the
  two readings are further apart than that. They now allow the time that passed between
  the readings (the page's own clock) plus 0.1 s.
- **A check whose wait runs out says so.** It used to end in an unhandled rejection: a
  stack trace, no FAIL line, no picture. Each check now prints `FAIL  the check stopped:`
  with the first line of the error and keeps the page as it stood (`NAME-stopped.png`).
- **A fourth CI job, "Browser checks"** (Ubuntu 24.04): the Python job's system packages,
  `uv sync --locked`, Node 22, `npm ci` and the build, `npx playwright install --with-deps
  chromium`, then `SHOTS=check-shots scripts/run_checks.sh`. When it fails, `check-shots`
  is kept as the artifact `browser-check-shots`.

### Decisions

- **One app for each check, not one for all five.** The checks expect what their headers
  say: a new listening session, a library with one reference, a track mastered twice. A
  shared app would make each check depend on what the one before left. It costs about
  five seconds a check.
- **The script analyzes a loop before the first check.** On a machine that never analyzed
  anything, the first analysis compiles librosa's routines (17 s here with an empty cache,
  6 s after). It is what a new install is told to do first, and it keeps that wait out of
  the checks' own time limits.
- **The app is started with `uv run` directly,** not through the script's own helper
  function: a function started with `&` gives the process number of a subshell, and
  stopping that left all five apps running in the first version.
- **The broken-selector test was done here, not in the job.** A name changed in
  `check_app.js` and one in `check_rest.js`, then a heading in `check_rest.js`: each time
  the script printed FAIL, named the check and ended with status 1. Pushing a broken
  check to see the job turn red would have proved the same with a red run on the pull
  request.
- **Separating stays unpressed** (FO-12): the model's weights are several hundred
  megabytes. Open as a decision.
- **Chromium only.** Playwright also ships WebKit, which is the nearest thing to Safari a
  Linux runner has (FO-62).

### Measurements (4 Linux cores)

- All five through the script: 127 s, 133 s and 135 s (app 18, master 22, screens 32,
  vocal and stems 28, rest 25); 117 lines of PASS each time (app 20, master 29, screens
  22, vocal and stems 27, rest 19).
- With every core kept busy twice over (eight busy loops on four cores), three runs: 271
  to 277 s, 117 lines of PASS each time. Before the reads were hardened this was not
  tried, so there is no figure for how often the old checks failed under load.
- CI, the job's first run (2026-12-07, commit `f688eb4`): 3 min 41 s for the whole job,
  117 lines of PASS. The script itself took 139 s (app 17, master 20, screens 28, vocal
  and stems 26, rest 22), about what it takes here; the rest is system packages (21 s),
  the Python environment from uv's cache (28 s), the front end (5 s) and the browser
  (13 s). Well under the ten minutes the roadmap asks for.
- The Python suite: 546 tests where there were 545 (the extra files are what they say
  and the stems add up to the song; the command's own test grew). 5 min 24 s.

### Known gaps

- The checks run in Chromium on Linux. Safari is still unchecked (Mac items 6q, 6w and 7;
  FO-62).
- Separating a bounce in the browser is not covered (FO-12).
- Two checks cannot fail as written (FO-60), and the old app's two checks are not in the
  script (FO-61).

## Did my fix land? (R6 of the roadmap, 2026-12-07)

After a second bounce the tool showed a fresh analysis and left the comparing to memory.
It now says what the bounce did to the findings of the one before it.

### What was built

- **`progress.changes(paths, run, against=None)`** compares a run's mix with the mix of
  the track's last bounce and returns a `Changes`: every finding as cleared, better,
  worse, as before or new; the bands that moved toward or away from what both runs were
  measured against; the differences in loudness, true peak, range and crest; warnings;
  and, when nothing was compared, the reason. `Changes.headline()` is the one line
  ("Since the last bounce: 3 cleared, 1 as before."), and `progress.bounces(run)` lists
  the track's other runs.
- **The last bounce** is the newest earlier run of the track whose bounce is another file
  (another `input_sha256`) and that was not made from stems or a vocal mix (`made_from`
  in its settings). It is found from the run files, not from the index.
- **Pairing.** Findings with the same code are paired: those tied to a moment by time
  (spans that overlap, or starts within 1.5 s, nearest first), resonances by frequency
  (within a sixth of an octave), and what is left in order when at most one side has a
  time, so "muddy" for the whole song and "muddy in the hook" are one finding.
- **Better or worse** comes from the finding's own figure and a table of which way is
  good and how much counts (`progress._FIGURES`): 0.5 dB for the tonal ones, 0.05 for
  correlation, one run of clipped samples, 5 cents for the bass.
- **The command line:** `masterbench changes RUN_ID [--against RUN_ID] [--json]`, and
  `analyze` and `master` end their summary with the line and the command that shows the
  rest. **The watch folder's** notification ends with the same line.
- **The app:** `GET /api/runs/{id}/changes[?against=ID]`, and a panel "Since the last
  bounce" (`web/src/analyze/Since.tsx`) above the findings on the Master result and on
  Analyze. It lists what is new, worse, better and cleared, folds away what is as before,
  names the bounce it compared with, shows the warnings, and offers the track's other
  runs under "Compare with". A track's first bounce shows no panel.

### Decisions

- **The mix is what is compared,** also for a mastered run: the fix was made in the mix,
  and the master's findings depend on the reference and the target as well.
- **A run made from stems or a vocal mix is not a bounce.** Its input is a file the tool
  wrote. It is passed over as "the last bounce", and when it is the run being looked at
  it is compared with the bounce before it.
- **Two files are one track when their names agree** once a take suffix is removed
  (`Song v2`, `Song_mix3`, `Song bounce 4`), or when `--title` says so. A bounce renamed
  from `Song` to `Song final` is a new track and shows no panel; "Compare with" cannot
  reach across tracks, `--against` can and says so.
- **A change of length is tried two ways.** The loudness of each second of the two
  bounces is lined up at the start and at the end; when the end fits better (correlation
  better by 0.05), the earlier findings are moved by the difference and the warning says
  so. Otherwise the warning says that findings near the end may have nothing to be
  compared with.
- **Bands are compared with the genre curve** when both runs used the same curve, else
  with the reference when both used the same file, else not at all. A band moved when it
  is 0.5 dB closer or further.
- **The earlier wording is shown only for better or worse.** Two "as before" findings
  nearly always differ by a digit, and showing both read as a change.
- **A comparison that fails costs the line, never the run.** `analyze`, `master` and the
  watch folder ask through `progress.since`, which logs what went wrong and gives
  nothing, so the summary and the notification still come. `masterbench changes` and the
  app's panel ask `progress.changes` itself and show the error.
- **The first bounce shows nothing in the app.** A panel saying "nothing to compare" on
  every new song would be noise; `masterbench changes` says it in a line.

### Measurements (4 Linux cores)

- The clipped fixture, then the clean loop under the same title: three cleared (clipping,
  already mastered, DC offset), one as before (the sharp bass note); mids 0.8 dB closer
  to the reference. The loop with a 3 kHz burst added at 10 s: a harsh moment new at
  0:10, the sharp bass note as before, upper mids further from the reference.
- Python tests: 565 where there were 546 (16 in `tests/test_changes.py`, one each for the
  command, the watch folder and the route). Front end: 62 where there were 58
  (`since.test.tsx`). Browser checks: 121 lines of PASS where there were 117; `master`
  took 36 s and `screens` 30 s through the script.

### Known gaps

- Nothing has been tried on two real bounces of a song (Mac item 6aa). The tolerances
  (1.5 s, 0.5 dB, a sixth of an octave) are first guesses.
- The detectors list a limited number of moments, so when one is cleared another that was
  left out before can appear as new (FO-65).
- A bounce cut at both ends, or one whose arrangement changed in the middle, is lined up
  at the start; the short loop fixture was too even for a cut at its start to be found
  (FO-66).
- Nothing warns when the thresholds or the tool's version changed between the two runs
  (FO-67), and some findings carry no figure to grade by (FO-68).
- The MCP server offers `compare_runs` but not this (FO-64). The old app has no panel
  (FO-69, won't do).

## Cancelling a job (R5 of the roadmap, step A, 2026-12-07)

A separation or a long master could not be stopped from the app; the choice was to wait
or to quit. A job can now be asked to stop. This is step A of R5: the job stops between
two stages. Stopping in the middle of one needs the job in a process of its own (step B).

### What was built

- **`JobRunner.cancel(job_id)`** (`api/jobs.py`). A job that is waiting becomes
  `cancelled` at once and never runs. A running one is marked (`stopping`), and the
  progress function the runner hands to the work raises `Cancelled` the next time the
  work reports a stage. A job that has ended is left as it ended.
- **`POST /api/jobs/{id}/cancel`** answers with the job as it then stands; an unknown id
  is a 404.
- **`Progress` (`web/src/ui/Progress.tsx`) has the button.** It now takes what `useJob`
  returns (`<Progress of={job} />`, in all 19 places) and shows the stage, the bar and
  Cancel while the job is going, "Stopping after: STAGE" once it was pressed, and a line
  when the job ended cancelled: "Cancelled after “STAGE”" or "Cancelled before it
  started". A cancelled job has no error, so no screen shows it as a failure.
- **An upload goes when its job is taken out of the queue.** The work removes its upload
  when it ends, but a job that never runs has no work; the eight routes that hold an
  upload now hand the runner what to call instead (`submit(..., unused)`).
- **A vocal mix takes back what it wrote** (`mix_assistant._Attempt`): the folder of
  parts when no `vocal_mix.json` was written, and a track that was made for it. It writes
  its parts before the master starts, so the master's own undo did not cover them, for a
  cancel or for any other failure.

### Decisions

- **`Cancelled` is a `BaseException`.** `batch.run_batch` catches `Exception` for each
  track and moves on, which is right for a bad file and wrong for a stop. The undo in
  `pipeline`, `library.add` and `index` already catches `BaseException`, so those still
  take back what they wrote.
- **A stage at 1.0 never raises.** `pipeline.master` reports "Done" after the run is
  whole; a cancel that lands there would say "Cancelled" beside a finished run. The job
  ends as done.
- **A job in its last stage finishes, and the app says so** before it happens: "It stops
  when this stage is done, or finishes if this is the last one. Separating a song is a
  single stage." Most kinds of job report one stage (separation, previews, versions, a
  pitch report, the low end, a request to Claude), so for those Cancel only works while
  they wait.
- **A request to Claude is never cut off after it was sent.** Notes and trends report
  their one stage before the send, so a cancel either comes before it or waits for the
  reply, which is stored and counted as before (INV-18).
- **What was whole is kept.** A batch that is cancelled keeps the masters it finished; a
  vocal brought in from a full mix keeps the analysis that was done before the
  separation; a vocal mix cancelled while "asking for AI mix notes" is kept as a run. The
  line under the form says so.
- **Ctrl-C was left alone.** It still waits for the running job (FO-32). Marking the job
  on shutdown is now three lines, but it would undo a master that quitting used to let
  finish, which is a choice (FO-71). *(Settled on 2026-12-09: it stops the job. "Before
  the Mac trial" below.)*

### Measurements (4 Linux cores)

- A master of the 14 s loop, cancelled while matching to the reference: the job ended
  `cancelled` at that stage, with no run folder, no copy of the bounce, no track and no
  upload, and the same bounce mastered straight after
  (`tests/test_api_runs.py::test_a_cancelled_master_stops_at_its_next_stage_and_leaves_no_file`).
- In the browser check, Cancel pressed at 8% of a master: "Cancelled after “Analyzing the
  mix”", no run listed, the form ready again, and the next master ran as before.
- Python tests: 570 where there were 565. Front end: 66 where there were 62
  (`cancel.test.tsx`). Browser checks: 124 lines of PASS where there were 121.

### Known gaps

- A stage that is under way cannot be stopped, and a separation is one stage of minutes
  (FO-70). Nothing has been timed on a real song (Mac item 6ab).
- Cancel is on the screen that started the job, while that screen is open. After a
  reload, or from another screen, there is no button (FO-9, G1).
- A cancelled batch writes no `batch.json` for the masters it finished (FO-72), a
  rebalance leaves its rebalanced mix (FO-73), and a vocal mix cancelled at its notes
  shows only "Cancelled" (FO-74). The first two were done on 2026-12-09 and the third
  turned out not to happen ("Before the Mac trial").
- The old app has no Cancel (FO-75, won't do).

## Before the Mac trial (2026-12-09)

What could be done without the Mac, so that one visit to it answers more: the survey
command (the first step of R7), one ordered list for the trial, six follow-on items and
three decisions Robin handed over.

### What was built

- **`masterbench survey FOLDER [--genre G] [--out FILE] [--anonymous]`**
  (`src/masterbench/survey.py`). Every audio file under the folder is measured as an
  analysis measures it (`pipeline.measure`) and nothing is stored: no project, no run, no
  copy. It prints two tables and writes one file of numbers. For each warning: how many
  songs raised it, how many times, and the 10th, 50th and 90th of a hundred of the values
  it gave. For nine thresholds whose figure every analysis holds: where the songs'
  figures lie, the threshold, and the share of songs past it. And a row for each song. A
  file that cannot be measured is listed with its reason and the rest go on. With
  `--anonymous` the file holds no title, no folder name and no reason text; songs are
  numbered.
- **`MAC_TRIAL.md`**: the forty-odd items of "Still to verify on the Mac", in nine parts
  in the order to do them, each with its step, a line to write on and its item number
  here. This section stays the place where an item is explained.
- **An MCP tool, `changes_since_last_bounce`** (FO-64): what `masterbench changes` prints,
  for a client that asks by run id.
- **A set that is stopped keeps its record** (FO-72). `batch.run_batch` writes
  `batch.json` for the masters that finished, with `stopped` and how many tracks were
  asked for; the Batch screen reads the sets again when its job ends cancelled and says
  "This set was stopped after 2 of 4 tracks."
- **A rebalance that is stopped takes its mix back** (FO-73), unless an earlier rebalance
  with the same gains had left the same file.
- **`Compare.tsx` and `Library.tsx` act on a finished job through `useResult`** (FO-11),
  and the vocal mix tests fill their folder through `shared` (FO-49).

### Decisions

Robin asked for the three open ones to be settled as recommended.

- **The macOS job stays on every pull request (FO-8).** Moving it to `main` only would
  have meant fewer red runs and less coverage: on `main` nobody re-runs a cancelled job,
  and by 2026-12-02 it had been cancelled on four pushes to `main` in a row. It is the
  only run on the machine the tool is for. What was wrong was the hand-made re-run, so
  that is what was automated: once, and only for a job that never started.
- **The stems check separates with the real model (FO-12).** The note that kept it out
  said "several hundred megabytes"; the default model, `mdx-2`, is 67 MB, and a 16 s
  bounce separates in about half a minute on four cores. CI caches the model's folder.
  On another machine the check copies the model that machine has already downloaded, and
  with none it prints a SKIP line: a check downloads nothing nobody asked for. The copy
  is so that nothing a check does reaches the real state folder.
- **Ctrl-C stops the running job at its next stage (FO-71).** Quitting used to wait for
  the whole job, and the wait was in the server, not at exit: a page that follows a job
  holds a connection open, and the server waits for its connections before it runs any
  shutdown code. So the jobs are asked at the signal (`api.app.Server.handle_exit`): a
  waiting job is taken out with its upload, a running one stops as Cancel stops it and
  takes back what it made, the page hears "cancelled", and the server can close. The
  terminal says which job it is waiting for. A master that quitting used to let finish is
  now undone; that was the cost, and a half-made run after an impatient second Ctrl-C was
  the cost of the other choice.
- **A survey's default file is named after the folder and is never written over.** The
  plan is two surveys, and the second would have replaced the first. It says so before
  it measures, not after.
- **A survey goes on after a file it cannot measure,** as a batch does, and lists it.
- **FO-74 was not a fault.** The app never asks for notes inside a vocal mix, so nothing
  that can be cancelled reaches "asking for AI mix notes".

### Measurements (4 Linux cores)

- The survey of the six generated files (10 to 16 s each), against a hip-hop reference:
  7.5 s. Three of the six are past `already_mastered_lufs` and three past `low_crest_db`,
  which says something about the fixtures and nothing about the thresholds.
- A separation of the 16 s stems fixture's bounce with `mdx-2`, model on disk: 33 s from
  the command line. The stems check takes 40 to 55 s with it where it took about 30 s,
  and the five together 131 s.
- Ctrl-C on the app while it mastered a 110 s file, 5 s in: the line "Mastering long.wav:
  stopping when this stage is done (Analyzing the mix)", the page's stream ended
  `cancelled`, the process exited with status 0 after 5.7 s, and no project, run or
  upload was left.
- Python tests: 580 where there were 570 (`tests/test_survey.py` and one each in
  `test_api.py`, `test_batch.py`, `test_mcp.py`, `test_stems.py`). Front end: 68 where
  there were 66. Browser checks: 129 lines of PASS where there were 124.

### Known gaps

- Nine thresholds have a figure in a survey; the rest have their warnings' values only
  (FO-76). No survey has been run on a real song, and how long a folder of forty takes
  is not known (FO-80, Mac item 6ac).
- The retry of the macOS job has not run yet (FO-77).
- A second Ctrl-C still waits for the job's thread, and a job of one stage still runs to
  its end (FO-79, FO-70).
- A set stopped before its first master finished leaves no record: there is nothing to
  record.

## Still to verify on the Mac

`MAC_TRIAL.md` is this list in the order to do it, with a line to write on for each step.
An item added here gets a step there.

Start with `uv run masterbench doctor` and read its rows: it answers items 2, 3, 5 and the
first half of items 1 and 6 by trying them. Note here what it says. (`scripts/verify_stack.py`
is the older script; it also downloads a separation model.)

On a new install, let `masterbench doctor` (or the first analysis or master) finish before
anything else is started (the watch folder, a second command): two first analyses at the
same moment can crash (FO-53). After that one it does not matter.

"The app" below is the new one, which `uv run masterbench ui` opens. Where it does not work,
`uv run masterbench ui --classic` opens the old UI, which has the same things as tabs.

1. **Plugin hosting with your plugins:** VST3 hosting is verified on Linux with free
   plugins. `masterbench doctor` hosts one of yours on a main thread and on a background
   thread and says which. Still to check by hand: an Audio Unit, one of your own plugins in a preset round trip
   (`masterbench preset add-plugin NAME /path/to/Plugin.vst3`, then master twice and compare),
   and Waves through its WaveShell (`--plugin-name`).
2. **Homebrew ffmpeg encoders:** `masterbench doctor --only encoders` encodes with each
   and names `ffmpeg-full` when one is missing. *(Checked on a macOS runner, 2026-11-30: plain `ffmpeg`
   lacks `libvorbis`, so the setup uses `ffmpeg-full`. On your Mac: if `ffmpeg` is already
   installed, `brew unlink ffmpeg` before `brew link ffmpeg-full`, then
   `ffmpeg -encoders | grep -E "libvorbis|libopus|aac_at"` should list all three.)*
   `libvorbis`, `libopus`, and whether `aac_at` (AudioToolbox,
   closer to Apple's encoder) is present. The codec check prefers `aac_at` when it exists.
3. **Source builds:** `pyworld` and `diffq` have no macOS arm64 wheels for Python 3.12, so
   `uv sync` compiles them. That needs the Xcode Command Line Tools. The doctor's "WORLD
   vocoder" row shows that the compiled `pyworld` works.
4. **Separation on a real song:** time `masterbench separate song.wav` for each model
   (`mdx-2`, `roformer-2`, `demucs-4-fast`, `demucs-4`), and judge whether the vocal-to-beat
   figure matches what you hear.
5. **watchdog** on the FSEvents backend (inotify was used here): the doctor's "Watch
   folder" row writes a file into a watched folder and names the backend that heard it.
   *(Passed on a macOS runner with `FSEventsObserver`, 2026-12-06. A real bounce written
   by Logic into the Inbox is still item 8.)*
6. **Notifications** through `osascript` or `terminal-notifier` (only the latter can open
   the run link on click; the doctor says which one is there, and shows none), the Quick
   Action, and the LaunchAgent.
6c. **Phase 6 on real tracks:** analyze a few finished songs and check the key, the
   sections (`masterbench sections RUN_ID`), the 808 table (`masterbench lowend RUN_ID`),
   and whether the flags match what you hear. Add five or more references to a genre and
   run `masterbench curve build GENRE`.
6a. **AI notes:** run `masterbench notes RUN_ID --payload` to see what would be sent, then
   without `--payload` once a key is set: it shows the cost and asks before sending. This
   is the first live call. Afterwards `spend/` in the data folder holds one record of it.
6b. **Quick Action:** follow `quick_action/README.md`.
6d. **MCP from Claude Code:** `claude mcp add masterbench -- uv run --project "$PWD" masterbench mcp`,
   then ask it to compare two runs, to say what your last bounce changed
   (`changes_since_last_bounce`, 2026-12-09) and to list your habits. This is the first
   time a model uses the tools.
6e. **Alternate versions from real stems:** `masterbench versions RUN_ID` after
   `masterbench stems import`. Check the reported "stems versus bounce" figure first; if it
   is poor, export the stems with the mix-bus processing off or printed.
6f. **Calibration and breaks:** `masterbench calibrate` with a phone SPL meter, and whether
   the break notification appears after 50 minutes with the app open (Settings has the
   calibration noise and the break switch).
6g. **Phase 8, the blind test that picks the engine.** Export one dry lead vocal from
   Logic, the same vocal through Waves Tune and through Flex Pitch (same region, same
   sample rate), then:
   `masterbench vocal benchmark vocal.wav --track "Song" --add "Waves=waves.wav" --add "Flex Pitch=flex.wav"`.
   Open the app's Vocal screen, choose the vocal under "Which vocal", press Check pitch,
   then Blind test in the player. (Outside versions can also be added there, under "Add a
   version tuned elsewhere".) The result is logged with the track. Tell the next
   session which engine won and it becomes the presets' default.
6h. **Phase 8 on a real vocal, before trusting it:** `masterbench vocal report vocal.wav`
   and compare the notes it lists with what you hear; check the first and last consonant of
   a tuned phrase for clicks; try a phrase with breathy or creaky notes. Since batch 5 of
   the broad scan: listen to consonants and breaths in the middle of a tuned phrase (the
   correction now runs through them), and set one note to "leave alone" next to a tuned
   one in a legato phrase, with each engine. Does the note left alone sound untouched? That
   answer settles the open half of F42. Since batch 9: on a take with audible room tone or
   hum, check that the report lists no note where nobody sings, and listen to the room
   just before and after each sung phrase for a dip (FO-39).
6i. **Phase 9 by ear.** Bounce a dry lead and its instrumental from the same point and run
   `masterbench vocal mix vocal.wav beat.wav --genre hip-hop --title "Song"` (or the app's
   Vocal Mix screen). Listen to `lead_vocal.wav` alone first: is the de-esser too much, does the
   corrective cut take something that belongs, do the rider's moves sound natural. Then try
   the three chains. To put a Soundtoys plugin on the vocal: make a chain preset with
   `masterbench preset add-plugin`, copy a vocal chain into `presets/vocal/` and set
   `insert = "that-preset"`.
6j. **Automatic reference on real records:** add two contrasting references to one genre,
   run `masterbench ref suggest song.wav --genre hip-hop` on a few of your mixes, and see
   whether the ranking matches your own judgement before setting
   `default_reference = "auto"`.
6k. **The new app:** `brew install node`, then `uv run masterbench ui`. If it does not come up
   or misbehaves in Safari, `uv run masterbench ui --classic` is the old UI. The first
   start runs `npm ci` and a build (a minute or so); later starts rebuild only after a pull that
   changed `web/`. Check it in Safari: the fonts, the Night and Day themes, the calibration
   noise, the install check in Settings, and whether a break notification appears.
6l. **The new Master screen by ear:** drop a real bounce on it and master it. Listen for
   clicks when switching version, check that matching holds the level, try a blind test,
   and watch memory in Activity Monitor with a full-length track. `scripts/check_master.js`
   has the steps to run the browser check against your own file.
6m. **Compare and Analyze by ear and eye:** add another master, the encoded versions and
   the speaker simulations to one comparison and switch between them; check the tonal
   balance chart against what you hear; and make the first real mix-notes request from the
   Analyze screen (preview first, then send), which is also the first live call to Claude.
6n. **Stems and Vocal in the new app:** bring in real Logic stems (choose all the files at
   once) and try a rebalance; separate a bounce with the real model; bring in a real dry
   vocal, check it, edit a note, tune it and listen; then run a vocal mix with its beat.
   `scripts/check_vocal_stems.js` runs the same path on your own files.
6o. **The rest of the new app:** master two or three real bounces as a set in Batch; open
   Release for one of them and make the instrumental and a cappella from real stems; look
   at Progress once a few tracks are in; in Library add references, build a curve, open a
   chain and use "Find my plugins" to add one of yours; in Settings change a target and
   check `settings.toml` (any comments you had in it will be gone after the first save).
6p. **A plugin chain from the app:** master a bounce through a chain that hosts one of your
   plugins from the new app (and from the old one). Both run it on a background thread. If
   it fails, crashes or sounds wrong there but `masterbench master --pre CHAIN` is fine,
   that plugin needs the main thread, and the app will need to run plugin chains in a
   process of their own.
6q. **Safari and the cross-site guard:** the app refuses requests the browser marks as
   coming from another site (`Sec-Fetch-Site`). Chromium was checked; Safari was not. If
   the app loads but nothing in it works in Safari, that guard is the first suspect
   (`api/app.py` `LocalOnly`).
6r. **The tests and your iCloud Drive:** until 2026-12-02 one test looked for iCloud Drive
   in the real home folder (F19 above); it now looks only in the test's own. The check that
   is left for the Mac: with iCloud Drive on, note whether a `MasterBench` folder exists
   there, run `uv run pytest`, and confirm that nothing was created or changed in iCloud
   Drive and that `tests/test_cli.py` passes.
6s. **Re-bouncing over the same file name:** with `masterbench watch` running, bounce a
   song into the Inbox, then bounce it again with Logic's "Replace". A second analysis
   should appear. Since 2026-12-02 the watcher also listens for a file being written
   again, which is what an overwrite is on Linux; what macOS reports for Logic's
   "Replace" has not been seen. Also watch the terminal for a while with the Inbox in
   iCloud Drive: if macOS reports a change when only a file's attributes changed, each one
   costs a re-read of that file (it is then skipped as already analyzed, with no
   notification), and I would want to know if that happens often.
6t. **Where the index lives:** if your data folder is in iCloud Drive, in `~/Documents` or
   `~/Desktop` (which macOS syncs when "Desktop & Documents Folders" is on), in a Dropbox,
   OneDrive or Google Drive folder, or reached through a symlink into one, `masterbench
   init` should say the index is kept on this machine. If it does not, the SQLite file is
   being synced, which can damage it.
6u. **Batch 6 of the broad scan, on the Mac:** (a) if a streaming preview was made while
   plain `ffmpeg` was installed, it has no Ogg Vorbis version; after `brew install
   ffmpeg-full`, "Encode again" on Compare, or `masterbench preview RUN_ID`, should add it.
   (b) Play each speaker simulation with Match loudness off: none should distort now that
   they are kept under full scale (`trim_db` in `previews/speakers.json` says by how much).
   (c) Rebalance real stems, master, and make the instrumental and a cappella on Release:
   "stems versus bounce" should be far under -25 dB. Do the same for a vocal-mix master;
   its a cappella is the processed vocal. (d) With two stem sets on a track, Release offers
   "From which stems".
6v. **Batch 7 of the broad scan, on the Mac:** (a) a WAV or AIFF whose header promises
   more audio than the file holds is now refused as incomplete. Every real bounce should
   still load: master one WAV and one AIFF bounced from Logic, and one file that has been
   through iCloud Drive. If a whole file is ever called incomplete, that is a bug in
   `audio_io._refuse_cut_short`; send me the first twelve bytes and the file's size.
   (b) Analyze a mono bounce against a stereo reference: the band differences should look
   like those of the stereo bounce of the same mix, not 3 dB over in every band. A mono
   reference added before 2026-12-02 still holds the old figures; remove it and add it
   again. (c) Set sections by hand, then analyze a re-bounce with the ending cut off: the
   remaining sections keep your labels and the analysis says which marker was left out.
   (d) `masterbench master FILE --match-loudness` against a much louder reference: the
   limiter stops at 6 dB and the summary says the master was turned down, and by how much.
6w. **Batch 8 of the broad scan, on the Mac:** (a) by ear, in Safari and in Chrome: play,
   pause, click and drag on the waveform, set and clear a loop. None should click. Each
   starts and stops over 15 ms; the jump back at the end of a loop is still a plain cut.
   (b) Drag along the waveform while it plays: it is silent during the drag and picks up
   where you let go. Say if you would rather hear it while dragging. (c) Press Space twice
   quickly on a page that has just loaded: one set of audio, and Pause stops it.
   (d) With a reference shorter than your mix, loop a section near the end of the mix and
   switch to the reference: silence, and the playhead and the other versions stay in step.
   The first such loop copies the shorter file in memory, so a pause of a moment there is
   expected. (e) Check the pitch of a full-length vocal: the note editor should open
   showing about half a minute, scroll sideways with the trackpad, and zoom with its three
   buttons; notes should be wide enough to grab. On a phone or tablet, a finger on a note
   drags it and a finger elsewhere scrolls. (f) With "Follow the Mac's appearance" on,
   switch macOS between light and dark while a screen other than Settings is open: the app
   follows at once. (g) With VoiceOver on, follow a link in the nav: the new screen's name
   is read. (h) Put a typo in `settings.toml`: every command answers with one line naming
   the file and the setting.
6x. **A session with the app in the background:** leave the app open in a tab, work in
   Logic for 40 minutes without looking at it, and come back. The session readout should
   still count from when you started. If it shows a new session, the browser stopped the
   tab's once-a-minute report (FO-45).
6y. **The tests, side by side, on the Mac:** `uv run pytest` with your plugins installed.
   It should pass in a few minutes and use every core. If a chain test fails that passes
   with `uv run pytest -n 0`, hosting a plugin in a worker is the cause: say so, and use
   `-n 0` until it is fixed.
6z. **The install check on the Mac:** `uv run masterbench doctor`, first thing. Note each
   row that is not "pass". In particular: whether the plugin row hosts one of your
   plugins, an Audio Unit among them, or stops at one that opens a window or wants a
   licence (it gives each 90 s and tries three); what the Watch folder, Key for Claude and
   Notifications rows say; and how long the whole list takes with your plugin folder. Then
   the same from Settings in the app ("Check this install").
6aa. **Since the last bounce, on a real song:** bounce a mix, fix one thing a finding
   named, bounce again as `Song v2` (or under the same name), and drop it on the Master
   screen. Check that the panel appears without a click, that what you fixed is under
   Cleared or "Still there, better", and that nothing is listed as new that you can hear
   was there before. Then a bounce that starts a bar later: does the warning say it was
   lined up? Note any finding that is paired wrongly, and whether a renamed bounce
   (`Song final`) is the same track for you or not.
6ab. **Cancel, on a real song:** start a master and press Cancel; note how long it takes
   to stop (it finishes the stage under way) and check that no run appears under Recent.
   Start a separation with a master queued behind it: cancel the master (it should go at
   once), then the separation (it will finish; note how long that is, since it decides
   whether step B of R5 is worth doing).
6ac. **The survey, on two folders:** `uv run masterbench survey FOLDER --genre G
   --anonymous --out survey-released.json` on finished records you trust, and the same
   with `--out survey-mixes.json` on your own mixes before mastering. Note how many songs
   each held, how long each took, any song left out and why, and any warning in the
   printed table that you know to be wrong. The two files are what R7's next session
   reads. Lossy files are measured too and flagged; a protected Apple Music file cannot
   be read and is listed as left out.
6ad. **Quitting and stopping, on a real song:** (a) start a master and press Ctrl-C in the
   terminal: it should name the job, and the prompt should return when the stage under
   way is done; note the seconds, and check that nothing new is under Recent when the
   app is started again. (b) Start a set of three in Batch and press Cancel once the
   first track is done: the screen should show the set as stopped after 1 of 3, with the
   master that finished.
6ae. **The browser checks on the Mac:** after `cd web && npm ci && npx playwright install
   chromium`, `scripts/run_checks.sh` runs the five checks against apps of their own on
   generated audio. Once the Mac has separated anything, the stems check also separates
   with a copy of the Mac's model. Chromium only: it says nothing about Safari.
7. **Phase 2 by ear:** the player in Safari or Chrome (switching, loops, blind mode). In
   the app that is items 6l and 6m; the old UI's player is only worth checking if you end
   up using `--classic`.
8. **Phase 1 on a real Logic bounce:** master it from the app's Master screen, listen to the limiter on
   808-heavy material, and drop a bounce into `~/MasterBench/Inbox/<genre>/` while
   `masterbench watch` runs.
   Since 2026-12-03 the app refuses lossy audio under a lossless name: check that Logic's
   own bounces (WAV, AIFF, and one with "Broadcast Wave" metadata) are taken as before.
