# Mystro project — Claude Code Handoff

> A personal, local-first mastering, mix-analysis and learning workbench for Robin's own tracks.
> New session: read this file and `NOTES.md`, then continue with the next unfinished phase.

**Status:** All ten phases (0 to 9) are built and tested on generated fixtures (2026-11-25). Nothing has been run on Robin's Mac, on real music, with his plugins or against the live Anthropic API; `NOTES.md` lists what to check there, and each phase below says what is unverified.

**Phase 10: the new app is the default** (Robin's call, 2026-11-30). `masterbench ui` opens
the app built in slices 10a to 10e, with the controls that were missing from the old one
added. The old Gradio UI is still in the tree, reachable as `masterbench ui --classic`, as
a fallback until the new app has been used on the Mac; deleting it and dropping Gradio and
Plotly is the last step of 10f. Nothing in the new app has been heard, or seen in Safari.
See section 7.

**Broad scan (2026-12-01):** a whole-codebase audit found 64 issues, none critical, twelve
high. All nine batches are done (what leaves the machine, runs that would not open, app
flows, the index, the vocal engine, stems and versions, mastering and analysis, the player
and the interfaces, and the tests behind the invariants). What is left needs a decision or
a measurement and is listed in `NOTES.md` under "Broad scan". Read that before building on
any screen.

**Changes made to this plan after the Phase 0 spike** (details in `NOTES.md`; each is also
edited in place below and marked *[P0]*):
- MCP SDK 2.x: `FastMCP` is now `MCPServer`; tools need typed returns for structured output.
- Matchering does not dither its 16-bit output, so we write that file ourselves.
- Pedalboard's `Limiter` is neither a hard ceiling nor true-peak aware, so the final limiter
  needs our own true-peak stage.
- 808 pitch uses pYIN plus a per-note spectral-peak refinement (raw pYIN made octave errors).
- Tempo detection needs a half/double-time rule.
- The `references` table is named `reference_tracks`; migrations live inside the package.
- Python is pinned to 3.12 and everything fits in one uv environment.

**Decisions made in Phase 1** (marked *[P1]* below):
- The final limiter is our own lookahead true-peak limiter (`master/limiter.py`), with a
  static trim that makes the ceiling a guarantee.
- Every master runs Matchering with its limiter off, then gain to the loudness target, then
  our limiter. A loudness needing more than 6 dB of limiting is not chased, with a target
  or, with `--match-loudness`, without one.
- Index writes live in `index.py`; `db.py` only connects and migrates.
- Loudness-matched playback is done with gain nodes in the player, so no `preview_lm.wav`
  is written.

**Decisions made in Phase 2** (marked *[P2]* below):
- Spectra and stereo figures come from one set of Welch auto/cross spectra per file. Band
  levels are stored relative to integrated loudness, so any two files compare at equal
  loudness by subtraction.
- The player is a Gradio 6 `gr.HTML` component with `js_on_load`; blind-test results go back
  through its `server_functions`. All sources play at once and switching is a 15 ms gain
  crossfade. *[P10]* That is the old UI's player; the new app's is a TypeScript module
  with the same behaviour (`web/src/player/`).
- Platform normalization is reported as numbers and messages, not rendered as audio.
- Blind tests are JSON files under `projects/<slug>/blind_tests/`, indexed like runs.
- Timestamps carry milliseconds so runs made in the same second keep their order.

**Decisions made in Phase 3** (marked *[P3]* below):
- Presets are TOML with `[[module]]` tables. Built-in modules are validated against fixed
  ranges; a `plugin` module stores the bundle path, its parameters and its opaque state.
- Order in a master: pre-chain, Matchering, post-chain, loudness and true-peak limiter. The
  final limiter always runs, so a chain's own limiter is optional.
- The UI edits presets as TOML text and can append a scanned plugin with its current
  parameters. Per-parameter sliders are not built.

**Decisions made in Phase 4** (marked *[P4]* below):
- A stem set is a folder of equal-length float WAVs at the mix's sample rate and level, plus
  `stems.json`, whether it came from a model or from Logic. Everything downstream treats
  the two the same, apart from an artifact warning on separated sets.
- audio-separator is wrapped: it rescales loud stems and always returns 44.1 kHz, so the
  input is staged at -6 dBFS and the stems are scaled, resampled and trimmed back.
- Model weights live in the local state folder, never in the (possibly synced) data root.
- Stem balance is measured in LUFS: vocal against the rest, drums and bass against the mix.

**Decisions made in Phase 5** (marked *[P5]* below):
- A batch masters each track as an ordinary run and writes `batches/<id>/batch.json` with
  the consistency report. Consistency is measured against the set's median.
- AI notes use the Messages API with structured output (`output_config.format`), effort
  `medium`, adaptive thinking left on, and the API's server-side refusal fallback on
  Sonnet. Notes are stored per run (`notes.json`, `notes.md`) and indexed for spend.
- The request carries measurements and labels only: no audio, paths or hashes.
- The repo carries Robin's cycle workflow commands in `.claude/commands/` (copied from
  `claude-workflow-tools` v1.56.0). They need a "Cycle Workflow Config" in a `CLAUDE.md`,
  which `/setup-cycle` produces. It was written on 2026-11-30, part-way through Phase 10;
  the new app is now complete and the default, so re-run `/setup-cycle` once Gradio is
  removed.
- *[P10]* `main` holds finished work from 2026-11-30 and changes reach it by pull request.
  `.github/workflows/ci.yml` runs lint, types and both test suites on Linux for each one,
  the browser checks since 2026-12-07 (`scripts/run_checks.sh`), and the Python suite on a
  macOS runner (asked for once more when GitHub cancels it unrun, `retry-macos.yml`); Safari and Robin's own Mac are outside it (`NOTES.md`, "Branches and CI"). `SYSTEMS_MAP.md` (2026-11-30) maps the
  architecture and is the summary to paste into audit sessions.

**Decisions made in Phase 6** (marked *[P6]* below):
- Mixes get the full analysis (key, tempo, sections, detectors, low end); references get
  key, tempo and sections; a master is measured over its mix's sections.
- Sections are found by comparing eight bars before a point with eight bars after it, in
  level and in timbre, so a loop's internal movement does not split a section. Section
  kinds are guesses; sections with the same sound are grouped and the loudest group is the
  hook. Hand-set sections and key are stored per track (`overrides.json`) and win.
- When a genre has a target curve, the curve judges tonal balance in every run of that
  genre and the single reference's deltas are recorded without flags.
- Curve match is one linear-phase FIR (±4 dB, about a third of an octave of smoothing),
  refined over a few passes; the EQ is stored in `run.json`.
- Sibilance and vocal consistency run on vocal stems only. On a full mix every hi-hat reads
  as sibilance, so the spec's full-mix fallback was dropped.
- Flags can carry a start and end time; the player shows them, and sections, as jump buttons.

**Decisions made in Phase 7** (marked *[P7]* below):
- Locked processing for a Matchering master is a least-squares fit of a mid/side FIR pair
  from the mix to the master (8192 taps), not a smoothed spectrum ratio: the ratio reached
  only about -19 dB on the fixture, the fit about -35 dB. Curve-match masters whose chains
  are purely linear (filters, shelves, peaks, gain) are reproduced exactly from the stored
  EQ and gain; a chain with saturation, compression or a plugin falls back to the fit.
- The "set error" for instrumental + a cappella against the master before limiting is
  -25 dB (good); between -25 and -15 dB the versions are written with a warning; above
  -15 dB with a problem flag. Versions live in `projects/<track>/versions/<run-id>/` and
  are not runs: they are not indexed and do not appear in the player.
- A habit is a band at least 1.5 dB the same side of its yardstick, or a flag, on at least
  3 and at least 60% of the last 8 tracks. Confidence is the lower end of the 95% Wilson
  interval on that share, so 3 of 3 scores 0.44 and 8 of 8 scores 0.68.
- The trend summary sends the last 12 tracks' numbers and the detected habits, uses its own
  versioned prompt, and shares the notes' monthly cap and spend log.
- Listening sessions are files (`sessions/<id>.json`), one per time the UI is opened. The
  break reminder is a UI banner plus a notification; calibration is per session.
- MCP: read-only unless `mcp_allow_writes = true`. Read-only `analyze_file` measures
  without storing. Files must be under the data root or `mcp_allowed_dirs`. `pitch_report`
  waits for Phase 8.

**Decisions made in Phase 8** (marked *[P8]* below):
- Pitch is tracked with WORLD's Harvest and StoneMask on a 5 ms grid. A note is the stable
  stretch of a voiced run; the slide into or out of it belongs to no note. A note's centre
  is the average of its sustained pitch, which is half-way between the pitch curve's upper
  and lower envelope over about 0.35 s, so vibrato does not move it.
- The correction is planned per frame and then rendered. Humanize at 100% moves a note as a
  whole (vibrato, drift and slides are kept); at 0% every frame goes to its target. Retune
  speed is the time taken to cover 90% of the way. Slides are shifted along with their
  notes, or, as humanize goes to 0, snapped to scale notes (one step per slide with note
  hold, a step per scale note without).
- **Natural's amount is 90%, not the plan's 70 to 85%.** The acceptance criterion (30 cents
  down to within 5) needs at least 83% before any measurement error; 90% leaves about 3.
- Both engines get the same plan. Only corrected voiced stretches are replaced (with 20 ms
  of room and an 8 ms crossfade in the consonant or silence around them); everything else
  in the output is the input sample for sample. Each replaced stretch is brought back to
  the original's level, since WORLD came out about 1 dB louder.
- Rubber Band is driven through its command line with a pitch map, not through
  pyrubberband, which writes 16-bit temporary files. The command line applies the map
  about 3,860 samples early (at 44.1 kHz); the offset is measured once per run on a test
  tone and the map delayed by it.
- Provisional engine defaults, until Robin's blind test: Rubber Band for Natural and Tight
  (it changes the tone less), WORLD for Hard-tune (it follows a frame-by-frame target more
  exactly, and is the only one that can shift formants).
- A vocal lives in `projects/<track>/vocal/<vocal-hash>/` with its report, edits and tuned
  versions. Tuned versions are files, not runs. Pitch reports are indexed
  (`vocal_reports`) and feed the Progress tab and a sharp/flat habit.
- Tuning a vocal that was separated from a mix also writes the mix with that vocal swapped
  for the tuned one, labelled preview quality.

**Added after Phase 9, at Robin's request: automatic reference choice** (marked *[auto]* below):
- A genre is a bank of references. `--ref auto` (or `genre/auto`) picks the one closest to
  the mix, by the same measure as `ref suggest`: tempo (half and double time alike), major
  or minor, balance in seven bands, crest factor and stereo width; loudness is left out.
- `default_reference = "auto"` in `settings.toml` makes that the behaviour whenever no
  reference is named: mastering, analysis (the comparison reference), the watch folder,
  batch (each track picks its own) and the vocal mix. The shipped default stays
  `"default"`, the genre's default reference.
- References badged poor are passed over while a sound one exists. A named reference
  always wins over the setting. The pick, its similarity, the reason and the runners-up are
  stored in `run.json` under `reference_choice` and shown in the run summary.
- In curve mode the closest reference is only the one the result is compared with.
- `auto` and `default` cannot be used as reference file names.
- For styles that should not share a target curve, use separate genres (`boom-bap`,
  `trap`): a curve is built per genre, from all of its references.

**Decisions made in Phase 9** (marked *[P9]* below):
- The de-esser, the rider and the dip in the beat are our own DSP (`vocal/dynamics.py`),
  each a gain over time applied without delay. Compression, EQ, saturation, reverb and
  delay are Pedalboard's.
- The de-esser's threshold is relative: how far under the vocal's own body level
  (200 Hz to 4 kHz) the 5 to 10 kHz band may sit. Only that band is turned down.
- The vocal is brought to -20 LUFS before the chain, so compressor thresholds in a preset
  mean the same thing whatever level the file was bounced at.
- The rider is three layers: a fader (one gain that puts the vocal on target over the
  song), a slow rider (3 s windows, capped), and a trim per section. The cap applies to
  the rider and trim, around the fader.
- "Vocal-to-instrumental" is integrated loudness of the vocal minus that of the
  instrumental, in LU. Targets without a reference are per-genre defaults made up for this
  project (hip-hop -2, house and electronic -6, otherwise -3).
- Sections and tempo come from a rough sum of the processed vocal and the beat, so the
  rider and the tempo-synced delay do not depend on an earlier analysis.
- Robin has the Soundtoys bundle, which has no de-esser or conventional compressor, so
  the chain's own are used. His plugins go in as a chain preset named by `insert` in a
  vocal chain file, run after saturation. Untested with real plugins.
- The mix is written to `projects/<track>/vocal_mix/<id>/` with the processed vocal and
  instrumental beside it, then mastered as an ordinary run whose `run.json` carries every
  setting and result under `made_from`. With no reference or curve for the genre the mix is
  analyzed, not mastered, and says so.
- AI notes for such a run get the vocal mix's numbers too (prompt version 3).

---

## 1. Context

- **User:** Robin, a self-taught producer (hip-hop, plus growing electronic/house work). He uses **Logic Pro on a MacBook Pro** and bounces his own mixes. He masters his own tracks with no formal training. He wants better masters **and** to learn where his mixes fall short, including his habits across many songs.
- **Releases** go to streaming (Spotify etc.), so loudness normalization matters: target around **−14 LUFS integrated, ≤ −1.0 dBTP true peak**, with presets for louder genre targets.
- **Runs only on his own machine:** no cloud processing, unreleased audio never leaves the Mac. The one exception is the opt-in AI features, which send **numbers only, never audio**, to the Anthropic API.
- **Budget:** free or nearly free. The only paid piece is Claude API calls (a few cents per run).
- **Robin is technical** (TypeScript, Python, AWS, Postgres, Anthropic API, MCP servers). Keep the code clean and conventional; no hand-holding comments.

## 2. Goals and non-goals

**Goals**
1. Reference-based mastering with Matchering, wrapped in a convenient local web UI.
2. A **genre reference library** with quality checks, automatic reference suggestions, and **genre target curves** built from several references.
3. **Fair comparisons**: loudness-matched, synced, optionally blind A/B/C playback, plus **streaming previews** and **speaker simulation**.
4. **Objective analysis**: loudness, true peak, dynamics, stereo, **frequency balance vs. the reference or target curve**, analysis **by song section**, **problem detectors**, and **hip-hop low-end tools** (808 tuning, kick/808 clash).
5. A **custom processing chain** (Pedalboard): built-in EQ/compression/limiting plus his own VST3/AU plugins, saved as presets.
6. **Stem tools**: separate a stereo bounce into stems for diagnosis and light rebalancing, and accept real stems exported from Logic (the better path when available).
7. **Batch/EP mode**, plus a consistency report.
8. **AI mix notes**: send the metrics to Claude and get back prioritized, actionable feedback.
9. A **progress tracker** across songs that finds his recurring habits.
10. **Workflow integration**: a CLI, a Finder Quick Action, a **watch folder** for Logic bounces, and an **MCP server** so Claude Code or the Claude app can drive the engine.
11. **Release extras**: instrumental and a cappella versions, plus listening-level calibration and break reminders.
12. **Vocal tuning**: key-aware pitch analysis and correction for vocal stems, with natural correction (default) and a hard-tune effect, and simpler to use than typical graphical tuners.
13. **Vocal mix assistant**: dry vocal + instrumental → processed, balanced vocal mix → mastered track.

**Non-goals (for now)**
- Fully automatic mixing from multitracks (the open-source options are research-grade).
- A native SwiftUI app or multi-user support. (Possible later: put the Gradio app behind Tailscale for phone access.)
- Automatic clean/radio edits (censoring needs edits in the Logic session).
- Distributing the app. Matchering is GPLv3; this is personal use only.

## 3. Stack (verify current versions and APIs before coding)

Working versions are recorded in `NOTES.md` and pinned in `uv.lock`.

| Concern | Choice | Notes |
|---|---|---|
| Python | **3.12** via **uv** *[P0]* | Pinned in `.python-version`. All dependencies resolve in one environment. |
| Reference mastering | **matchering** | `mg.process(target, reference, results=[...])`, `Result(file, subtype, use_limiter=, normalize=)`. *[P0]* The 16-bit path does not dither, and the no-limiter path exceeds 0 dBFS, so write it as float. |
| DSP chain and plugin hosting | **pedalboard** (Spotify) | Built-in EQ/comp/limiter/filters, `load_plugin()` for VST3/AU, `pedalboard.io.AudioFile`. Also used for the speaker simulation curves. *[P0]* `Limiter` is not a ceiling and not true-peak aware. |
| Loudness | **pyloudnorm** | Integrated LUFS. Implement true peak (4× oversample via `scipy.signal.resample_poly`), short-term/momentary max, and LRA yourself. Cross-check against `ffmpeg -af ebur128=peak=true`. *[P0]* Both agree with ffmpeg on the fixtures (0.06 LU, 0.10 dB). |
| Spectral, tempo, key | numpy/scipy + **librosa** | Welch PSD with 1/6-octave smoothing; chroma-based key estimation (Krumhansl-Schmuckler profiles); tempo/beat tracking; structural segmentation. Optionally compare key accuracy against **essentia** if it installs cleanly on macOS. *[P0]* `beat_track` reported half time on the fixture loop; add a half/double-time rule. |
| Pitch tracking | **pYIN** (librosa) to start; evaluate **torchcrepe** (or another maintained CREPE port) for vocals | Used for 808 pitch detection and vocal tuning. *[P0]* For 808s, refine each note with a spectral peak (see 5.17). |
| Pitch shifting | **pyworld** (WORLD vocoder) and/or **pyrubberband** + `brew install rubberband` (R3 engine, formant preservation) | Benchmark both on vocals; formant preservation is required. *[P0]* pyworld needs `setuptools<81` and pads its output; Rubber Band R3 is `rbargs={"--fine": "", "--formant": ""}`. |
| Stem separation | **audio-separator** (`audio-separator[cpu]` on Apple Silicon; CoreML accel via onnxruntime) | Wraps the UVR models (MDX-Net, VR, Demucs, MDXC/Roformer). Benchmark a Roformer vocal model vs `htdemucs_ft`. The original facebookresearch/demucs repo is archived; the maintained fork is adefossez/demucs. Optional Apple-native alternative: `mlx-audio-separator`. *[P0]* Needs `audioread` declared explicitly. |
| Codec previews | **ffmpeg** (Homebrew) | Ogg Vorbis (Spotify-like), AAC 256 (Apple-like), Opus. Check which encoders the Homebrew build includes; prefer `aac_at` when present. *[P10]* Checked on a macOS runner: Homebrew's `ffmpeg` has `aac_at` and `libopus` but no `libvorbis`; `ffmpeg-full` has all three, so the setup installs that one. |
| Database | **SQLite** (stdlib `sqlite3`) with numbered SQL migration files | An index of projects, runs, analyses and blind tests. The JSON run manifests stay the source of truth; the index fills itself from them when new, keeps level with the run folders on every open, and `masterbench reindex` rebuilds it whole. |
| Watch folder | **watchdog** | FSEvents backend on macOS. |
| MCP server | Official **MCP Python SDK** 2.x (`MCPServer`, formerly FastMCP) *[P0]* | stdio transport, for Claude Code and the Claude desktop app. Typed tool returns give structured output. |
| UI | **FastAPI** + uvicorn serving a **React** front end (Vite, TypeScript) *[P10]* | Bind to `127.0.0.1` only; requests naming another host or origin are refused. Web Audio player, SVG charts, bundled fonts, no request off the machine. Node builds the front end. The first UI, **Gradio** (Blocks) with a custom `gr.HTML` player and pitch editor, is kept behind `masterbench ui --classic` until the new app has run on the Mac, then removed. |
| CLI | **Typer** | `masterbench master|analyze|batch|separate|tune|versions|reindex|watch|mcp|ui`. |
| AI notes | **anthropic** SDK | Key from `ANTHROPIC_API_KEY` or macOS Keychain. Default model `claude-sonnet-5-5`; let the user switch to `claude-haiku-5-5` for cheaper runs. |
| Notifications | `osascript` (display notification) or `pync` | For the watch folder, Quick Action, batch completion and break reminders. |
| Plots | SVG drawn by the front end *[P10]* | Spectrum overlays, band deltas, loudness-over-time, trends, pitch curves. Plotly serves the old UI only and goes when it does. |
| System deps | Homebrew: `ffmpeg-full` (linked; plain `ffmpeg` lacks the Vorbis encoder) *[P10]*, `libsndfile`, `rubberband`, `node` *[P10]*; Xcode Command Line Tools | *[P0]* `pyworld` and `diffq` compile from source on macOS arm64. |
| Quality | ruff, pyright (basic), pytest | |

## 4. Architecture

Keep the **engine** (pure Python, no UI imports) separate from the **interfaces** (the app, which is an HTTP API and a browser front end; CLI, Quick Action, watch folder, MCP; and the old Gradio UI until it is removed). Every interface calls the same engine functions.

*[P0]* The repo root is the project root. Files that exist today are marked ✓.

```
pyproject.toml           ✓
uv.lock                  ✓
scripts/verify_stack.py  ✓ Phase 0 verification spike
scripts/check_player.js  ✓ [P2] browser check of the old UI's player (needs `ui --classic` running)
scripts/check_vocal.js   ✓ [P8] browser check of the old UI's Vocal tab, pitch editor and Vocal Mix
scripts/check_app.js, check_master.js, check_screens.js, check_vocal_stems.js, check_rest.js
                         ✓ [P10] browser checks of the new app, one group of screens each
scripts/run_checks.sh    ✓ runs those five, each against an app of its own on generated audio; CI runs it
web/                     ✓ [P10] the app's front end: Vite, React, TypeScript (shell, player,
                         one screen per section, unit tests)
src/masterbench/
  migrations/            ✓ 001_init.sql, 002_..., applied in order (packaged)
  config.py            ✓ paths, defaults, targets; loads ~/MasterBench/settings.toml
  db.py                ✓ SQLite connection and migrations
  index.py             ✓ [P1] writes runs/analyses/references to the DB; reindex; queries
  fixtures.py          ✓ synthetic test audio with ground truth
  cli.py               ✓ version, init, fixtures, master, analyze, reindex, watch, ui, ref
  audio_io.py          ✓ load (ffmpeg fallback), info, save with TPDF dither, hashing
  validate.py          ✓ pre-flight checks on input mixes (5.1)
  summary.py           ✓ [P1] text/Markdown run summaries for CLI, UI, notifications
  notify.py            ✓ [P1] macOS notifications (terminal-notifier or osascript)
  analysis/
    flags.py           ✓ [P1] Flag dataclass
    loudness.py        ✓ LUFS (I/S/M), true peak, LRA, PLR/crest, short-term curve
    spectrum.py        ✓ smoothed spectrum, band energies, deltas vs reference
                       # still to add: deltas vs target curve (Phase 6)
    stereo.py          ✓ correlation (overall, per band), side/mid, low-end mono check
    compare.py         ✓ [P2] band and stereo flags in plain language
    musical.py         ✓ key with confidence, tempo with half/double folding, beat phase
    sections.py        ✓ section detection, hand-set sections, per-section measures (5.15)
    detectors.py       ✓ sibilance, resonances, harsh moments, vocal consistency, phase (5.16)
    lowend.py          ✓ 808 pitch vs key, harmonics for small speakers, kick/808 clash (5.17)
    report.py          ✓ AnalysisReport: loudness, spectrum, bands, stereo, deltas, flags
  master/
    matchering_engine.py  ✓ wrapper around mg.process with our options
    limiter.py         ✓ [P1] lookahead true-peak limiter and loudness targeting
    curve_match.py     ✓ matching EQ toward a target curve, deterministic, linear phase (5.14)
    chain.py           ✓ built-in modules, VST3/AU hosting, plugin scan, state capture
    presets.py         ✓ load/save chain presets (TOML); packaged starters in presets/
    pipeline.py        ✓ validate -> pre-chain -> Matchering -> post-chain -> limit ->
                       #   export -> analyze -> index. Still to add: curve match (Phase 6)
  preview/
    streaming.py       ✓ codec round trips, post-encode peaks, platform gains (5.11)
    speakers.py        ✓ phone/earbuds/car/laptop/club/mono simulation (5.12); profiles in speakers/
  references/
    library.py         ✓ reference CRUD; caches each reference's analysis
    quality.py         ✓ lossy rips, clipped, brickwalled, mono and short references (5.13)
    suggest.py         ✓ suggests the best-matching references for a mix (5.13)
    target_curve.py    ✓ genre target curves from several references (5.14)
  stems/
    separate.py        ✓ audio-separator wrapper, cache per input hash and model, Logic import
    rebalance.py       ✓ per-stem gain (±6 dB) and chain, re-sum, headroom trim
    stem_analysis.py   ✓ vocal-to-beat, drums and bass vs mix, comparison with a reference
    workflow.py        ✓ [P4] separate / import / diagnose / rebalance-and-master
  vocal/
    scales.py          ✓ [P8] scales, note names, key from sung notes
    pitch_track.py     ✓ f0 tracking, note segmentation
    tuning.py          ✓ the correction plan: amount, humanize, retune speed, note edits (5.23)
    engines.py         ✓ [P8] rendering with WORLD or Rubber Band, spliced into the original
    pitch_report.py    ✓ cents-off per note, out-of-key notes, read-only report
    presets.py         ✓ [P8] tuning presets as TOML
    presets/           ✓ natural.toml, tight.toml, hard-tune.toml
    workflow.py        ✓ [P8] storage, full-mix path, outside versions, engine benchmark
    dynamics.py        ✓ [P9] de-esser, vocal rider, dip and duck in the beat
    mix_assistant.py   ✓ vocal chain, sends, ad-libs, sum, master, feedback (5.24)
    chains/            ✓ [P9] gentle.toml, modern-rap.toml, aggressive.toml
  release/
    versions.py        ✓ instrumental / a cappella with locked processing (5.20)
  progress.py          ✓ per-track points, recurring flags, blind-test history, habits, changes since the last bounce
  blind.py             ✓ [P2] blind-test records (JSON, source of truth)
  monitoring.py        ✓ calibration noise, sessions, break reminders, fresh-ears queue (5.21)
  projects.py          ✓ project and run storage, run manifests, per-track overrides
  track.py             ✓ [P6] hand-set key and sections, low-end report with stems
  batch.py             ✓ EP mode and consistency report
  watch.py             ✓ watch folder: debounce, analyze, optional auto-master, notify
  mcp_server.py        ✓ MCP tools over the engine (5.22); pitch_report comes in Phase 8
  notes/
    mix_notes.py       ✓ payload, estimate and cap, API call, cache, render
    prompt.md          ✓ versioned prompt template
    trends.py          ✓ [P7] progress summary: payload, API call, cache
    trends_prompt.md   ✓ versioned prompt for the progress summary
  errors.py            ✓ [P10] the errors the engine raises on purpose, shared by CLI and API
  doctor.py            ✓ [R1] the install check: each piece tried for real, shared by CLI and API
  survey.py            ✓ [R7] a folder of songs measured against the thresholds; nothing stored
  views.py             ✓ [P10] runs and analyses as plain data, for the MCP server and the API
  api/                 ✓ [P10] the app's server: FastAPI app and local-only guard, job runner
                       #       with progress events, audio route, uploads, front-end build,
                       #       one routes module per screen
  ui/                  # the old UI, behind `masterbench ui --classic`; removed at the end of 10f
    app.py             ✓ Gradio Blocks app: every tab in section 6 (Vocal Mix comes in Phase 9)
    vocal_tab.py       ✓ [P8] the Vocal tab: Tune and, from Phase 9, Vocal Mix
    player.py          ✓ [P2] player component, sources per run, blind-test saving
    charts.py          ✓ [P2] Plotly figures
    ab_player.js       ✓ synced, gain-matched A/B/C player (Web Audio)
    pitch_editor.js    ✓ note-level pitch view and editor
quick_action/          ✓ Automator script + install instructions (untried on macOS)
launchd/               # optional LaunchAgent plist for the watch folder
tests/                 ✓ fixtures are generated per test session, never Robin's music
```

### Data layout (outside the repo)

The root is `$MASTERBENCH_HOME` when set, else the folder saved by `masterbench init --home PATH` (or `--icloud`), else `~/MasterBench`. When the root is in a synced folder (iCloud Drive, Dropbox, OneDrive, Google Drive, Documents or Desktop where iCloud Drive exists, or a link into one), `masterbench.db` lives in the local state folder instead.

```
~/MasterBench/
  settings.toml
  masterbench.db               # SQLite index (rebuildable)
  Inbox/<genre>/               # default watch folder (genre inferred from subfolder)
  references/<genre>/<file> + <file>.analysis.json  (cached analysis, notes)
  references/defaults.json     # default reference per genre
  references/<genre>/.stems/   # separated stems of references (cached)
  target_curves/<genre>.json
  presets/chains/<name>.toml
  presets/speakers/<name>.toml # your own speaker profiles; same names override packaged ones
  batches/<id>/batch.json      # runs in the set, failures, consistency report
  trends/<stamp>-<hash>.json   # one AI trend summary each
  spend/<id>.json              # one paid AI request each, never rewritten; the monthly
                               # cap is counted from these
  sessions/<id>.json           # listening sessions; fresh_ears.json is the queue
  calibration/                 # the calibration noise, written on first use
  uploads/<id>/                # [P10] a file dropped on the app, staged for its job and
                               # removed when the job ends; never the kept copy
  projects/<track-slug>/
    track.json                 # slug, title, genre; source of truth for the tracks table
    overrides.json             # hand-set key and section markers (with a loudness envelope)
    blind_tests/<id>.json      # one finished blind test each
    input/<original bounce>    # same name + different content gets a hash suffix
    stems/<model>-<hash> or logic-<hash>/     <stem>.wav, stems.json, diagnosis.json,
                                              rebalanced-<settings hash>.wav
    runs/<timestamp>-<short-id>/
      run.json        # all settings: reference/curve, chain preset, targets, lib versions
      master_24.wav   master_16.wav
      previews/       # codec round trips + streaming.json (cached, deletable);
                      # speaker_<profile>.wav + speakers.json
      analysis.json   notes.json + notes.md (if generated)
    versions/<run-id>/instrumental_24.wav, acapella_24.wav
    vocal/<vocal-hash>/vocal.json, pitch.json, edits.json, tuned_<settings-hash>.wav + .json,
                      # preview_<settings-hash>.wav (full-mix path), external/, benchmark.json
    vocal_mix/<id>/vocal-mix-<id>.wav, lead_vocal.wav, instrumental.wav, adlibs.wav,
                      # vocal_mix.json
```
Make every run reproducible from `run.json`. Never overwrite the input file.

### Database schema (initial; extend through migrations)

Implemented in `src/masterbench/migrations/` (001 init; 002 adds content hashes and reference names).

- `tracks` (id, slug, title, genre, created_at)
- `runs` (id = run folder name, track_id, kind [master|analysis_only|batch|version|tune], settings_json, path, created_at, lib_versions_json)
- `analyses` (id, run_id or source_path, role [mix|master|reference|stem], lufs_i, lufs_s_max, lufs_m_max, true_peak_dbtp, lra, plr, crest_db, correlation, low_mono_corr, key, key_confidence, tempo_bpm, …)
- `band_deltas` (analysis_id, band, delta_db, vs [reference|target_curve], section [full|hook|verse|drop|…])
- `flags` (analysis_id, code, severity [info|warn|problem], message, value)
- `blind_tests` (id, track_id, candidates_json, ranking_json, revealed_json, created_at)
- `notes` (id, run_id, model, cost_usd, payload_hash, body_json)
- `reference_tracks` (id, genre, path, quality_json, features_json) *[P0: `references` is an SQL keyword]*
- `sessions` (id, started_at, calibrated bool, minutes)

## 5. Feature specs

### 5.1 Input validation (runs on every upload)
- Accept WAV/AIFF (preferred) and FLAC. Allow MP3/AAC **as references only**; if an MP3 is used as the *target*, show a warning that explains why (lossy artifacts get exaggerated by mastering, and the file gets encoded again on streaming).
- Report sample rate, bit depth, duration, channels, and peak/true peak.
- Warn when the mix looks already mastered or limited: integrated loudness above about −12 LUFS, true peak near 0 dBFS, or very low crest factor. Suggest "bounce from Logic with the master bus bypassed."
- Warn on clipping (runs of consecutive full-scale samples), DC offset, or large silence at the head or tail.

### 5.2 Mastering pipeline
1. Optional **pre-chain** (Pedalboard preset).
2. **Matchering** against the chosen reference, **or** **curve match** toward a genre target curve (5.14). When a post-chain limiter is enabled, run Matchering with its limiter **off** so audio isn't limited twice. *[P0]* That output exceeds 0 dBFS, so keep it in float until the limiter.
3. Optional **post-chain**: tone or saturation, then a final limiter with a true-peak ceiling (default −1.0 dBTP). *[P1]* The final limiter is `master/limiter.py`: linked-channel gain from the 4×-oversampled peak, held over a 5 ms lookahead, released at 40 dB/s, smoothed, then a static trim so the ceiling always holds (tested). `finalize()` sets make-up gain for the loudness target and re-runs the limiter until it lands within 0.05 LU, backing off when that would need more than 6 dB of reduction; with no target it only limits, and backs off the same way. Pedalboard's `Limiter` is not used for the ceiling.
4. Export 24-bit WAV (main) and 16-bit dithered WAV. *[P0]* Matchering's 16-bit path does not dither; write the 16-bit file ourselves with TPDF dither.
5. Analyze the output, write `analysis.json`, and index it in SQLite.
6. Run jobs in a background worker and show the progress of each stage.

### 5.3 Reference library
- Genre folders (hip-hop, house, electronic, plus custom genres), with optional notes on each reference.
- Cache each reference's analysis, quality check (5.13) and features on add.
- Pickers are dropdowns grouped by genre, with a default reference per genre and a **"Suggested"** section at the top (5.13). *[auto]* The picker also offers "Closest to this mix (picked automatically)", which is selected by default when `default_reference = "auto"`.

### 5.4 Analysis (core)
- **Loudness:** integrated LUFS, short-term max, momentary max, LRA, true peak, PLR.
- **Dynamics:** crest factor, and a loudness-over-time plot.
- **Stereo:** correlation (overall and per band), side/mid ratio, and a **low-end mono check** (<120 Hz).
- **Musical:** key (with a confidence score), tempo, beat grid. *[P0]* Resolve half/double-time tempo with a genre prior or onset density.
- **Frequency balance:** compare against the reference **or** the genre target curve, at **equal integrated loudness**, smoothed to 1/6 octave. Report dB deltas in named bands (defined in `config.BANDS`):
  - Sub 20–60 Hz
  - Bass 60–250 Hz
  - Low-mids 250–500 Hz
  - Mids 500 Hz–2 kHz
  - Upper-mids 2–6 kHz
  - Presence 6–10 kHz
  - Air 10–20 kHz
- **Plain-language flags**, with thresholds in config.

### 5.5 A/B/C player (the centerpiece)
- Load any combination: input mix, masters from several runs, the reference, stem solos, streaming previews (5.11) and speaker sims (5.12).
- **Loudness-matched playback by default** (preview gain only, never applied to exports), with a toggle to hear the real levels.
- **Synced position**, keyboard shortcuts 1–4, space to play/pause, loop regions, and **jump-to-section** buttons (5.15).
- **Blind mode:** shuffle the labels, rank them, reveal, and save to `blind_tests`.
- Implement as a custom `gr.HTML` component with a Web Audio JS player (shared clock, per-source gain nodes). *[P10]* In the new app this is `web/src/player/`: the same engine in TypeScript, on the Master and Compare screens.

### 5.6 Custom chains (Pedalboard)
- Built-in modules: high-pass, shelves, peak EQ, compressor, gain, saturation, limiter. *[P3]* Saturation is our own level-compensated tanh with a dry/wet mix; the limiter module is the true-peak limiter from 5.2.
- **Third-party plugins:** scan the standard AU/VST3 folders, load them with `load_plugin`, expose parameters as UI controls, and save plugin state in presets. *[P3]* Done for VST3 on Linux: parameters are listed with ranges and units (`masterbench plugins --params`), captured into the preset with `raw_state`, and restored on load. Mono-only plugins run once per channel. A plugin that returns NaN stops the chain with an error. Controls in the UI are TOML text, not sliders.
- **Risk:** `show_editor()` needs the main thread. Ship parameter sliders first; a native editor is a stretch goal (side process).
- Presets are TOML files, used as the pre-chain or post-chain.

### 5.7 Stems
- **Separate** into 4 stems (vocals/drums/bass/other) or 2 (vocals/instrumental), with a selectable model. Cache by input hash and model. *[P4]* Models: `mdx-2` (default, small), `roformer-2`, `demucs-4`, `demucs-4-fast`.
- **Diagnose** stem balance against the reference's stems (vocal-to-instrumental, drums-to-total, bass-to-total).
- **Rebalance:** per-stem gain (±6 dB) and simple EQ, re-summed with headroom management, then sent to mastering. Warn clearly about separation artifacts.
- **Real stems:** import a folder of Logic-exported stems. Prefer this path whenever stems exist; it also powers alternate versions (5.20) and vocal tuning (5.23).

### 5.8 Batch / EP mode
- Several tracks, one reference or curve (or one per track), and one chain preset.
- **Consistency report:** LUFS spread, true peaks, band deltas between tracks, section loudness (hook vs hook), with outliers flagged.

### 5.9 AI mix notes (opt-in, numbers only)
- Input: the `AnalysisReport`s (mix, master, reference/curve), band deltas (full and by section), detector flags, low-end findings, stem diagnostics, genre, and Robin's optional free-text intent.
- **Never upload audio.** Show the exact payload in a "what gets sent" panel.
- Output as structured JSON, then rendered: top 3–5 issues ranked by impact, each with *what / evidence / fix in the mix (Logic-specific where reasonable) / fix in the master*, plus "what's already good."
- Cache by payload hash, show the estimated cost, apply a monthly spend cap, and keep the prompt versioned. Tell the model not to invent measurements.
- *[P5]* Implemented in `notes/mix_notes.py`; `masterbench notes RUN_ID --payload` prints exactly what would be sent. Without `--payload` it shows the cost and asks before sending (since 2026-12-03). The key comes from `ANTHROPIC_API_KEY`, else the Keychain item `masterbench-anthropic`. Never run against the live API yet.

### 5.10 CLI and Finder Quick Action
- `masterbench master path/to/bounce.wav --ref hiphop/default --preset streaming-safe` writes a run and prints a summary.
- `masterbench ui` launches Gradio and opens the browser. *[P10]* It now builds the front end when stale and opens the new app; `--classic` opens Gradio.
- Quick Action: right-click a WAV, choose "Master with MasterBench", and get a macOS notification when done.

### 5.11 Streaming preview
- **Codec preview:** encode the master as Ogg Vorbis ~320 kbps (Spotify-like), AAC 256 (Apple-like) and Opus. Decode back and add each to the A/B player.
- **Peaks after encoding:** measure the true peak of each decoded file. Flag when encoding pushes peaks above −1 dBTP (or to clipping), and suggest a lower ceiling (e.g. −1.5 or −2 dBTP) for loud masters.
- **Platform normalization:** simulate Spotify's Loud (−11 LUFS), Normal (−14) and Quiet (−19) settings, plus a generic −14 profile for other platforms. Show how much gain each platform would apply ("Spotify will turn this down 4.2 dB"). *[P4]* Checked against Spotify's "Loudness normalization" support article on 2026-11-24: louder masters are turned down to −14; quieter ones are turned up only while 1 dB of peak headroom remains (their example: −20 LUFS with a −5 dBFS true peak plays at −16); Loud (−11) applies the full gain with a limiter (−1 dB, 5 ms attack, 100 ms decay); Normal is −14 and Quiet −19; albums played in order get one gain for the whole album (not modelled yet; relevant to Phase 5); the web player and third-party devices do not normalize. Their mastering tips: −14 LUFS integrated and under −1 dBTP, or under −2 dBTP when louder than −14. A master louder than −14 with a peak above −2 dBTP now gets a `loud_for_spotify` flag.
- Cache the renders under `runs/<id>/previews/`.

### 5.12 Speaker simulation
- Approximate profiles built from Pedalboard filters/EQ, with optional mono summing:
  - **Phone speaker:** steep high-pass around 300–500 Hz, upper-mid resonance, mono
  - **Earbuds:** mild bass lift, treble peaks
  - **Car:** cabin low-end boost, slight treble roll-off
  - **Laptop:** high-pass around 150–200 Hz, narrow width
  - **Club/PA** (for house): extended sub emphasis
  - **Mono**
- Add each profile as a player source, with level matching. Label them clearly as **approximations**, not replacements for real checks.
- Pair each sim with analysis: e.g. "with phone sim, the 808 fundamental is gone; perceived bass relies on harmonics at X Hz. Consider saturation."
- Profiles live in TOML so Robin can tune them. *[P6]* Six packaged profiles; each is a list of chain modules plus `mono` and `width`. The curves are made up from general knowledge of such speakers, not measured.

### 5.13 Reference quality checks and suggestions
- **Quality check** on add:
  - lossy-rip detection: a persistent spectral cutoff around 15–17 kHz, or the kind of holes codecs leave
  - heavy brickwall limiting or clipping
  - mono or fake-stereo files
  - very short files
- Show a quality badge, and exclude low-quality references from target curves by default. *[P6]* Badges: good, caution (short, very heavily limited, lossy container, panned mono), poor (lossy rip by spectral cutoff, clipped, mono). Only poor is excluded from curves. Codec "holes" and comb-filtered fake stereo are not detected.
- **Suggestions:** build a feature vector per reference (tempo, key or mode, band balance, LUFS, crest, stereo width). Rank the library by similarity to the input mix within its genre (cosine distance on normalized features), and show the top 3 with the reasons ("closest tempo and low-end balance").

### 5.14 Genre target curves
- Pick N references in a genre, normalize each to equal loudness, and compute the **median spectrum** plus a **25th–75th percentile band**. Save the result to `target_curves/<genre>.json`.
- **Analysis use:** plot the mix against the median and the band. A delta only counts as an issue when the mix falls **outside the band**, which is steadier than matching one song.
- **Mastering use (curve match mode):** design a smoothed matching EQ (limited to about ±4 dB, linear-phase FIR), then gain and the post-chain limiter. It's deterministic and repeatable, and it's the basis for locked processing (5.20). Offer it as an alternative to Matchering and in comparisons.
- Track section-level target curves too, when sections are labeled (hook/drop). *[P6]* The curve stores hook band ranges and the references' median hook-minus-verse contrast; the contrast is used for flags, the hook bands are stored but not yet compared.

### 5.15 Analysis by song section
- **Automatic sections:** combine librosa structural segmentation with loudness to propose sections (intro/verse/hook/drop/bridge/outro). Always find the **loudest 30-second window** (usually the hook or drop) and the quietest full section.
- **Manual markers:** drag markers on a waveform in the UI. Save them to the project and reuse them on later runs of the same track (aligned by duration and cross-correlation). *[P6]* Markers are typed (`0 intro, 0:14 verse, 0:41 hook`) in the Analyze tab or `masterbench sections RUN --set`; there is no waveform to drag on yet. Alignment correlates loudness envelopes. A marker that no longer fits a re-bounce (past its end, or overtaken at its start) is left out and named in the analysis; the others keep their labels.
- Run loudness, band deltas, stereo and the detectors **per section**. Compare hook to reference hook, drop to drop.
- Flags such as "hook is only 0.8 LU louder than verse (reference: 2.5 LU)" or "drop has 2 dB less sub than the reference drop."

### 5.16 Problem detectors
- **Sibilance:** short-time energy spikes in 5–10 kHz on the vocal stem (or the full mix if there are no stems), with timestamps and severity. *[P6]* Vocal stems only; see the Phase 6 decisions.
- **Resonances:** narrow peaks rising above the smoothed spectrum that persist over time, reported as frequency, Q estimate and gain. *[P6]* Peaks that sit on a musical pitch are skipped, since a held note looks the same.
- **Mud:** excess 200–500 Hz compared with the target curve band, per section.
- **Harshness:** excess 2–5 kHz, with short-term spikes.
- **Vocal level consistency:** the vocal stem's short-term loudness relative to the instrumental over time. Flag phrases that drop or jump by more than a set number of dB.
- **Phase:** correlation going negative in any band, or a low-end correlation problem.
- Each detector produces flags with timestamps. The UI lists them and clicking one jumps the player there.

### 5.17 Hip-hop low-end tools
- **808 tuning:**
  1. Isolate the bass (separated bass stem, Logic bass stem, or a low-pass under 150 Hz).
  2. Track the fundamental (pYIN, 25–150 Hz) and segment it into notes.
  3. *[P0]* Refine each note's pitch with a zero-padded FFT peak near the pYIN estimate and its octave above. Raw pYIN slipped an octave on some notes and read about 5 cents sharp; the refined values were within 0.1 cents on the fixture. Reference code: `refine_pitch` in `scripts/verify_stack.py`.
  4. Map each note to a pitch and compare it with the detected key (5.4).
  5. Report out-of-key or detuned notes (cents off) with timestamps, plus an overall "808 tuned to key" verdict.
- **Kick/808 clash:**
  1. Detect kick hits from the drums stem.
  2. At each hit, measure overlapping 40–120 Hz energy from the bass/808.
  3. Report the clash amount and the frequencies involved.
  4. Suggest fixes (sidechain, EQ carve, retuning, kick choice).
- **Sub mono and harmonics:** confirm the sub is mono below 120 Hz, and estimate how much of the bass will survive small speakers (pairs with 5.12).

### 5.18 Progress tracker
- Uses the SQLite index. Views:
  - band deltas vs. target curve per track over time
  - recurring flags (frequency and trend)
  - section loudness patterns
  - 808 tuning and clash history
  - blind-test results (how often Robin's own master beats the AI masters, and how often he picks the reference-closest version)
- **Habit detection:** a rule-based pass that finds consistent biases ("sub under the target band on 7 of the last 8 tracks", "upper-mids over on most vocal-heavy tracks"), with a confidence score based on sample count. *[P7]* Bands and recurring flags over the last 8 tracks; see the Phase 7 decisions. Conditional habits ("on vocal-heavy tracks") are not attempted.
- Optional **AI trend summary** (numbers only, versioned prompt): "your top 3 habits, and one practice exercise for each." *[P7]* `masterbench trends`, and an accordion in the Progress tab.
- *[P7]* Of the views above, section loudness shows as hook-minus-verse contrast per track and 808 tuning as the share of in-tune notes per track. Clash history is not charted (clash results are not indexed). The blind-test tally counts how often a master beat the mix; "Robin's own master versus the AI masters" and "closest to the reference" are not told apart, since runs do not record who made them.

### 5.19 Watch folder
- Watches `~/MasterBench/Inbox/` (and optionally Robin's Logic bounce folder). The subfolder name sets the genre.
- Debounce until the file size is stable (Logic writes in chunks), then validate and analyze automatically. Optionally auto-master with the genre's default reference or curve (off by default).
- A bounce written over an earlier one of the same name is analyzed too; a file that has not been written since it was handled is passed over. *[broad scan, batch 8]*
- macOS notification with the headline flags and a link that opens the run in the UI.
- Run it with `masterbench watch`, or install it as a LaunchAgent (plist in `launchd/`; not written yet, and there is no such folder).

### 5.20 Alternate versions (instrumental / a cappella)
- Requires stems from Logic (preferred) or separated stems (flagged as lower quality). *[P10]* The newest set is used, or the one chosen on Release. A rebalanced master's versions repeat its rebalance, and a vocal mix's come from its own parts.
- **Locked processing:** alternate versions must get the *same* processing as the main master. Matchering is adaptive, so for these:
  - **Curve-match runs:** apply the identical matching EQ, gain and chain.
  - **Matchering runs:** derive a static transfer function (master spectrum ÷ mix spectrum, smoothed into a linear-phase FIR, plus gain) and apply it with the same limiter settings. Check that (instrumental + a cappella) before the limiter is close to the main master, and report the error.
- Export `instrumental_24.wav` and `acapella_24.wav`, with loudness and peak reports. A cappella versions skip heavy limiting by default. *[P7]* Each version gets the master's gain and a ceiling-only limiter pass; neither is pushed to the loudness target, so the two still add up to the master. 24-bit only.

### 5.21 Listening level and breaks
- **Calibration:** play pink noise at a set reference level (e.g. −20 dBFS RMS), and guide Robin to set his monitors or headphones to a consistent level (about 75–80 dB SPL measured with a phone SPL meter app). Save "calibrated" for the session.
- **Session timer:** remind him to take a break every 45–60 minutes (configurable), and log session length.
- Suggest a **fresh-ears re-check**: queue a blind A/B of today's final picks for the next session. *[P7]* A button in Compare queues the loaded runs; a later session lists the check in a dropdown, which loads the first run and tells Robin to add the others and start a blind test. It does not set the blind test up by itself. One pending check per track.

### 5.22 MCP server
- `masterbench mcp` runs a stdio MCP server built on the engine. *[P0]* Use `MCPServer` from `mcp.server.mcpserver` (SDK 2.x) and give every tool a typed return so clients get structured output. Tools:
  - `list_tracks`, `list_runs`
  - `analyze_file`, `get_analysis`, `compare_runs` (band and section deltas, flags)
  - `master_file` (always creates a new run, never overwrites)
  - `suggest_reference`
  - `get_progress_trends`, `get_habits`
  - `pitch_report` *[P8]* done; read-only, takes a file and optionally a key and scale
  - `run_batch`
- Read-only by default. Tools that write need a config flag (`mcp_allow_writes`). File access is limited to `~/MasterBench` and explicitly allowed folders.
- Document the setup for Claude Code (`claude mcp add`) and the Claude desktop app config.
- Return compact JSON summaries, with file paths instead of audio.

### 5.23 Vocal tuning
- **Input:** a dry vocal stem from Logic (best), or a separated vocal (lower quality: reverb and bleed confuse pitch tracking; warn about this).
- **Full-mix path:** pitch correction can't be applied to a full mix directly, because it would retune the beat too. The path is: separate (5.7) into vocal and instrumental, tune the separated vocal, then recombine. Label the result **"preview quality"**: tuning makes separation artifacts and reverb smear more audible. It's good for the pitch report and for auditioning ideas, not for release. Recommend re-exporting a dry vocal from Logic for the real version.
- **Modes and presets (default = Natural):**
  - **Natural:** retune speed of about 80–150 ms, humanize on, amount about 70–85%, vibrato kept
  - **Tight:** about 20–40 ms, humanize partly on
  - **Hard-tune effect:** 0 ms, humanize off, amount 100%, hard note transitions; optional formant shift and "note hold" for the stepped effect
  - **Custom:** every control exposed

  Presets are TOML like chain presets, and Robin can save his own. *[P8]* Packaged: `natural` (100 ms, humanize 100%, amount 90%), `tight` (30 ms, 50%, 100%), `hard-tune` (0 ms, 0%, 100%, WORLD). Own presets go in `presets/tuning/`; the Vocal tab's controls are the Custom mode.
- **Simple by default:** one screen with the detected key (with confidence and an override), the preset picker, an amount slider, and an A/B against the original. The pitch editor and the advanced controls sit behind an "Advanced" toggle. Ease of use is an explicit goal; Robin has found graphical tuners hard to navigate.
- **Key and scale:** the detected song key (5.4), with manual override, scale choice (major, minor, modes, chromatic) and custom note sets.
- **Pitch report (read-only, default first step):**
  - f0 curve
  - segmented notes
  - cents-off per note relative to the scale
  - % of time within ±20 cents
  - the worst phrases with timestamps

  This also feeds the progress tracker. *[P8]* The report is indexed per vocal; the Progress tab charts the share within ±20 cents, and a vocal that is sharp (or flat) by 8 cents or more on most tracks becomes a habit. Only tracks that also have an analyzed mix appear there.
- **Correction:**
  - snap each note's center pitch to the nearest scale note
  - **retune speed** (how fast pitch moves to the target: 0 ms gives the hard "auto-tune" effect, 50–200 ms sounds natural)
  - **humanize** (keeps vibrato and natural drift, only corrects sustained deviation)
  - **amount** (0–100%)
  - per-note bypass
  - **formant preservation** is required
- **Engines:** benchmark the WORLD vocoder (pyworld) against Rubber Band R3 (pyrubberband) on Robin's vocals, and keep the better one as default. *[P0]* WORLD output comes back padded (220 samples on the fixture); trim it to the input length. Rubber Band returned the exact length.
- **Pitch editor:** a piano-roll view of detected notes over the f0 curve. Click a note to bypass it, change its target, or drag it. Implement in `pitch_editor.js`. *[P8]* Click bypasses, vertical drag retargets by semitones, a click on an edited note undoes it. Notes cannot be split, joined or moved in time, and there is no playback from the editor.
- **Output:** `tuned_<settings-hash>.wav`, same length and start, ready to drag back into Logic. Add the original vs tuned A/B in the player.
- **Benchmark against commercial tuners:** Robin has used a Waves tuning plugin (likely Waves Tune LT). Phase 8 includes a blind A/B of our Natural and Hard-tune output against his Waves result and Logic's Flex Pitch on the same vocal. Optionally, try hosting his Waves tuner through Pedalboard: Waves ships plugins inside a WaveShell, so check `load_plugin`'s `plugin_name` support. Graphical-capture tuners like Tune LT probably can't run headless; real-time auto tuners might.
- Position it honestly: Logic's Flex Pitch and Pitch Correction remain the tools for detailed manual work. This feature's value is ease of use, the pitch report, quick scale-aware correction, and the learning data.

### 5.24 Vocal mix assistant (dry vocal + instrumental → mixed → mastered)
- **Input:** a dry vocal (tuned or not) plus the instrumental, both from Logic and aligned to the same start. Separated stems are allowed, labeled preview quality. Optional ad-lib or backing-vocal stems.
- **Vocal chain** (Pedalboard; built-in modules first, then Robin's plugins via presets):
  1. high-pass
  2. corrective EQ seeded from the resonance detector (5.16)
  3. **de-esser** (Pedalboard has no built-in, so build a band-limited compressor keyed on 5–10 kHz, or host a plugin)
  4. compression (with "gentle / modern rap / aggressive" presets)
  5. tone EQ
  6. saturation
  7. reverb and delay as parallel sends with tempo-synced delay times from the beat grid (5.4)
- **Vocal rider:** automatic gain so the vocal sits at a **target vocal-to-instrumental ratio over time**. Take the target from the reference's separated stems (5.7) or a genre default. Cap the gain changes to a configurable range and smooth them.
- **Making space in the beat:** a dynamic EQ dip (about 1–4 kHz, a few dB) on the instrumental, triggered by the vocal. An optional broadband sidechain duck for hooks.
- **Ad-libs:** level offset, width and pan presets relative to the lead.
- **Output:** a mixed stereo file, then the standard mastering pipeline (5.2). Save every setting in `run.json`. Export the processed vocal and instrumental separately too, so Robin can pull them back into Logic.
- **Feedback loop:** run the analysis, detectors and AI notes on the result, and show the vocal-to-instrumental ratio against the reference by section.
- Positioning: a fast "rough to release-candidate" path for vocal-plus-beat tracks. Logic stays the place for creative mixing decisions.
- *[P9]* What differs from the list above: the chain's order is high-pass, corrective cuts, de-esser, compression, tone, saturation, own chain, then the rider, then the sends (so the sends follow the ridden vocal). Reverb and delay tails are cut at the end of the file. Ad-lib width is a short delay on one side, which combs in mono. The reference's vocal-to-instrumental figure is shown only as one number for the whole reference, and only once its stems have been separated; a section-by-section comparison with the reference is not built.

## 6. UI tabs (Gradio Blocks)
*[P10]* The new app serves this list as its ten sections, one screen each (Vocal has two: Tune and Vocal Mix); the Gradio tabs are the old UI. What each one holds is unchanged.

1. **Master:** select a mix (or pick from the watch-folder inbox); the suggested reference or genre curve; pre/post presets; target; run; results, flags and the player.
2. **Compare:** the full A/B/C player across runs, references, stems, streaming previews and speaker sims; blind mode; section jumps.
3. **Analyze:** spectrum vs reference or curve (with the percentile band), band deltas (full and by section), section markers, detector flags, low-end tools, and "Get AI mix notes."
4. **Stems:** separate or import from Logic, diagnose, rebalance, send to Master.
5. **Vocal:** a simple view (key, preset, amount, A/B) and an Advanced view (pitch editor, all controls); the full-mix "separate → tune → recombine" path; and the **Vocal Mix** sub-tab (5.24) with vocal chain presets, rider target, beat carve, mix → master.
6. **Release:** alternate versions, streaming preview summary, final loudness/peak checklist.
7. **Batch:** EP runs and the consistency report.
8. **Progress:** trends, habits, blind-test history, AI trend summary.
9. **Library:** references (quality badges), target curves, chain presets, plugin scan, speaker-sim profiles.
10. **Settings:** paths, watch folder, targets, thresholds, API key status, spend cap, models, MCP write permission, calibration and break timer.

## 7. Phases and acceptance criteria

**Phase 0: Scaffold and verify — DONE (2026-11-24)**
- uv project, src layout, ruff/pytest/pyright, `masterbench` entry point, SQLite migrations runner plus `001_init.sql`.
- **Verification spike** (`scripts/verify_stack.py`): exercises matchering, pedalboard (including loading one AU/VST3 if present), pyloudnorm, librosa (key and tempo), audio-separator, pyworld and pyrubberband, the MCP SDK, and the ffmpeg codecs, all on generated audio. Working versions and API differences are in `NOTES.md`.
- Test-fixture generator (`masterbench.fixtures`): pink noise, a sine sweep, a synthetic drum/808 loop **in F minor, with the bar-6 808 note detuned +35 cents**, a synthetic "vocal" (a sawtooth with vibrato, +30 cents on notes 3 and 6), a louder "reference" take on the loop, and a clipped file.
- *Done when:* `uv run pytest` passes and the spike runs end to end. **Met on Linux; the spike still has to be re-run on the Mac** (plugin loading, Homebrew codecs, FSEvents; see `NOTES.md`).

**Phase 1: Core mastering MVP + database + watch folder — DONE (2026-11-24)**
- Validation, the Matchering pipeline, exports, run manifests, **SQLite indexing and `reindex`**, the reference library, the core loudness analysis, the Master tab with simple players, and the **watch folder** (5.19, analyze-only by default).
- *Done when:* Robin can master a Logic bounce against a saved genre reference in under 3 clicks and get a 24-bit WAV at about −14 LUFS / ≤ −1 dBTP; a file dropped into the Inbox gets analyzed with a notification; deleting the DB and running `reindex` restores it.
- **Met on fixtures:** in the browser, choosing a file and clicking Master (2 clicks, default reference preselected) gave −14.0 LUFS / −1.0 dBTP; Inbox files are analyzed once with the genre from the subfolder; `reindex` after deleting the DB restores identical rows (tested).
- **Not yet checked on the Mac:** a real Logic bounce, the macOS notification itself (the tests stub it), and FSEvents. The UI has no Inbox-specific list beyond the "recent run or Inbox file" picker.

**Phase 2: Compare, analyze, streaming preview, progress v1 — DONE (2026-11-24)**
- The synced A/B/C player with blind mode (saved to the DB), the spectrum and band-delta analysis, the stereo checks, the flags, **streaming previews** (5.11), and **progress tracker v1** (trend charts and blind-test history).
- *Done when:* LUFS matches ffmpeg ebur128 within ±0.1 LU on the fixtures, switching sources keeps the playhead with no level jump, codec previews show post-encode true peak, and the Progress tab shows trends across at least 3 tracks.
- **Met:** loudness within ±0.1 LU (tested); in headless Chromium the playhead moved 9 ms across a switch and matched sources sat at one loudness (`scripts/check_player.js`, 10 checks); codec previews report post-encode true peak and are sample-aligned (tested); the Progress tab charted three tracks.
- **Not done, by choice or limit:** nobody has listened to the player (headless browser only); loop points are set at the playhead with buttons, with no waveform or drag yet; section-jump buttons wait for Phase 6; platform normalization is numbers, not audio.

**Phase 3: Chains and plugins — DONE for free VST3s (2026-11-24); Robin's plugins unchecked**
- Built-in modules, plugin scan and loading, presets, and pre/post-chain integration (the limiter-double-up rule).
- *Done when:* a preset using one of Robin's plugins round-trips with the same output within tolerance.
- **Met with a stand-in:** a preset hosting ZamCompX2 (a free VST3) saved to TOML, reloaded and produced output within 1e-6 of the original (tested; the test skips where that plugin is not installed).
- **Still open:** the same round trip with one of Robin's own plugins, Audio Units, and Waves inside its WaveShell (`--plugin-name`). Plugins that need their editor open to initialize, or that use licensing dongles, may not load headless.

**Phase 4: Stems — DONE (2026-11-24); timing on the MacBook open**
- Separation plus cache, stem diagnostics, rebalance, and Logic stem import.
- *Done when:* a 3-minute track separates in a reasonable time on his MacBook (log the time), and the diagnostics show sensible ratios.
- **Met here:** real separations ran with `mdx-2` and `demucs-4-fast` (about real time on 4 Linux CPU cores; the time is stored in `stems.json` and printed). On the fixture, Demucs put drums at -7.6 dB and bass at -3.7 dB against true values of -7.6 and -3.6. Stems from Logic give exact ratios (tested).
- **Still open:** the timing on the M2, `roformer-2` and `demucs-4` (not run here), and ratios on a real song with a real voice. The synthetic vocal is not recognised as a voice by either model, so vocal-to-beat on separated stems is unproven.

**Phase 5: Batch, AI notes, CLI, Quick Action — DONE (2026-11-24); live API call and Quick Action untried**
- *Done when:* a 4-track EP runs unattended with a consistency report, and mix notes return structured JSON with costs logged.
- **Met:** a 4-track fixture EP masters unattended, survives a broken file, and reports spread and outliers (tested).
- **Met against a stand-in only:** the notes request is built by the real Anthropic SDK and answered by a local fake server in the tests: structured JSON parsed, cost logged, cache and cap enforced. **No request has reached the real API**, so whether the API accepts this exact parameter combination, and how good the notes are, is unknown.
- **Untried:** the Automator Quick Action (macOS only).

**Phase 6: Deep analysis — DONE on fixtures (2026-11-24); untested on real music**
- Key and tempo (5.4 musical), **sections** (5.15), **detectors** (5.16), **hip-hop low-end tools** (5.17), **reference quality and suggestions** (5.13), **genre target curves plus curve match mode** (5.14), and **speaker simulation** (5.12).
- *Done when:*
  - key detection is right on the fixtures
  - the detuned 808 note is found within ±10 cents
  - the clipped or lossy-rip fixture references get flagged
  - curve match lands within ±1 dB of the target median in every band on pink noise
  - the section-loudness flags work on a fixture with a known quiet verse and loud hook
- **Met (all tested):** key is F minor on every pitched fixture; the detuned 808 note reads +35.0 cents against a planted +35; clipped, mono and lossy-rip references are badged poor; curve match lands within 0.25 dB of the target median in every band on pink noise; a hook only 1.3 LU over its verse is flagged, alone and against a reference or curve with 6 LU.
- **What that does not show:** every threshold here was tuned on synthetic audio. Section detection, kind guessing, the detectors and key detection have not met a real song, and relative major/minor confusion on real beats is likely. Treat the first real results as calibration.

**Phase 7: Integrations and release — DONE on fixtures (2026-11-24); no model has driven the MCP server yet**
- **MCP server** (5.22), **alternate versions with locked processing** (5.20), **listening-level calibration and break reminders** (5.21), and **progress tracker v2** (habit detection plus AI trend summary, 5.18).
- *Done when:* Claude Code can call `compare_runs` and `get_habits` through MCP; instrumental + a cappella before the limiter sums to within a set error of the main master on the fixture stems; and habit detection finds a deliberate bias seeded across fixture tracks.
- **Met (tested):** on the fixture stems, instrumental + a cappella before the limiter is -34.7 dB from a Matchering master (fitted) and -38.1 dB from a curve master (exact) against a set error of -25 dB; an 8 dB sub cut seeded across five different loops is reported as "Sub is under the reference on 5 of the last 5 tracks", the same loops without the cut show no sub habit, and a fault in only two of the five is not reported. **The same cut is also reported as four other bands over**, because band levels are relative to loudness; the habit list finds the bias but does not single out its cause (see `NOTES.md`).
- **MCP, what was and was not shown:** `compare_runs` and `get_habits` are called through the MCP SDK's client, in process and against `masterbench mcp` as a stdio subprocess (tested). The Claude Code CLI (2.1.331) registered the server with `claude mcp add` and reported it connected. **No Claude model has yet called a tool in a conversation**, and the desktop app config is untried.
- **Untried:** the trend summary against the real API (stand-in server only, as with mix notes); the break notification on macOS; calibration with a real SPL meter; alternate versions from real Logic stems, where bus processing in Logic will make the stems differ from the bounce (flagged as `stems_differ_from_mix`).

**Phase 8: Vocal tuning — DONE on fixtures (2026-11-24); the blind test on a real vocal is still to do**
- Pitch tracking, the pitch report, correction (retune speed, humanize, amount, formant preservation), the engine benchmark, the pitch editor, and export.
- Includes the Natural/Tight/Hard-tune presets, the simple and Advanced views, and the full-mix separate → tune → recombine path.
- *Done when:*
  - the synthetic vocal's +30-cent notes are corrected to within ±5 cents under Natural with vibrato kept, and snap with stepped transitions under Hard-tune
  - output length and alignment are sample-exact
  - a blind A/B of both engines, plus Robin's Waves result and Flex Pitch, on one real vocal is logged so he can choose the default engine
- **Met (tested, both engines):** under Natural the +30-cent notes sit about 3 cents from the scale once the retune has arrived (criterion: 5), in-tune notes move less than a cent, and the vibrato keeps its depth to within 12%. Under Hard-tune each note is on its scale note with under 15% of its movement left, and a 120 ms slide that spent 26% of its time on scale notes spends over 75% there.
- **Length and alignment, as far as they can be met:** the output has the input's length, rate, channels and start; every sample outside the corrected voiced stretches is identical to the input; corrected notes start within 3 ms of where they did; loudness is within 0.1 LU. The corrected stretches themselves are resynthesized, so they cannot be sample-identical; "sample-exact" holds for the timeline, not for the waveform inside a tuned note.
- **Not met: the blind A/B on a real vocal.** There is no real vocal, Waves result or Flex Pitch result here. What exists is the tooling: `masterbench vocal benchmark` renders Natural and Hard-tune with both engines, `--add "Waves=file.wav"` brings in outside versions, and the Vocal tab's player runs and logs the blind test (exercised in a headless browser on the synthetic vocal). The engine defaults are provisional until Robin has done this.
- **What the fixtures cannot show:** a synthetic sawtooth has no consonants, breath, creak, reverb or doubled takes. Pitch tracking, note segmentation and both engines' sound on a human voice are untested. The full-mix path was tested with a perfect stand-in for the separator; real separation will leave bleed that the tuner then makes more audible.

**Phase 9: Vocal mix assistant — DONE on fixtures (2026-11-25); unheard, and AI notes only against a stand-in**
- The vocal chain and presets, the de-esser, the vocal rider, the dynamic EQ carve, ad-lib handling, sum → master, separate exports, and the feedback loop (5.24).
- *Done when:*
  - on fixture stems, the rider holds the vocal-to-instrumental ratio within ±1 dB of target in each section
  - the de-esser reduces planted sibilance spikes by a measurable amount
  - an end-to-end dry vocal + instrumental → mastered file runs in one click and produces a full analysis with AI notes
- **Met (tested):** on a fixture where the vocal sits 5.7 LU over the beat in the verses and 0.5 in the hooks, every sung section of the written files is within 1 dB of the -2 LU target (measured against the fixture's own section times, not the detected ones; in practice within 0.3). Planted "s" bursts lose 7.2 dB of their 5 to 10 kHz when as loud as the voice and 4.2 dB when 6 dB quieter, the rest of the file is bit-identical, and the sibilance detector goes from three findings to none.
- **One click, as far as it can be shown here:** `masterbench vocal mix vocal.wav beat.wav` and the Vocal Mix sub-tab's single button both produce a mastered file at -14 LUFS and -1 dBTP with the full analysis, in 22 s for a 69 s song. With notes requested, the request is built by the real SDK and answered by the test stand-in, and includes the vocal mix's numbers. **No live API call has been made**, in this phase or any other.
- **What that does not show:** nobody has listened to any of it. The chain presets and genre targets are invented starting points. The corrective EQ acts on whatever the resonance detector reports, and on the synthetic vocal that was one of its formants; on a real voice it may cut something that belongs there (set `corrective_eq = false` in a chain of your own to turn it off). The rider works from levels, so it will lift a quiet breath or a deliberately soft line toward the target like anything else.

**Phase 10: App front end in the "F1 Instrument" design — THE NEW APP IS THE DEFAULT (2026-11-30); the old UI is kept behind `--classic` until it has run on the Mac**

*Why:* Robin chose a design for the app (Claude Design canvas "MasterBench UI", page "App screens", <https://claude.ai/artifact/VbPi6ftQfDBwx733XNyJDW>; mock-ups only, never rendered or checked). Gradio cannot be restyled into it. The engine, CLI, watch folder and MCP server stay as they are; this phase replaces the UI layer only.

*Approach:*
- **`masterbench.api`:** a FastAPI app bound to `127.0.0.1`. It exposes the engine as JSON, serves audio from the data folder (range requests, paths confined to that folder) and serves the built front end. FastAPI and uvicorn are already installed as Gradio dependencies; they become direct ones.
- **`web/`:** Vite + React + TypeScript. Plain CSS on the design's tokens, with Night and Day as two token sets; no component kit. Charts are drawn as SVG, so the new app does not use Plotly. Geist and Geist Mono (both OFL) are bundled, so the page makes no request off the machine.
- **Long work** (master, batch, separation, tuning, vocal mix, encoder previews) goes through one small in-process job runner: a `POST` returns a job id, progress arrives over Server-Sent Events from the engine's existing `(stage, fraction)` callbacks, one heavy job runs at a time and the rest queue. No broker.
- **One set of JSON shapes:** the view functions the MCP server already has (`summarize`, `run_summary`, `compare`) move to a shared module that the API also uses, so the two cannot drift.
- **The player keeps its engine:** the Web Audio logic in `ui/ab_player.js` (one clock, a gain node per source, 15 ms crossfade, loudness match, loops, blind mode) is ported to a TypeScript module with the same behaviour; only its DOM is replaced. The pitch editor's interaction is ported the same way.
- **Gradio stays the default** `masterbench ui` until the last slice. The new app runs as `masterbench app`. *(Superseded on 2026-11-30: `masterbench ui` opens the new app, `masterbench app` is gone; see 10f below.)*

*Slices (each is committed when its "done when" is met):*
- **10a Foundation.** API skeleton, job runner with SSE, audio file route, the shell (tokens, both themes, numbered nav, session meter), routing, lint/type/test setup for `web/`.
  *Done when:* `masterbench app` (now `masterbench ui`) serves the shell; a fixture job reports progress to the page; a request for a file outside the data folder is refused (tested).
- **10b Master and the player.** Pick or drop a bounce, genre and reference (including the automatic pick), master with progress, results, "worth a listen" with jumps, and the Mix / Master / Reference player with loudness match, keys 1-2-3 and space, the section strip and the blind test.
  *Done when:* a fixture is mastered end to end in a headless-browser check; switching sources moves the playhead by no more than it does today (9 ms) with no level jump; a blind test lands in the database.
- **10c Compare and Analyze.** All versions on one clock (other masters, encoder previews, speaker simulations, stem solos), loops, the fresh-ears queue; spectrum against the curve, sections, 808 notes, section and key overrides, AI mix notes with the "what would be sent" step.
  *Done when:* every source the Gradio Compare tab offers can be added and played; the notes preview shows the exact payload and cost before anything is sent (tested against the stand-in client).
- **10d Stems and Vocal.** Stems from Logic or separation, rebalance and master; pitch report, tuning with the note editor, engine benchmark; Vocal Mix.
  *Done when:* each flow produces the same files as its CLI command on the same fixture (tested).
- **10e Batch, Release, Progress, Library, Settings.**
  *Done when:* every action the Gradio tabs offer has a place in the new app; settings round-trip to the same config file.
- **10f Switch over.** A parity checklist against section 6, then `masterbench ui` opens the new app and Gradio and Plotly are removed.
  *Done when:* originally, Robin has used the new app on his Mac and agrees to the switch. *(Changed on 2026-11-30: Robin asked for the switch before the Mac trial, so the default changed then and only the removal waits for the trial; see 10f below.)*

*What the mock-ups do not cover* (designed in the same language during the slice that needs them, and listed in that slice's summary): section-marker and key editors, the preset editor and plugin scan, adding a reference, the Inbox picker, the notes payload preview and the notes themselves, the AI trend summary, the speaker picker, importing stems from a folder, the advanced tuning controls, the blind-test ranking and reveal states, job progress, and empty, first-run and error states.

*Testing:* API tests with FastAPI's test client on generated fixtures (pytest, as now); unit tests for the player engine and the note editor (Vitest); one headless-browser check per screen in the style of `scripts/check_player.js`; `tsc` and ESLint alongside ruff and pyright.

*What this cannot show from here:* everything is built and checked in headless Chromium on Linux. Safari, a real Mac, real files and how the design looks on Robin's screen are unchecked until he runs it.

*Decided by Robin (2026-11-29, "Approved" to the recommendations):* the stack above; Node on the Mac, with `masterbench app` (now `masterbench ui`) rebuilding the front end when its sources change; the Day theme stays; Gradio and Plotly are removed in 10f.

*Changed while building 10a:* linting is **oxlint**, not ESLint: the current Vite React template ships it, and the plan follows the template. `masterbench app` listens on its own port (`app_port`, 7861) so both apps can run at once. *(Superseded in 10f: the new app is `masterbench ui` on `ui_port`, 7860; the command and `app_port` are gone, and the old UI takes the next port.)*

**10a Foundation — DONE (2026-11-29)**
- **Met (tested):** `masterbench app` (as the command was then called) builds the front end when it is stale and serves the shell; the install check in Settings runs as a job and its stages reach the page over Server-Sent Events, ending in a result; files outside the data root, non-audio files and symlinks that point out of it are refused; requests from another origin or naming another host are refused. 13 API tests, 7 front-end tests, and `scripts/check_app.js` (16 checks in headless Chromium, including "no request to any other host" and no sideways scroll at phone width).
- **What exists:** the API skeleton (`masterbench/api/`), the job runner, the audio route, the shell (tokens, both themes, numbered nav, session readout), and one real screen, Settings, with Look, Listening (calibration noise, calibrated, breaks) and the install check. The other nine sections show a placeholder that points to `masterbench ui`.
- **Not checked:** Safari, a real Mac, the break notification itself (stubbed in tests), and the `npm ci` step on a machine with no `node_modules` (only the rebuild path ran here).

**10b Master and the player — DONE on fixtures (2026-11-29); unheard**
- **Met:** in headless Chromium a dropped fixture is mastered from the page with its stages shown, and the result opens with its player (`scripts/check_master.js`, 27 checks). Switching version moved the playhead 20 ms, the same order as the old player's 9 ms, and the three versions sat at one loudness (spread 0.000 LU) with matching on. A blind test was ranked, revealed, saved and found in the index (API test). 18 API tests, 21 front-end tests.
- **What exists:** `POST /api/master` and `/api/analyze` (an upload, or a bounce an earlier run brought in), `GET /api/master/choices`, `/api/runs`, `/api/runs/{id}`, `POST /api/blind-tests`; `masterbench/views.py` (the MCP server's summaries, now shared); the player engine in TypeScript with the old one's behaviour; the Master screen: start view, progress, result with the player, "worth a listen" with jumps, loudness, reference (and what the automatic pick was chosen over), files, and "master it again".
- **Differences from the mock-up, on purpose:** the result's side column ends with a full "master it again" form instead of a bare drop zone; "Get it ready to release" waits for the Release screen (10e); the waveform is the selected version's own, and during a blind test it stays on one neutral picture so it cannot give the answer away; space no longer plays or pauses while a button has focus, so the keyboard still works every control.
- **Not done or not checked:** nobody has listened to it; Safari and the Mac are unchecked; the upload was tried with files of 14 s and 69 s, not a full-length 24-bit bounce (the player decodes every version into memory, as the old one does); the Inbox is not a separate list, its analyses appear under Recent like any run; loops are a section at a time, with no free loop points yet (those belong with Compare in 10c).

**10c Compare and Analyze — DONE on fixtures (2026-11-30); unheard, and nothing was sent to Claude**
- **Met:** every source the Gradio Compare tab offers can be added and played: the run's mix, master and reference, other masters of the track, the three encoder round trips, six speaker simulations and stem solos. In headless Chromium 13 versions loaded into one player and sat at one loudness (spread 0.000 LU), and a switch kept the playhead (`scripts/check_screens.js`, 22 checks). The notes preview returns the exact JSON and the cost before anything is sent, and the request that then goes out is that JSON (tested against the stand-in client); past the monthly cap it is refused with nothing sent. 24 API tests, 26 front-end tests.
- **What exists:** `api/routes/compare.py` (the comparison page, encoder and speaker previews as jobs, the fresh-ears queue), `api/routes/analysis.py` (the analysis page, sections and key by hand, the low-end job, notes preview and send), `api/pages.py` (pieces shared by the three run screens). In `web/`: a shared "current run" that every screen follows, the Compare screen (stacked version list with what each is played at, free loop points, "after streaming", speaker notes, fresh ears) and the Analyze screen (tonal balance drawn against the reference or the genre's range, the seven bands as a table, bass tuning, song sections with hand corrections, loudness and stereo, findings, mix notes).
- **Found while building:** a deliberate engine error raised inside a request (a mistyped key, for one) crashed the request with a 500. Each error class is now registered with the API and answers 422 with its message; a missing run or file stays 404.
- **Differences from the mock-up, on purpose:** the blind test stays inside the player panel instead of a side panel; the bass notes in Analyze are not buttons, since that screen has no player (jump to them from Master or Compare); notes are sent in two visible steps, preview then send.
- **Not done or not checked:** nobody has listened; Safari and the Mac are unchecked; the live notes call has still never been made; stem solos were covered by the API code path but not exercised in the browser check (the fixture run has no stems); the reference-suggestion list from the Gradio Analyze tab is not here, since the Master form's "closest reference" choice does that job.

**10d Stems and Vocal — DONE on fixtures (2026-11-30); unheard**
- **Met (tested):** each flow gives the file the engine call behind its command gives. A rebalance started from the page and the same rebalance through `stem_workflow.rebalance_and_master` produce byte-identical 24-bit masters; a tune from the page is the stored file the engine returns for the same settings (same id, `cached`); a vocal mix from the page has the id the engine computes for the same inputs, chain and options. 28 API tests, 32 front-end tests, and `scripts/check_vocal_stems.js` (18 checks in headless Chromium: a vocal brought in, checked, one note left alone in the editor, tuned and played; stems imported, rebalanced and mastered).
- **What exists:** `api/routes/stems.py` (stem sets and their balance, separation, comparison with the reference's balance, import from Logic by upload, rebalance and master), `api/routes/vocal.py` (sources, pitch report, hand edits, tuning from a style plus changes, the engine benchmark, outside versions, saving a style, and the vocal mix), `api/uploads.py`. In `web/`: the Stems screen, the Vocal Tune screen with the note editor (click to leave a note alone or undo, drag or arrow keys to move it, every note a labelled button), and the Vocal Mix screen with the section-by-section result.
- **Differences from the Gradio tabs:** Logic stems are chosen as files in the browser instead of typed as a folder path; the scale and custom-note fields of tuning are reachable through the API but not on the screen (the key field covers the usual case); adding an outside version (Waves, Flex Pitch) for the blind test is in the API but has no control on the screen yet.
- **Not done or not checked:** nobody has listened; the real separation model was not run here (the tests swap in a stand-in, as the engine's own tests do); the vocal mix was run end to end through the API but only opened, not run, in the browser check; Safari and the Mac are unchecked.

**10e Batch, Release, Progress, Library, Settings — DONE on fixtures (2026-11-30)**
- **Met (tested):** settings changed in the app round-trip through `settings.toml`: the file holds only what was changed, `config.load_settings` reads the same values back, and the running app uses them at once (the Master form's targets, the reference rule, the break interval). Bad values are refused and the file is left as it was. 34 API tests, 32 front-end tests, `scripts/check_rest.js` (19 checks in headless Chromium).
- **What exists:** `api/routes/release.py` (batches; the release checklist; instrumental and a cappella), `routes/progress.py` (tracks, habits, blind tests, and the trend summary as preview then send), `routes/library.py` (references: add, remove, make default; build a genre's curve; chains as TOML with a check before saving; plugin scan and capture; speaker profiles), `routes/settings.py`, and `config.save_settings`. In `web/`: the five screens, a shared two-step "ask Claude" component, and the rest of Settings (mastering targets and the reference rule, files and the watch folder, mix notes model and cap, the Claude Code connection).
- **Every action the Gradio tabs offer has a place in the new app, except these, listed for 10f:** the reference suggestion list on the Master tab (the "closest reference" choice replaces it); scale and custom notes for tuning, and adding an outside tuned version, on the Vocal screen (both are in the API); the ad-lib placement, the rider's range, the dip, the duck and "match to the curve" in the vocal mix form (the API takes them; the form uses the defaults); naming a plugin inside a shell such as Waves when adding it to a chain (the API takes it). As before, `mcp_allowed_dirs` and every `[thresholds]` value are edited in `settings.toml`.
- **Not done or not checked:** nobody has used it; Safari and the Mac are unchecked; plugin scan and capture were not exercised from the app with a real plugin, and how Robin's plugins behave on the background threads both apps use is unknown (see the Phase 10e finding in `NOTES.md`); the watch folder and MCP server read `settings.toml` when they start, so a change made in the app needs them restarted, which the screen says.

**10f Switch over — DEFAULT SWITCHED (2026-11-30); the old UI is not yet removed**
- **Done, at Robin's word ("add the missing controls from the old app, then make the new app the default"):**
  - The controls listed under 10e as missing are in: on Master, "Suggest references for this bounce" ranks the genre's references with the reason and similarity for each and sets the choice (`POST /api/master/suggest`); on Vocal, a scale other than the key's, a hand-picked set of notes, and adding a version tuned elsewhere to the player; in the vocal mix, the rider's range, the dip, the duck, ad-lib placement and "master toward the curve"; in Library, each plugin inside a shell (Waves) can be added by name.
  - `masterbench ui` opens the new app on `ui_port` (7860), so the watch folder's and the command line's notification links (`/?run=<id>`) now land in it. `masterbench app` and the `app_port` setting are gone. `masterbench ui --classic` opens the old Gradio UI on the next port.
  - Tested: 35 API tests, a command test for the switch and the fallback, and all five browser checks against the app as `masterbench ui` starts it (104 checks).
- **Deliberately not done yet:** deleting `src/masterbench/ui/`, `tests/test_ui.py`, `scripts/check_player.js` and `scripts/check_vocal.js`, and dropping `gradio` and `plotly`. Robin asked for the new app to be the default, not for the old one to go, and the new one has not run on his Mac or in Safari; the old UI is the fallback if it does not. Do this once he has used it (NOTES.md 6k to 6p), then re-run `/setup-cycle`.

**Broad scan and its fix batches — ALL NINE BATCHES DONE (2026-12-02)**
- A three-stage scan of the whole codebase (four independent readers for the engine and the front end, the rest read directly, every finding re-checked against the code). The findings, their batch plan, the expansion ideas and the follow-on items are in `NOTES.md` under "Broad scan".
- **Batch 1, what leaves the machine (F36, F2, F37, F4, F11, F7, F12):** stems go to Claude by role, not file name; every paid request is recorded under `spend/`; a send from the app must carry its preview's hash; Vocal Mix no longer sends in one step; the MCP `reference` is held to the allowed folders; requests the browser marks as cross-site are refused. 433 Python tests, 34 front-end tests, 104 browser checks.
- **Batch 2, runs that will not open or play (F1, F50, F51, F61, F62):** a run opens when its reference is outside the data folder or the folder moved; one version that fails to load no longer stops the player; audio URLs are escaped; failed loads are shown; each screen has an error boundary.
- **Batch 3, app flows (F46, F47, F48, F52, F53, F54, F55, F57, F58):** the two screens that looped after a job are fixed (`useResult`); Vocal keeps the vocal, style and scale chosen; blind tests take up to 26 versions; earlier vocal mixes are listed (`GET /api/vocal/mixes`). 435 Python tests, 47 front-end tests, 104 browser checks.
- **Batch 4, the index (F14, F15, F19, F20, F21, F24):** the index fills itself when new or emptied and keeps level with the run folders on every open; a master is not failed because the index was busy; migrations cannot collide; more synced folders are recognised; titles in any script get their own folder.
- **Batch 5, the vocal engine (F41, F40, F39, F22, F45, half of F42):** no pitch blip where tracking drops inside a note; a note left alone is not moved; a replaced vocal file is refused; the level target comes from the chosen reference's stems; an unsure key is flagged; blind-test records are checked. 453 Python tests, 47 front-end tests, 104 browser checks. Not done: leaving a bypassed note's samples untouched inside a phrase, which needs a listen (`NOTES.md`, "Not batched").
- **Batch 6, stems, versions and previews (F25, F32, F27, F33, F30, F31):** alternate versions come from the newest stems, or the set chosen on Release ("From which stems"), and from a rebalance's or a vocal mix's own parts; both of their sum figures are graded; a stem import is checked before it replaces anything; a skipped codec is encoded once its encoder exists; speaker simulations stay under full scale and follow profile edits. 466 Python tests, 48 front-end tests, 104 browser checks. On the way the macOS job found that opening a new index from several connections could fail with "database is locked"; fixed in `db._use_wal`.
- **Batch 7, mastering and analysis (F26, F16, F17, F18, F28, F23, F9):** the 6 dB limiting cap holds with no loudness target; a mono file's band levels are on a stereo file's scale; hand-set section labels survive a marker that no longer fits, and the analysis names it; a mix or reference under 3 s or silent is refused; curve mode compares with the reference that was named; lossy audio is known by its content and a file cut short is refused; the release checklist uses the run's own target. 487 Python tests, 48 front-end tests, 104 browser checks.
- **Batch 8, player, interfaces, housekeeping (F49, F63, F56, F64, F3, F5, F6, F10, F65):** a second Play while the audio starts no longer doubles it; play, pause, seek and loop changes fade, and a drag on the waveform is silent; a loop past a shorter version's end keeps every version on one clock; the note editor zooms and scrolls; the watch folder analyzes a bounce written over an earlier one; old uploads are removed at start; a typo in `settings.toml` is one line naming the file; lists of one track's runs are filtered in the query; three keyboard and screen-reader gaps are closed. 492 Python tests, 57 front-end tests, 111 browser checks. None of it has been heard or tried on the Mac (`NOTES.md`, items 6s and 6w).
- **Batch 9, tests that guard the invariants (F60):** tests only. The dither's shape is measured; the ceiling is read with ffmpeg too, on the float audio and the 16-bit file; the warning for a target out of reach is asserted; a reference is named that is neither the default nor the automatic pick; the tuner is tested with breath noise under the take; the vocal level is measured with ffmpeg; the browser check presses "Make them". Each new assertion fails against an engine broken on purpose. 499 Python tests, 57 front-end tests, 114 browser checks.
- **Settled after the batches (2026-12-03; FO-19, FO-1, FO-4, FO-26, FO-15, FO-38):** Compare and Stems take the newest stem set, as Release does; a reply from Claude that was billed but cannot be used counts toward the monthly cap; `masterbench notes`, `trends` and `vocal mix --notes` show the cost and ask before sending (`--yes` skips the question); the app refuses lossy audio under a lossless name; accented titles keep their new folder names; the limiter's 4x meter stays, with the Phase 1 claim corrected (F29 closed). 504 Python tests, 57 front-end tests, 114 browser checks.
- **Three more, the same day (F44, F35 with FO-25, FO-41):** a listening session ends when the page has been quiet for 30 minutes, so an app left open overnight starts a new one in the morning; a master or analysis that fails, a bounce that is refused and a reference that cannot be analyzed leave nothing behind, and removing a reference removes its stems; the command line and the watch folder keep flagging lossy audio under a lossless name (decided, no code). 509 Python tests, 57 front-end tests, 114 browser checks.
- **Open:** what needs the Mac first (FO-8, FO-16, FO-36, and F38, F34, F59 among the findings), habits by root cause (F43, now R8 in `ROADMAP.md`), and the Mac trial. What comes next is Robin's call.
- **Roadmap (2026-12-04):** `ROADMAP.md` holds ten planned items, each with its plan, in the order they are meant to be done: faster tests (R2, done the same day: the suite runs side by side in about six minutes, from twenty-three), an install check that tests the real pieces (R1, done on 2026-12-06: `masterbench doctor`, and the same rows in the app's Settings), the browser checks in CI (R3, done on 2026-12-07: `scripts/run_checks.sh` runs the five checks in a job of its own on every pull request), "did my fix land?" (R6, done on 2026-12-07: a second bounce of a song says what it did to the first one's findings, in the app's "Since the last bounce" panel, in `masterbench changes` and in the watch folder's notification), cancelling a job between stages (R5 step A, done on 2026-12-07: a Cancel button on every progress bar; a cancelled master leaves nothing; since 2026-12-09 Ctrl-C does the same), the survey command that calibration starts from (R7 step 1, done on 2026-12-09: `masterbench survey FOLDER`), then, after the Mac trial (`MAC_TRIAL.md` is its list, in order), removing the old app (R10), storage management (R4), calibration on real tracks (R7), habits by root cause (R8) and follow-through on mix notes (R9). The earlier candidates (G1, G4, G5, FO-9, FO-12, FO-21) are placed there.

## 8. Testing and quality
- Use **only generated fixtures** in the repo; never commit Robin's music. `.gitignore` blocks audio extensions everywhere, and fixtures are generated per test session.
- Unit tests:
  - loudness math (against ffmpeg)
  - band deltas, percentile curves, true-peak oversampling
  - key, tempo and pitch detection on fixtures with known answers
  - detectors on fixtures with planted problems
  - preset round-trips
  - DB migrations and `reindex`
  - MCP tool schemas
- Golden tests for the pipeline: same input, settings and versions give the same output within a small tolerance.
- Keep the UI thin and push logic into the engine, so most features can be tested without Gradio. *[P10]* The same holds for the new app: its routes are thin and tested through FastAPI's test client, and the front end has its own unit tests and browser checks.
- `tests/test_spike.py` (marked `slow`) runs the spike's offline checks, so a dependency bump that breaks an API fails the suite.

## 9. Risks and open questions
- ~~**Python version conflicts**~~ *[P0]* Resolved: one uv environment on Python 3.12 holds everything.
- **Plugin editor windows** under Gradio (5.6). *[P10]* Neither app opens them. The related risk now is threads: both apps host plugins on background threads, which has not been tried on macOS (`NOTES.md`, Phase 10e and item 6p).
- **Pitch tracking on separated vocals** is unreliable; steer toward Logic vocal stems.
- **Key detection** is ambiguous for some hip-hop beats (modal loops, relative major/minor). Always show the confidence score and allow manual override, which saves per track.
- **Spotify normalization details** change; verify against Spotify's current documentation.
- **Codec availability** in the Homebrew ffmpeg build (libvorbis/libopus/AAC). Ubuntu's build has all three. *[P10]* On a macOS runner Homebrew's `ffmpeg` lacked `libvorbis`; the setup now uses `ffmpeg-full`. Robin's own Mac is still unchecked.
- **Separated vocals** *[P4]*: every vocal figure from a model is an estimate until checked on real songs.
- **Final limiter** *[P0]*: Pedalboard's `Limiter` overshoots the ceiling, so the true-peak guarantee is ours to build (5.2).
- **Robin's answers (2026-11-24):**
  1. MacBook Pro, M2, 16 or 32 GB RAM (to be confirmed).
  2. Plugins: many purchased third-party plugins used in Logic. These are the ones to host
     (their AU or VST3 builds). Logic's stock plugins cannot be loaded outside Logic. Which
     of them load headless is found by running `masterbench plugins` on the Mac.
  3. Loudness: left to our recommendation, with Spotify as the goal. **Decided: −14 LUFS and
     −1.0 dBTP for every genre.** Spotify turns louder masters down to −14, so extra loudness
     only costs dynamics there. `--lufs` stays available for comparing a louder version in
     the blind player.
  4. Data location: iCloud preferred. **Decided:** `masterbench init --icloud` puts the data
     root in iCloud Drive and keeps the SQLite index in `~/Library/Application Support/
     MasterBench` (a database inside a synced folder gets corrupted). Logic can bounce
     straight into `<data root>/Inbox/<genre>/`. Absolute paths in manifests assume one Mac.
  5. ~~Natural vs hard-tune?~~ **Decided: both, with Natural as the default** (5.23).
  6. Tuner: **Waves Tune LT**. It is a graphical tuner that needs its editor, so it cannot be
     hosted headless; the Phase 8 comparison uses a Waves-tuned vocal exported from Logic.
     Answered at Phase 9: he has the Soundtoys bundle (saturation, EQ, delay, reverb; no
     de-esser or conventional compressor), so the vocal chain uses its own for those.

## 10. Working agreement
1. Proceed phase by phase, committing at each phase's acceptance criteria and summarizing what changed.
2. Update `NOTES.md` and this plan whenever a library behaves differently from what is written here.
3. Anything that can only be checked on the Mac goes into the "Still to verify on the Mac" list in `NOTES.md` instead of being assumed.
