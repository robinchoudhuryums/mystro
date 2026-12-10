# MasterBench (Mystro)

A personal, local-first mastering, mix-analysis and learning workbench. Read `HANDOFF.md`
(the plan and its decisions) and `NOTES.md` (findings, measurements, and what is still
unverified on the Mac) before changing anything. `SYSTEMS_MAP.md` is the architecture at a
glance; its summary is what the audit, plan and implement commands ask to have pasted in.
`ROADMAP.md` is what is planned next, with a plan for each item (R1 to R10).
`MAC_TRIAL.md` is the list of what to try on the Mac, in the order to do it.

## Standing rules

- Audio never leaves the machine. The optional Claude features send numbers only.
- Never commit audio. Tests use generated fixtures; `.gitignore` blocks audio extensions.
- Matchering is GPLv3: this project is for personal use and is not distributed.
- Anything that can only be checked on the Mac goes into "Still to verify on the Mac" in
  `NOTES.md` instead of being assumed, and gets a step in `MAC_TRIAL.md`.

## Commands

```bash
uv run pytest
```

```bash
uv run ruff check . && uv run ruff format --check . && uv run pyright
```

```bash
cd web && npm run lint && npm test && npm run build
```

The Python suite runs side by side, one worker for each core (`pytest-xdist`, set in
`pyproject.toml`), and takes about six minutes on four cores. `uv run pytest -n 0` is one
process again (about twenty-three minutes), and `-m "not slow"` skips the test that drives
the third-party libraries.

```bash
scripts/run_checks.sh
```

That runs the new app's five browser checks (`scripts/check_*.js`), each against an app of
its own on generated audio, in a little over two minutes; `scripts/run_checks.sh master rest` runs
only those, and `SHOTS=folder` keeps the screenshots and the app's logs. It needs the front
end's packages and Playwright's Chromium (`cd web && npm ci && npx playwright install
chromium`). The old app's two checks are run by hand, as their headers say.

```bash
uv run masterbench doctor
```

That tries each piece of an install on generated audio and prints a row for each
(`src/masterbench/doctor.py`); the app's "Check this install" runs the same list.

`main` is the branch that holds finished work; changes reach it by pull request.
`.github/workflows/ci.yml` runs the three command groups above and the browser checks on
every pull request and on each push to `main`, on Linux, and the Python suite again on a
macOS runner. GitHub sometimes cancels that macOS job before it starts;
`.github/workflows/retry-macos.yml` asks for it once more, and only then. Both Python jobs run `masterbench doctor` before the tests. When the browser
checks fail, the run keeps their screenshots and the app's logs as `browser-check-shots`.

## Common gotchas

- **Hosted plugins and threads.** Once a plugin has been hosted on a background thread, the
  main thread of the same process can no longer load one. Both apps host plugins on
  background threads, so a test must never reach a real plugin through a request or a job:
  patch `chain.scan_plugins` (as `tests/test_api_rest.py` does), or the plugin tests that
  run later on the main thread fail. The install check scans for plugins too, so a test of
  `POST /api/system/check` puts stand-ins in `doctor.CHECKS` (`tests/test_api.py`).
- **An install check is a function in `doctor.CHECKS` that returns a `Finding`.** One that
  raises becomes a failing row and the rest still run. A warning or a fail carries a line
  of what to do. A check sends nothing, downloads nothing, shows nothing, and never hosts a
  plugin in its own process: `doctor._host` asks a child process, and a test stands that
  in. The checks look for tools with `shutil.which`, which a test patches to hide one.
- **Deliberate errors in the API.** Each class in `errors.ENGINE_ERRORS` is registered with
  the API one by one. A handler for `Exception` is the 500 handler and re-raises, so a
  catch-all turns every deliberate message into "Internal Server Error".
- **Saving settings from the app** rewrites `settings.toml` and drops any comments in it.
- **The watch folder and the MCP server read `settings.toml` once, at start.** A change
  made in the app reaches them only after a restart.
- **The formatter reflows code,** imports above all. Look at the real text before a
  scripted replacement, or it can match nothing and change nothing without saying so.
- **Requests to Claude.** From the app a send needs the hash its preview returned
  (`previewed`), and the engine refuses when the payload no longer matches. What was paid
  is counted from `spend/*.json` in the data root, not from the stored notes: a run keeps
  one `notes.json`, which a second question replaces. A reply that was billed but cannot
  be used gets a record too (`mix_notes.read_reply`, `"usable": false`), so a new kind of
  request reads its reply through that, not through `parse_reply`. On the command line
  `cli._agreed` shows the cost and asks first; a test that sends gives `input="y\n"` or
  `--yes`, and with neither the command ends with status 1.
- **A stem's name is its file's name.** Anything built from stem names for a request to
  Claude has to go through `mix_notes.stem_labels`.
- **`Context.file_url` raises `ValueError` for a path outside the data root,** and that is
  not a deliberate error, so the request ends in a 500. Ask `ctx.inside(path)` first and
  report the file as unavailable, as `pages.listen` does for a reference. Other paths stored
  in run files can still go stale when the data folder moves (FO-6 in `NOTES.md`).
- **A job's result is acted on once, through `useResult`** (`web/src/api/jobs.ts`). The
  older form, an effect such as `if (done) onDone()`, runs on every render unless the
  callback keeps its identity (`useCallback`). No screen uses it any more; a test of
  `useResult` on a screen runs the job twice (`flows.test.tsx`).
- **The index looks after itself.** `index.open_index` fills a new or emptied database from
  the files, and every later open adds the runs it lacks and drops those whose folder is
  gone. A run folder a test writes by hand is indexed at the next open; a run file that
  cannot be read is left out, logged once and tried again a minute later.
- **The iCloud Drive folder is asked for, never stored.** `config.icloud_drive()` reads the
  home folder when called, so a test stays inside its own. A constant set at import would
  point at the real one.
- **A project's folder name keeps letters of any script** (`projects.slugify`): `Café` is
  `café`, where it used to be `caf`.
- **The stems to use are `workflow.preferred(sets)`, never `sets[0]`.**
  `separate.list_sets` returns Logic's sets, then separated ones, each oldest first;
  `preferred` is the newest from Logic, else the newest separated. Release, alternate
  versions and the Compare and Stems routes use it.
- **A preview is as current as what made it.** A streaming preview is rendered again when
  a codec it skipped now has an encoder (ffmpeg is asked each time), and a speaker preview
  when its profile changed (`speakers.digest`). The app's "again" buttons always render.
- **A mix or reference under 3 s, or with nothing above -70 LUFS, is refused**
  (`validate.require_measurable`, an `AudioError`). A test file for either role needs
  three seconds of sound.
- **`audio_io.load` refuses a WAV, AIFF or FLAC that stops before its end,** and reads
  "lossy" from what the file holds, not its name. The app refuses such a file when it is
  uploaded (`audio_io.holds_lossy`, a 422); the command line and the watch folder take it
  and flag it. A test that builds a WAV by hand needs
  sizes in the header that match the file, or 0 or 0xFFFFFFFF for "not known".
- **Kinds given to `sections.build` are markers,** one for each start. They are fitted to
  the audio (`fit_markers`), never guessed over; the ones that do not fit are listed in
  `Sections.dropped`, and a list of another length than the starts raises.
- **A master made with no loudness target can still be turned down.** The 6 dB limiting
  cap holds either way, so `stats["gain_db"]` is below zero when the match came back too
  hot, and the master carries `loudness_held_back`.
- **In the player a drag is `scrub` then `release`, and a jump is `seek`.** Voices fade
  out and stop a moment later (`node.stop(when)`), and are let go on `onended`; a loop
  that ends after a shorter version does plays a silence-padded copy of it. A stand-in for
  the audio context in a test needs `stop(when)`, `onended`, `createBuffer`, and buffers
  with `sampleRate` and `copyToChannel` (`web/src/__tests__/player.test.ts` has them).
- **A command gets its settings from `cli._loaded()`,** which turns
  `config.SettingsError` into one line that names the file. A command that calls
  `config.load_settings()` itself brings the traceback back.
- **The watch folder hears a file each time it is written,** not only when it appears,
  and passes over one whose size and time of writing are as they were when it was handled.
  A test that wants a second analysis has to write the file again.
- **For one track's runs, pass `track` to `index.recent_runs`.** Picking a track out of
  its result afterwards loses the runs that fall behind the limit. The old app still does
  that (FO-33 in `NOTES.md`).
- **An upload's folder comes from `uploads.new_folder`,** and `uploads.sweep` removes what
  is a day old each time the app is made (`create_app`). Younger ones are left: another
  copy of the app may be working on them.
- **A figure measured by the code under test proves little.** A test of a peak or a level
  also reads it with ffmpeg (`ffmpeg_ebur128` in `tests/test_loudness.py`, which prints one
  decimal), and the vocal fixtures are digital silence between notes, so a test of where
  the tuner switches between original and engine needs noise under the take, as
  `test_splices_in_breath_keep_the_original_outside_and_leave_no_hole` has.
- **A run that fails takes back what it put on disk.** `pipeline.analyze` and `master`
  note the project they opened and the run folder they started (`pipeline._Attempt`); on
  any error the folder goes while it has no `run.json`, and so does a bounce that was
  copied in for this run, with a project made for it (`projects.discard_unused`). A test
  that wants to look at a failed run's files finds none, and a new engine entry that writes
  into a project before its `run.json` needs the same.
- **The session in progress is `ctx.session()`.** It opens a new one when the page has
  been quiet for `monitoring.SESSION_GAP_MIN` (30 minutes) and moves `ctx.session_id`
  along, so a route never reads `ctx.session_id` itself.
- **`library.remove` also removes the stems separated from that reference**
  (`library.stems_cache`, `separate.remove_sets`), which makes `references` import
  `stems.separate`. Keep `separate` free of imports from `references`.
- **Tests run side by side, a file to a worker** (`--dist loadfile`). A test can lean on a
  fixture of its own file, never on what a test in another file left behind. Each worker
  keeps the numeric libraries to one thread, and the longest files are handed out first
  (`THREAD_LIMITS` and `LONGEST_FILES` in `tests/conftest.py`). With `-n 0` neither applies.
- **Processes that compile librosa's routines at the same moment crash.** numba keeps the
  compiled code beside librosa, and filling that folder from two processes at once ends in
  a segmentation fault. It shows only where the folder is empty: a new install, CI. Each
  test worker has a folder of its own (`NUMBA_CACHE_DIR`, set in `tests/conftest.py`). The
  tool itself is not protected (FO-53), but `masterbench doctor` analyzes a loop first, and
  the README says to run it before anything else on a new install.
- **What a file's tests all start from is made once** (`shared` in `tests/conftest.py`).
  The module-scoped fixture that fills `shared.paths` ends with `shared.keep()`; a test
  that takes it, directly or through another fixture, gets that folder as its data folder,
  put back as it was kept, so it can change what it likes. A file has one such fixture. A
  test in the same file that takes only `paths` still gets an empty folder of its own.
  Anything module-scoped runs before a test's `isolated_state`: `shared` sets the state
  folder and home itself, and a module-scoped fixture that calls the engine without it
  meets the real ones.
- **A job stops where it reports a stage.** `JobRunner.cancel` marks a running job, and
  the progress function the runner gave its work raises `jobs.Cancelled` at the next
  report below 1.0. `Cancelled` is a `BaseException`: an undo has to catch that
  (`pipeline._Attempt` and `mix_assistant._Attempt` do), and `except Exception` must stay
  the way to carry on after a failure. Work that reports nothing after it has started can
  only be cancelled while it waits, and for that case a route that holds an upload passes
  its `discard` to `submit` (`unused`). New work that writes files over several stages
  needs an undo of its own; one request to Claude reports its stage before the send and
  none after. On a screen, progress is `<Progress of={job} />` with what `useJob` gave.
- **Ctrl-C on the app cancels its jobs first.** A page that follows a job holds a
  connection open until the job ends, and uvicorn waits for its connections before it
  runs any shutdown code. So `api.app.Server.handle_exit` calls `JobRunner.shutdown` at
  the signal, which cancels every open job as Cancel does. Anything started with the app
  that a page can wait on needs the same, or quitting hangs until it is done.
- **A set that is stopped still writes its record.** `batch.run_batch` writes `batch.json`
  with `stopped` and `asked` for the masters that finished, then lets the `Cancelled`
  go on. A record from before 2026-12-09 has neither key, and `batch_view` fills them in.
- **The stems check separates only with a model that is already there.**
  `scripts/run_checks.sh` links `STEM_MODELS=folder` in as the check's models folder (CI,
  from a cache), else copies the machine's own model with the `*.json` lists beside it,
  else prints a SKIP line. Without those lists the separator tries to download them.
- **A browser check waits for what it reads.** The page answers a click a moment later,
  and on CI's runner a longer moment: a value is read through `settled(read, wanted)`, or
  after a `waitFor` on the thing itself, never straight after a heading appears or after a
  fixed sleep. A wait that runs out ends the check with a FAIL line and a screenshot
  (`NAME-stopped.png`). The files a check needs come from `masterbench fixtures --extra`
  (`fixtures.write_extra`), and a new check gets its name and its lines in
  `scripts/run_checks.sh`.
- **"The last bounce" is read from the run files, by `progress.changes`.** It is the
  newest earlier run of the track with another `input_sha256` and no `made_from` in its
  settings, and it is the mix that is compared. A summary or a notification asks through
  `progress.since`, which never raises. Two files are one track only when
  `projects.title_from_filename` gives both the same title, so a test passes `title=` to
  put two fixtures in one track; a later run written by hand needs a later `created_at`
  and its own hash (`rebounce` in `tests/test_changes.py`). A new finding code gets a row
  in `progress._FIGURES`, or it is "as before" whenever both bounces have it.
- **A pragma that takes a lock when a connection opens is not covered by the busy
  timeout.** `db._use_wal` retries the switch to write-ahead mode for that reason; the
  macOS runner found the failure, Linux never did.

## Cycle Workflow Config

Produced by `/setup-cycle` on 2026-11-30, part-way through Phase 10. The file lists were
extended by hand the same day, after slices 10c to 10e: every new file is assigned, two
front-end subsystems were added (Run Screens, Vocal) and two invariants (INV-26, INV-27).
The new app has been the default since that day; what is left of slice 10f is removing the
Gradio UI, which waits for the new app to be used on the Mac. Re-run `/setup-cycle` after
that removal: the boundaries and the rotation deserve a fresh look then. A broad scan ran
on 2026-12-01; its open findings and batch plan are in `NOTES.md` ("Broad scan"), and
INV-17, 18, 19, 21 and 26 were reworded that day after its first batch. Batches 2 to 5
followed by 2026-12-02; INV-03, 04, 05, 06 and 15 were reworded after them. Batches 6 and 7
followed the same day; INV-05, 09, 11, 13 and 14 were reworded after those. Batch 8 came
next; INV-20, 23 and 24 were reworded after it. Batch 9, which changed tests only, closed
the scan's batches that day: INV-07, 13 and 15 gained tests that fail when the rule is
broken, and INV-08 and INV-15 were reworded. On 2026-12-03 six follow-on items were settled
(`NOTES.md`, "Settled after the batches"); INV-18 and INV-23 were reworded and INV-26
gained the command line's test. F44, F35 and FO-41 followed that day; INV-02 was reworded.
R2 of `ROADMAP.md` (faster tests) followed on 2026-12-04; INV-06 was reworded and gained a
test. R1 (the install check, `masterbench doctor`) followed on 2026-12-06: `doctor.py` and
its tests joined Interfaces, S3 was reworded, and no invariant changed. R3 (the browser
checks in CI) followed on 2026-12-07: `scripts/run_checks.sh` joined Shell & Kit, the
checks that INV-24 and INV-25 name now run on every pull request, and no invariant changed.
R6 ("did my fix land?", `progress.changes`) followed the same day: `tests/test_changes.py`
joined Learning Loop, `Since.tsx` and its test joined Run Screens, and no invariant changed.
Step A of R5 (cancelling a job) followed the same day: `cancel.test.tsx` joined Shell &
Kit, S10 was added, and INV-02 and INV-23 were reworded and gained tests. On 2026-12-09,
ahead of the Mac trial, came the survey command (R7 step 1; `survey.py` and its tests
joined Analysis), `MAC_TRIAL.md`, six follow-on items and three decisions (`NOTES.md`,
"Before the Mac trial"): `retry-macos.yml` joined Core & Storage, S11 was added, INV-23
was reworded, and INV-02 and INV-23 each gained a test.

### Test Command
uv run pytest && (cd web && npm run lint && npm test && npm run build)

### Health Dimensions
Audio Correctness & Loudness Compliance, Analysis Accuracy, Vocal Processing Quality, Reference & Target Fidelity, Data Integrity & Reproducibility, Privacy & Local-Only Guarantees, Error Handling & Failure Clarity, Test Quality & Fixture Realism, Performance & Resource Use, Interface Parity, UI/UX & Accessibility, Learning-Loop Effectiveness, Platform & Dependency Robustness, Documentation Truthfulness & Maintainability

### Horizontal (Axis B) Categories
Silent Degradation Posture | Every fallback to a worse result is reported to the user, never hidden
Numerical & Alignment Drift | Gain maths, resampling, dither, latency and sample alignment stay exact across stages
Parallel Source-of-Truth Drift | Files vs index, API shapes vs TypeScript types, old vs new player, duplicated error lists, docs vs code
Unverified-on-Target Gaps | Anything checkable only on the Mac, with real audio, plugins or the live API is listed, not assumed
Local-Only Boundary Integrity | Every path by which data could leave the machine or an outsider could reach in is guarded and tested
Test Coverage Quality | Tests would fail if the behaviour broke, including control cases

### Subsystems
Core & Storage:
  pyproject.toml, .gitignore, .python-version, .github/workflows/ci.yml, .github/workflows/retry-macos.yml, src/masterbench/__init__.py, src/masterbench/config.py, src/masterbench/audio_io.py, src/masterbench/projects.py, src/masterbench/db.py, src/masterbench/index.py, src/masterbench/errors.py, src/masterbench/notify.py, src/masterbench/fixtures.py, src/masterbench/migrations/__init__.py, src/masterbench/migrations/001_init.sql, src/masterbench/migrations/002_analysis_identity.sql, src/masterbench/migrations/003_timed_flags.sql, src/masterbench/migrations/004_song_shape.sql, src/masterbench/migrations/005_vocal_reports.sql, scripts/verify_stack.py, tests/conftest.py, tests/test_audio_io.py, tests/test_config.py, tests/test_db.py, tests/test_projects.py, tests/test_fixtures.py, tests/test_spike.py, tests/test_index.py
Analysis:
  src/masterbench/analysis/__init__.py, src/masterbench/analysis/compare.py, src/masterbench/analysis/detectors.py, src/masterbench/analysis/flags.py, src/masterbench/analysis/loudness.py, src/masterbench/analysis/lowend.py, src/masterbench/analysis/musical.py, src/masterbench/analysis/report.py, src/masterbench/analysis/sections.py, src/masterbench/analysis/spectrum.py, src/masterbench/analysis/stereo.py, src/masterbench/validate.py, src/masterbench/track.py, src/masterbench/survey.py, tests/test_survey.py, tests/test_loudness.py, tests/test_spectrum_stereo.py, tests/test_musical.py, tests/test_sections.py, tests/test_detectors.py, tests/test_lowend.py, tests/test_track.py, tests/test_validate.py
Mastering & Release:
  src/masterbench/master/__init__.py, src/masterbench/master/chain.py, src/masterbench/master/curve_match.py, src/masterbench/master/limiter.py, src/masterbench/master/matchering_engine.py, src/masterbench/master/pipeline.py, src/masterbench/master/presets.py, src/masterbench/master/presets/gentle-glue.toml, src/masterbench/master/presets/streaming-safe.toml, src/masterbench/master/presets/warm.toml, src/masterbench/batch.py, src/masterbench/release/__init__.py, src/masterbench/release/versions.py, tests/test_limiter.py, tests/test_pipeline.py, tests/test_chain.py, tests/test_curves.py, tests/test_batch.py, tests/test_versions.py
References:
  src/masterbench/references/__init__.py, src/masterbench/references/library.py, src/masterbench/references/quality.py, src/masterbench/references/suggest.py, src/masterbench/references/target_curve.py, tests/test_references.py, tests/test_reference_quality.py, tests/test_auto_reference.py
Stems & Previews:
  src/masterbench/stems/__init__.py, src/masterbench/stems/rebalance.py, src/masterbench/stems/separate.py, src/masterbench/stems/stem_analysis.py, src/masterbench/stems/workflow.py, src/masterbench/preview/__init__.py, src/masterbench/preview/speakers.py, src/masterbench/preview/streaming.py, src/masterbench/preview/speakers/car.toml, src/masterbench/preview/speakers/club.toml, src/masterbench/preview/speakers/earbuds.toml, src/masterbench/preview/speakers/laptop.toml, src/masterbench/preview/speakers/mono.toml, src/masterbench/preview/speakers/phone.toml, tests/test_stems.py, tests/test_streaming.py, tests/test_speakers.py
Vocal Tuning:
  src/masterbench/vocal/__init__.py, src/masterbench/vocal/scales.py, src/masterbench/vocal/pitch_track.py, src/masterbench/vocal/pitch_report.py, src/masterbench/vocal/tuning.py, src/masterbench/vocal/engines.py, src/masterbench/vocal/presets.py, src/masterbench/vocal/presets/hard-tune.toml, src/masterbench/vocal/presets/natural.toml, src/masterbench/vocal/presets/tight.toml, src/masterbench/vocal/workflow.py, tests/test_pitch.py, tests/test_tuning.py, tests/test_vocal_workflow.py
Vocal Mix Assistant:
  src/masterbench/vocal/dynamics.py, src/masterbench/vocal/mix_assistant.py, src/masterbench/vocal/chains/aggressive.toml, src/masterbench/vocal/chains/gentle.toml, src/masterbench/vocal/chains/modern-rap.toml, tests/test_vocal_mix.py
Learning Loop:
  src/masterbench/notes/__init__.py, src/masterbench/notes/mix_notes.py, src/masterbench/notes/trends.py, src/masterbench/notes/prompt.md, src/masterbench/notes/trends_prompt.md, src/masterbench/progress.py, src/masterbench/monitoring.py, src/masterbench/blind.py, tests/test_notes.py, tests/test_habits.py, tests/test_progress.py, tests/test_changes.py, tests/test_monitoring.py
Interfaces:
  src/masterbench/cli.py, src/masterbench/doctor.py, src/masterbench/mcp_server.py, src/masterbench/watch.py, src/masterbench/summary.py, src/masterbench/views.py, quick_action/README.md, quick_action/master-with-masterbench.sh, tests/test_cli.py, tests/test_doctor.py, tests/test_mcp.py, tests/test_watch.py
App API:
  src/masterbench/api/__init__.py, src/masterbench/api/app.py, src/masterbench/api/context.py, src/masterbench/api/frontend.py, src/masterbench/api/jobs.py, src/masterbench/api/routes/__init__.py, src/masterbench/api/routes/files.py, src/masterbench/api/routes/jobs.py, src/masterbench/api/routes/runs.py, src/masterbench/api/routes/session.py, src/masterbench/api/routes/system.py, tests/test_api.py, tests/test_api_runs.py, src/masterbench/api/pages.py, src/masterbench/api/uploads.py, src/masterbench/api/routes/analysis.py, src/masterbench/api/routes/compare.py, src/masterbench/api/routes/library.py, src/masterbench/api/routes/progress.py, src/masterbench/api/routes/release.py, src/masterbench/api/routes/settings.py, src/masterbench/api/routes/stems.py, src/masterbench/api/routes/vocal.py, tests/test_api_screens.py, tests/test_api_stems_vocal.py, tests/test_api_rest.py
App Front End: Shell & Kit:
  web/package.json, web/package-lock.json, web/vite.config.ts, web/tsconfig.json, web/tsconfig.app.json, web/tsconfig.node.json, web/.oxlintrc.json, web/.gitignore, web/index.html, web/public/favicon.svg, web/src/main.tsx, web/src/App.tsx, web/src/theme.ts, web/src/api/client.ts, web/src/api/jobs.ts, web/src/api/types.ts, web/src/shell/Nav.tsx, web/src/shell/Nav.module.css, web/src/shell/SessionProvider.tsx, web/src/shell/Shell.tsx, web/src/shell/Shell.module.css, web/src/shell/meter.ts, web/src/shell/sections.ts, web/src/shell/sessionContext.ts, web/src/styles/base.css, web/src/styles/tokens.css, web/src/ui/Button.tsx, web/src/ui/Button.module.css, web/src/ui/Panel.tsx, web/src/ui/Panel.module.css, web/src/ui/Progress.tsx, web/src/ui/Progress.module.css, web/src/ui/ScreenHeader.tsx, web/src/ui/ScreenHeader.module.css, web/src/ui/Segments.tsx, web/src/ui/Segments.module.css, web/src/screens/Settings.tsx, web/src/screens/Settings.module.css, web/src/__tests__/jobs.test.ts, web/src/__tests__/shell.test.tsx, web/src/__tests__/claude.test.tsx, web/src/__tests__/cancel.test.tsx, scripts/check_app.js, scripts/run_checks.sh, web/src/ui/AskClaude.tsx, web/src/ui/Fields.module.css, web/src/run/currentRun.ts, web/src/run/RunPicker.tsx, web/src/run/RunPicker.module.css, web/src/run/NoRun.tsx, web/src/settings/panels.tsx, web/src/ui/ErrorBoundary.tsx, web/src/__tests__/failures.test.tsx, web/src/__tests__/fakeServer.ts
App Front End: Master & Player:
  web/src/player/engine.ts, web/src/player/levels.ts, web/src/player/usePlayer.ts, web/src/player/Waveform.tsx, web/src/player/Waveform.module.css, web/src/player/PlayerPanel.tsx, web/src/player/PlayerPanel.module.css, web/src/master/BounceForm.tsx, web/src/master/BounceForm.module.css, web/src/master/panels.tsx, web/src/master/panels.module.css, web/src/master/words.ts, web/src/screens/Master.tsx, web/src/screens/Master.module.css, web/src/__tests__/player.test.ts, web/src/__tests__/master.test.ts, scripts/check_master.js
App Front End: Run Screens:
  web/src/screens/Compare.tsx, web/src/screens/Compare.module.css, web/src/screens/Analyze.tsx, web/src/analyze/chart.ts, web/src/analyze/Spectrum.tsx, web/src/analyze/Spectrum.module.css, web/src/analyze/panels.tsx, web/src/analyze/panels.module.css, web/src/analyze/MixNotes.tsx, web/src/analyze/MixNotes.module.css, web/src/analyze/Since.tsx, web/src/analyze/Since.module.css, web/src/screens/Stems.tsx, web/src/screens/Stems.module.css, web/src/screens/Batch.tsx, web/src/screens/Release.tsx, web/src/screens/Release.module.css, web/src/screens/Progress.tsx, web/src/screens/Progress.module.css, web/src/screens/Library.tsx, web/src/screens/Library.module.css, web/src/__tests__/chart.test.ts, web/src/__tests__/flows.test.tsx, web/src/__tests__/since.test.tsx, scripts/check_screens.js, scripts/check_rest.js
App Front End: Vocal:
  web/src/screens/Vocal.tsx, web/src/screens/Vocal.module.css, web/src/screens/VocalMix.tsx, web/src/screens/VocalMix.module.css, web/src/vocal/notes.ts, web/src/vocal/NoteEditor.tsx, web/src/vocal/NoteEditor.module.css, web/src/vocal/Tabs.tsx, web/src/vocal/Tabs.module.css, web/src/__tests__/notes.test.ts, scripts/check_vocal_stems.js
Gradio UI:
  src/masterbench/ui/__init__.py, src/masterbench/ui/app.py, src/masterbench/ui/vocal_tab.py, src/masterbench/ui/player.py, src/masterbench/ui/charts.py, src/masterbench/ui/ab_player.js, src/masterbench/ui/pitch_editor.js, tests/test_ui.py, scripts/check_player.js, scripts/check_vocal.js

### Invariant Library
INV-01 | No audio file is tracked in the repository; test audio is generated at test time | Subsystem: Core & Storage | Verify: `git ls-files` shows no .wav/.aif/.aiff/.flac/.mp3/.m4a/.aac/.ogg/.opus; .gitignore lists them
INV-02 | An input bounce is copied into its project and never modified or overwritten; a different file with the same name gets a hash-suffixed name; a run that fails or is cancelled takes back only what it added itself (its run folder, a copy made for it, a project made for it, a vocal mix's parts), and nothing once the run is whole | Subsystem: Core & Storage | Verify: tests/test_projects.py::test_a_new_bounce_with_the_same_name_never_overwrites, ::test_open_project_stores_the_bounce_once; tests/test_pipeline.py::test_a_run_that_fails_leaves_nothing_behind; tests/test_api_runs.py::test_a_cancelled_master_stops_at_its_next_stage_and_leaves_no_file; tests/test_vocal_mix.py::test_a_mix_that_is_stopped_takes_back_what_it_wrote; tests/test_stems.py::test_a_rebalance_whose_master_stops_takes_its_mix_back
INV-03 | JSON files on disk are the source of truth; deleting the database and reindexing restores the same index, a new or emptied index fills itself when opened, and every open brings it level with the run folders | Subsystem: Core & Storage | Verify: tests/test_pipeline.py::test_deleting_the_database_and_reindexing_restores_it; tests/test_notes.py::test_notes_are_indexed_and_survive_reindex; tests/test_index.py::test_a_fill_that_does_not_finish_is_done_again, ::test_a_run_that_was_saved_but_not_indexed_is_caught_up
INV-04 | When the data root is in a synced folder (iCloud Drive, Dropbox, OneDrive, Google Drive, Documents or Desktop where iCloud Drive exists, or a link into one), the SQLite index lives in the local state folder, never in the data root | Subsystem: Core & Storage | Verify: tests/test_config.py::test_index_stays_local_when_the_data_root_is_synced, ::test_a_data_root_reached_through_a_link_or_in_documents_counts_as_synced
INV-05 | Migrations are numbered contiguously from 1, each applied once in a transaction, also when connections open a new database together; a database newer than the code is refused | Subsystem: Core & Storage | Verify: tests/test_db.py::test_migrations_are_contiguous_from_one, ::test_failed_migration_rolls_back, ::test_connections_opening_a_new_database_together_do_not_collide, ::test_opening_waits_for_a_connection_that_is_opening_or_closing, ::test_database_newer_than_code_is_refused
INV-06 | Tests never read or write the real machine's state folder, data-root pointer or iCloud Drive | Subsystem: Core & Storage | Verify: tests/conftest.py `isolated_state` is autouse and sets MASTERBENCH_STATE and HOME, and `shared` sets both for what is made before any test's own; tests/test_fixtures.py::test_what_fills_a_shared_folder_is_kept_from_the_real_state_and_home; config.icloud_drive() reads the home folder when called
INV-07 | The 16-bit export is TPDF-dithered by this project's own code; Matchering's 16-bit output is not used | Subsystem: Core & Storage | Verify: tests/test_audio_io.py::test_16_bit_export_is_tpdf_dithered_and_repeatable, ::test_16_bit_dither_is_triangular_whatever_the_level
INV-08 | Every master's true peak is at or under the ceiling, on this project's meter and on ffmpeg's, in the 16-bit file too: the project's limiter always runs last, only turns down, and links gain across channels | Subsystem: Mastering & Release | Verify: tests/test_limiter.py::test_ceiling_is_never_exceeded, ::test_limiting_only_ever_turns_down; tests/test_pipeline.py::test_master_hits_the_streaming_target
INV-09 | A loudness needing more than 6 dB of limiting is not chased, whether it is a target or, with no target, the level the match gave; the shortfall is reported | Subsystem: Mastering & Release | Verify: tests/test_limiter.py::test_finalize_refuses_to_crush_for_an_unreachable_target, ::test_finalize_without_a_target_still_refuses_to_crush; tests/test_pipeline.py::test_louder_target_is_reported_honestly, ::test_keeping_the_reference_loudness_stops_at_the_limiting_cap
INV-10 | The same input, settings and library versions give the same master, and run.json records what is needed to reproduce it | Subsystem: Mastering & Release | Verify: tests/test_pipeline.py::test_same_input_and_settings_give_the_same_master, ::test_run_manifest_records_what_is_needed_to_reproduce
INV-11 | Alternate versions get the master's processing and are made from what the master was made of (a rebalance's stems as rebalanced, a vocal mix's own parts, else the newest stem set unless one is named); how closely they add up to the master, and the stems to the mix, are each graded (good at -25 dB or better, warning to -15 dB, problem above); versions are never stored as runs | Subsystem: Mastering & Release | Verify: tests/test_versions.py::test_matchering_master_is_reproduced_on_the_parts, ::test_versions_are_stored_beside_the_project, ::test_the_sum_and_the_stems_are_each_graded_good_warning_or_problem, ::test_the_newest_stems_are_used_and_an_older_set_can_be_named, ::test_versions_of_a_rebalanced_master_come_from_the_stems_as_rebalanced
INV-12 | Integrated loudness agrees with ffmpeg ebur128 within 0.1 LU on the fixtures | Subsystem: Analysis | Verify: tests/test_loudness.py
INV-13 | A named reference always wins over the automatic pick and over the genre default, in curve mode too; references badged poor are passed over while a sound one exists; `auto` and `default` cannot be reference names | Subsystem: References | Verify: tests/test_auto_reference.py::test_auto_specs_and_reserved_names, ::test_choice_handles_small_and_doubtful_banks, ::test_named_and_default_references_behave_as_before, ::test_a_named_reference_wins_over_the_default_and_over_the_automatic_pick; tests/test_curves.py::test_curve_mode_compares_with_the_reference_that_was_named
INV-14 | A stem set is equal-length float WAVs at the mix's rate and level, whether separated or imported; an import that is refused leaves any earlier set as it was; model weights live in the state folder, never the data root | Subsystem: Stems & Previews | Verify: tests/test_stems.py::test_separation_keeps_rate_length_and_level, ::test_logic_stems_import_as_an_aligned_set, ::test_a_refused_import_leaves_the_earlier_set_as_it_was, ::test_stems_at_another_rate_than_the_bounce_are_refused; stems/separate.py models folder uses config.state_dir()
INV-15 | A tuned vocal has the input's length, rate, channels and start, and every sample outside the corrected stretches is identical to the input (a stretch is a sung run with 20 ms of room each side, and runs closer together than 60 ms are one stretch); a note left alone gets no pitch correction, though inside a corrected phrase the engine still passes over its samples (F42, open); Rubber Band's latency is measured, not assumed | Subsystem: Vocal Tuning | Verify: tests/test_tuning.py::test_output_has_the_same_length_start_and_level, ::test_nothing_to_correct_returns_the_input, ::test_splices_in_breath_keep_the_original_outside_and_leave_no_hole, ::test_a_note_left_alone_in_a_phrase_is_not_moved_by_the_note_before_it, ::test_rubberband_latency_is_measured_not_assumed
INV-16 | The vocal mix holds the vocal-to-instrumental level within 1 dB of target in every sung section, and its mastered result is an ordinary run that records its settings under made_from | Subsystem: Vocal Mix Assistant | Verify: tests/test_vocal_mix.py
INV-17 | AI requests carry measurements and labels only: no audio, file paths, file names or hashes; a stem is named by its role, never by the file it came from | Subsystem: Learning Loop | Verify: tests/test_notes.py::test_payload_is_measurements_and_labels_only, ::test_no_file_name_reaches_the_payload; tests/test_vocal_mix.py::test_one_click_gives_a_mastered_track_with_analysis_and_notes
INV-18 | No AI request is sent once it would pass the monthly cap unless forced; every paid request counts toward the cap from a record of its own (spend/), whatever later happens to its answer, a reply that cannot be used included (cut off, not valid JSON, declined where the API bills for it); a request that was not billed stores nothing, and no unusable reply is stored as an answer | Subsystem: Learning Loop | Verify: tests/test_notes.py::test_monthly_cap_blocks_before_anything_is_sent, ::test_every_paid_request_counts_toward_the_cap, ::test_failed_requests_save_nothing, ::test_a_reply_that_was_billed_but_cannot_be_used_counts_toward_the_cap; tests/test_habits.py::test_a_trend_summary_that_was_cut_off_is_still_counted_as_spent
INV-19 | The MCP server is read-only unless mcp_allow_writes is true, and reads only files under the data root or mcp_allowed_dirs, a reference named as a file included | Subsystem: Interfaces | Verify: tests/test_mcp.py::test_read_only_by_default_and_limited_to_allowed_folders, ::test_writing_tools_when_allowed
INV-20 | The watch folder only analyzes unless watch_auto_master is on, waits for a file to stop growing before reading it, and analyzes a bounce written over an earlier one of the same name | Subsystem: Interfaces | Verify: tests/test_watch.py::test_auto_master_is_opt_in_and_needs_a_default_reference, ::test_wait_until_stable_outlasts_a_chunked_write, ::test_a_bounce_written_over_an_earlier_one_is_analyzed_too
INV-21 | Local servers bind to 127.0.0.1 only, and the API refuses any request that names another host, carries another origin, or is marked by the browser as coming from another site (following a link to one of the app's pages excepted) | Subsystem: App API | Verify: tests/test_api.py::test_requests_from_other_sites_and_hosts_are_refused; api/app.py `serve` and ui/app.py `launch` pass host 127.0.0.1
INV-22 | The API serves only audio files that resolve inside the data root: no traversal, no symlink escape, no non-audio file | Subsystem: App API | Verify: tests/test_api.py::test_files_outside_the_data_root_are_refused
INV-23 | Only lossless uploads are accepted, by what the file holds as well as by its name, an upload is removed when its job ends either way or is cancelled before it ran, one left by an app that stopped is removed at a later start once it is a day old, heavy jobs run one at a time in order, a job asked to stop ends at its next stage as cancelled and not as failed, closing the app asks every open job to stop, and deliberate engine errors reach the user as written | Subsystem: App API | Verify: tests/test_api_runs.py::test_a_failed_master_says_why_and_leaves_no_upload, ::test_bad_requests_are_refused_before_any_work; tests/test_api_stems_vocal.py::test_logic_stems_are_imported_measured_and_rebalanced; tests/test_api.py::test_jobs_run_one_at_a_time_in_order, ::test_expected_errors_are_shown_as_written_and_bugs_are_marked, ::test_uploads_left_by_an_app_that_stopped_are_removed_at_the_next_start, ::test_a_running_job_stops_at_its_next_stage_and_a_waiting_one_is_taken_out, ::test_closing_the_app_stops_the_running_job_and_takes_out_the_waiting_one; tests/test_api_runs.py::test_a_job_cancelled_while_it_waits_never_runs_and_its_upload_goes
INV-24 | With matching on, the player turns every version down to the quietest and boosts none; switching version neither restarts playback nor moves the playhead; one set of voices plays at a time, on one clock, however Play is pressed and wherever a loop ends | Subsystem: App Front End: Master & Player | Verify: web/src/__tests__/player.test.ts ("matching turns every source down...", "switching keeps every node running...", "a second Play while the audio is still starting...", "a loop past a shorter version's end..."); scripts/check_master.js
INV-25 | The app's page makes no request to any host but its own | Subsystem: App Front End: Shell & Kit | Verify: scripts/check_app.js and scripts/check_master.js "no requests to other hosts"
INV-26 | A request to Claude from the app is two steps: a preview that sends nothing and returns the exact payload, its cost and its hash, then a send that must carry that hash and is refused when what would be sent is no longer that payload; no screen sends in one step, and a command that sends shows the cost and asks first unless told --yes | Subsystem: App API | Verify: tests/test_cli.py::test_batch_and_notes_from_the_command_line; tests/test_api_screens.py::test_notes_show_what_would_be_sent_before_anything_is, ::test_notes_past_the_cap_are_refused; tests/test_api_rest.py::test_progress_gathers_tracks_tests_and_a_trend_summary; tests/test_notes.py::test_a_send_must_be_the_payload_that_was_previewed; web/src/__tests__/claude.test.tsx
INV-27 | A setting changed in the app is written to settings.toml only after it validates, and settings the file did not name stay unnamed | Subsystem: App API | Verify: tests/test_api_rest.py::test_settings_round_trip_through_the_file

### Policy Configuration
Policy threshold: 5/10
Consecutive cycles: 2

### Seams Audit Cadence
every 4 subsystem cycles

### Regression Scenarios
S1 | Master a bounce in the new app | Subsystem: App Front End: Master & Player
  Steps:
    - uv run masterbench ui
    - Drop a WAV on the Master screen, keep the default genre and reference, press Master
  Expected: progress stages appear; the result opens with Mix, Master and Reference in the player and a loudness panel near the target
S2 | Compare by ear at one level | Subsystem: App Front End: Master & Player
  Steps:
    - On a result, press play, then keys 1, 2, 3
    - Turn Match loudness off and on; run a blind test and reveal
  Expected: no click or level jump when switching with matching on; the playhead keeps moving; the blind test saves and names the winner
S3 | Shell and Settings look right in both themes | Subsystem: App Front End: Shell & Kit
  Steps:
    - Open Settings; switch Night and Day; run "Check this install"
    - Narrow the window to phone width
  Expected: text is readable in both themes; the check ends with a row for each piece and none says "Fails"; nothing scrolls sideways
S4 | The old app still opens | Subsystem: Gradio UI
  Steps:
    - uv run masterbench ui --classic
    - Open each tab once
  Expected: every tab renders without an error banner
S5 | Master from the command line | Subsystem: Interfaces
  Steps:
    - uv run masterbench master FILE --genre hip-hop
  Expected: a run summary with loudness near -14 LUFS and true peak at or under -1 dBTP; 24-bit and 16-bit files exist
S6 | Watch folder analyzes a dropped bounce | Subsystem: Interfaces
  Steps:
    - uv run masterbench watch
    - Copy a bounce into Inbox/hip-hop
  Expected: one analysis run appears and a notification is shown; nothing is mastered unless watch_auto_master is on
S7 | Tune a vocal in the new app | Subsystem: App Front End: Vocal
  Steps:
    - Open Vocal, bring in a dry vocal, press Check pitch
    - Click one note to leave it alone, then press Tune and play original against tuned
  Expected: the notes are drawn with sung line and target bar; the edited note is left alone; the tuned file starts and ends with the original
S8 | Library and Settings changes stick | Subsystem: App Front End: Run Screens
  Steps:
    - In Library, add a reference, make it the default, and build the genre's curve
    - In Settings, change the loudness target, reload the page
  Expected: the reference list, default and curve update without a reload; the new target is still there after one
S9 | A second bounce says what changed | Subsystem: App Front End: Run Screens
  Steps:
    - Master a bounce, then drop a second bounce of the same song (same name, or a take suffix such as " v2")
    - Open Analyze for the second run; with a third bounce in, pick the first under "Compare with"
  Expected: "Since the last bounce" appears above the findings on both screens without a click, with what was cleared, what is new and the bounce it was compared with; a first bounce shows no panel
S10 | Cancel a master | Subsystem: App Front End: Shell & Kit
  Steps:
    - Drop a WAV on the Master screen, press Master, then Cancel while the bar moves
    - Press Master again and let it finish
  Expected: the bar says "Stopping after" and then "Cancelled after" a stage, with no error; nothing new is under Recent; the second master finishes as usual
S11 | Quit while a master runs | Subsystem: App API
  Steps:
    - uv run masterbench ui
    - Drop a WAV on the Master screen, press Master, then Ctrl-C in the terminal while the bar moves
    - Start the app again and look under Recent
  Expected: the terminal names the job and says it stops when the stage is done; the prompt returns within that stage; nothing new is under Recent

### Frozen Subsystems
- Gradio UI — replaced by App API and the App Front End subsystems; since 2026-11-30 it is only reachable as `masterbench ui --classic`, kept as a fallback until the new app has run on the Mac; unfreeze only if the new app cannot be used there; to be deleted at the end of slice 10f
