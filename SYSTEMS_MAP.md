# Systems map

Produced by `/systems-map` on 2026-11-30, from the code at commit `ef08e6f` on `main`:
93 Python modules (about 18,000 lines) and the `web/` front end. Import figures come from
parsing every module's imports. This is a snapshot: redo it after the old Gradio UI is
removed, or when a package is added or split.

It maps the architecture only. It makes no judgement and no recommendation.

## 1. Entry points and structure

| Entry | Where | What it starts |
|---|---|---|
| `masterbench` command | `pyproject.toml` → `cli.py` | A Typer app with five sub-apps (`ref`, `preset`, `stems`, `curve`, `vocal`). Most commands run once and exit. |
| `masterbench ui` | `cli.py` → `api/frontend.py`, `api/app.py` | Builds `web/` if stale, then uvicorn on `127.0.0.1:ui_port` (7860). Ctrl-C asks the job runner to stop its jobs before the server closes (`api.app.Server`). |
| `masterbench ui --classic` | `cli.py` → `ui/app.py` | The old Gradio app on `ui_port + 1`. |
| `masterbench watch` | `cli.py` → `watch.py` | A watchdog observer over `Inbox/<genre>/`. |
| `masterbench mcp` | `cli.py` → `mcp_server.py` | An MCP server over stdio. |
| `masterbench doctor` | `cli.py` → `doctor.py` | The install check: fifteen checks on generated audio, a row for each. The app's "Check this install" runs the same list as a job. Plugins are hosted in child processes (`python -m masterbench.doctor`). |
| `masterbench survey FOLDER` | `cli.py` → `survey.py` | Measures every song under a folder with `pipeline.measure`, stores nothing, and writes one file of numbers: how often each warning fired and where the songs lie against nine thresholds. |
| Finder Quick Action | `quick_action/master-with-masterbench.sh` | Calls the command line. |
| Browser | `web/index.html` → `main.tsx` → `App.tsx` | Eleven routes, one screen each. |

- **Route registration:** `create_app` adds the `LocalOnly` guard, registers each deliberate
  error class, then includes thirteen routers under `/api`. After those it mounts `/assets`
  and a catch-all that serves `index.html`.
- **Build:** `npm run build` (`tsc -b && vite build`) writes `web/dist`; `api/frontend.py`
  runs it when sources are newer.
- **Deploy:** there is none; the app runs on one machine. `.github/workflows/ci.yml` runs
  the Python and front-end checks, and the browser checks through `scripts/run_checks.sh`;
  `retry-macos.yml` re-runs the macOS job once when GitHub cancelled it before it started.
- **Top-level folders:** `src/masterbench` (engine and interfaces), `web` (front end),
  `tests`, `scripts` (stack spike and browser checks), `quick_action`, `.claude/commands`.

## 2. Modules and startup assumptions

| Module | Responsibility |
|---|---|
| `config` | Data root, state folder, `Paths`, `Settings`, thresholds, band tables, settings load and save |
| `audio_io` | Load, save with dither, hashing, audio-file test |
| `projects` | Project and run folders, `run.json`, overrides |
| `db`, `index` | SQLite migrations; the rebuildable index over the JSON files |
| `analysis/`, `validate`, `track` | Measurements, detectors, sections, flags, the `AnalysisReport` |
| `master/` | Chains and plugins, reference and curve matching, limiter, the pipeline |
| `references/` | Reference library, quality badges, automatic pick, target curves |
| `stems/`, `preview/` | Separation and import, rebalance; codec and speaker previews |
| `vocal/` | Pitch tracking, tuning engines, presets; the vocal mix assistant |
| `notes/`, `progress`, `monitoring`, `blind` | Requests to Claude, trends, what a bounce changed since the last, sessions, blind tests |
| `summary`, `views`, `errors`, `notify` | Text summaries, plain-data views, the deliberate-error list, notifications |
| `api/` | App server: guard, context, job runner, uploads, front-end build, routes |
| `cli`, `watch`, `mcp_server`, `ui/` | The other interfaces |
| `web/src` | `api` (client, job follower, types), `ui` kit, `shell`, `player`, `run`, feature folders, `screens` |

Startup assumptions:

- **Environment:** `MASTERBENCH_HOME` (data root), `MASTERBENCH_STATE` (state folder),
  `XDG_STATE_HOME` off macOS, `ANTHROPIC_API_KEY`. `MASTERBENCH_API` is read only by the
  Vite dev server.
- **Data root order:** the variable, then the pointer file `<state>/home`, then
  `~/MasterBench`.
- **Settings:** loaded once per process by the command that starts it (`cli._loaded`,
  which ends the command with one line when the file cannot be used). Only the app swaps
  them after a save.
- **Index:** opened per use. Every open runs migrations (each under a write lock), fills a
  new or emptied database from the files, and otherwise adds the runs it lacks and drops
  those whose folder is gone.
- **Shared state:** the app has one `Context` on `app.state`, holding the job runner (one
  worker thread), the session id and the separator. The only module-level cache is
  `vocal.engines.rubberband_latency`.
- **Outside programs:** ffmpeg, Rubber Band, `osascript` or `terminal-notifier`, `security`
  (Keychain), Node and npm. Model weights live in `<state>/models`.
- **Order:** `create_app` and `watch` both call `paths.ensure()`, so neither needs
  `masterbench init` first. `create_app` also removes uploads a day old or older, left by
  an app that stopped mid-job.

## 3. Data flow: three paths

### A. Master a bounce from the app

1. `BounceForm` posts a multipart form to `POST /api/master`. `LocalOnly` checks Host and
   Origin first.
2. The route validates, stages the upload in `<data root>/uploads/<id>/`, builds
   `MasterOptions`, and submits a job. It returns 202 with the job.
3. The page follows `GET /api/jobs/{id}/events` through `EventSource`. Its Cancel button
   posts to `/api/jobs/{id}/cancel`: a waiting job is taken out, a running one stops at
   its next stage and `pipeline` takes back what it wrote. Ctrl-C in the terminal does
   the same to every open job (`JobRunner.shutdown`, called from `Server.handle_exit`),
   so the page's event stream ends and the server can close.
4. On the worker thread, `pipeline.master`:
   1. copies the bounce into the project (`projects.open_project`) and measures it; a
      mix too short or too quiet to measure is refused here;
   2. runs the pre-chain, then matches to the reference or curve, then the post-chain;
   3. sets loudness and limits (`limiter.finalize`);
   4. writes `master_24.wav` and `master_16.wav`;
   5. analyzes the master and compares both with the reference or curve;
   6. writes `run.json` and the reports, then indexes the run.
5. The upload folder is discarded whether the job succeeds, fails or is cancelled.
6. The page loads `GET /api/runs/{id}`, and the player fetches each version from
   `/api/files/...`, which serves only audio inside the data root. `GET
   /api/runs/{id}/changes` (`progress.changes`) fills "Since the last bounce" from the run
   files of the track's earlier bounce.

Audio is transformed in step 4 only. It persists as files in the project; the index holds a
copy of the facts.

### B. A bounce dropped in the watch folder

1. The observer sees a file appear or be written again; `wait_until_stable` waits for it
   to stop growing. A file as it was when last handled (size, time of writing) goes no
   further.
2. `process_file` hashes it and asks the index whether that content was already analyzed.
3. It takes the genre from the subfolder and runs `pipeline.analyze`. It calls
   `pipeline.master` only when `watch_auto_master` is on and the genre has a default
   reference.
4. `notify` shows a notification whose link is `http://127.0.0.1:<ui_port>/?run=<id>`.

This is the same pipeline and the same files as path A, with no request and no job runner.

### C. A request to Claude (the only outbound path)

There is no sign-in; the boundary inward is `LocalOnly` and the boundary outward is this
path.

1. `POST /api/runs/{id}/notes/preview` builds the payload from the stored reports,
   estimates the cost and sends nothing. It returns the payload and its hash.
2. `POST /api/runs/{id}/notes` must carry that hash; it submits a job that calls
   `mix_notes.generate`.
3. `generate` rebuilds the payload and hashes it with the model and prompt version. If the
   hash is not the previewed one, nothing is sent. A stored answer with that hash is
   reused at no cost.
4. Otherwise it checks the monthly cap, finds a key (variable, Keychain, then SDK profile),
   and calls the API.
5. The reply is written to `notes.json` and `notes.md` in the run folder, what it cost to a
   file of its own in `spend/`, and the notes are indexed. A reply that cannot be used
   (cut off, not valid JSON, declined) is not stored, but what it cost still is.

From the command line (`masterbench notes`, `trends`, `vocal mix --notes`) there is no
hash: the command shows the cost and asks before step 4, unless given `--yes`.

(Steps 1 to 3 and 5 as changed on 2026-12-01, after the map was drawn; the last sentence
of step 5 and the command line's question on 2026-12-03.)

## 4. Dependency map

Most depended-on modules (number of modules importing each):

| Module | Importers |
|---|---|
| `config` | 47 |
| `audio_io` | 26 |
| `master.pipeline` | 23 |
| `projects` | 22 |
| `analysis.flags` | 18 |
| `analysis.loudness` | 17 |
| `references.library` | 17 |
| `analysis.report` | 16 |
| `api.context` | 15 |
| `stems.separate` | 14 |
| `index` | 13 |

Widest importers: `cli` (37 modules), `ui.app` (29), `api.app` (18), `ui.vocal_tab` (18),
`vocal.mix_assistant` (17), `summary` (15), `errors` (15), `master.pipeline` (14).

Layers, bottom to top:

```
config, audio_io, db
analysis (+ validate)      ← imports config, audio_io
projects                   ← imports analysis.report
references                 ← analysis, projects (and stems.separate, see below)
index                      ← projects, references, blind, monitoring
master                     ← analysis, references, projects, index
stems, preview, track, batch            ← master and below
notes, progress            ← master, stems, preview (progress also views)
vocal                      ← master, stems, references, notes, index
release                    ← master, stems, vocal
summary, views, errors     ← most of the engine
api, cli, watch, mcp_server, ui         ← everything above
```

Edges worth knowing:

- There are no runtime import cycles. Two exist for type checking only: `analysis.report` ↔
  `references.target_curve` (through `projects` and `references.library`), and
  `vocal.engines` ↔ `vocal.tuning`.
- `validate` and `analysis` import each other at package level: `analysis.report` uses
  `validate`, which uses `analysis.flags` and `analysis.loudness`.
- `projects` (storage) imports the `AnalysisReport` type.
- `references.library` imports `stems.separate` (since 2026-12-03) to remove a reference's
  stems with it, and `stems.workflow` imports `references.library`: the two packages reach
  each other, with no cycle between modules while `separate` imports nothing from
  `references`.
- `index` imports `references`, `blind` and `monitoring`.
- `master.pipeline` writes the index itself.
- `errors` imports nine engine packages to list their error classes, so it sits near the
  top of the stack.
- `vocal.mix_assistant` reaches `notes`, `stems`, `master`, `references` and `index`.
- `release.versions` reaches `vocal.mix_assistant` (since 2026-12-02) for the parts a
  vocal-mix master was made of, which puts `release` above `vocal`.
- Only `cli` imports interface modules lazily (`api`, `ui`, `watch`, `mcp_server`), so one
  interface's dependencies do not load for another.
- Front end: `api/types` (30 importers) and `api/client` (19) are the hubs; `screens`
  imports every other folder, and nothing imports `screens` except `App.tsx`.

## 5. Cross-reference against the Subsystems config

File lists: every tracked source, test and script file is assigned to exactly one subsystem
in `CLAUDE.md`. Unassigned by design: the docs, `uv.lock` and `.claude/commands/`.

Where the map and the subsystem boundaries disagree:

| Subsystem says | The code shows |
|---|---|
| `errors.py` is in Core & Storage | It imports nine engine packages and is used only by `cli` and `api` |
| `fixtures.py` is in Core & Storage | It is test-audio generation, also called by `cli` and the app's install check |
| `index.py` is in Core & Storage | It depends on References and Learning Loop modules (`blind`, `monitoring`) |
| `projects.py` is in Core & Storage | It depends on Analysis for the report type |
| `track.py` is in Analysis | It imports `master`, `stems` and `projects` |
| `blind.py`, `monitoring.py` are in Learning Loop | Core's `index` and the App API depend on them |
| `survey.py` is in Analysis | It measures through `master.pipeline` and reads `references`, and is used by `cli` and `summary` |
| `summary.py`, `views.py` are in Interfaces | `views` is shared with the App API; `summary` is used by `watch`, `cli`, `api` and `ui` |
| `doctor.py` is in Interfaces | It imports most engine packages and `api/frontend.py`, and is used by `cli` and `api/routes/system.py` |
| Vocal Tuning and Vocal Mix Assistant are separate | They share the `vocal/` package, and the mix assistant imports `notes`, which Learning Loop owns |
| `scripts/check_rest.js` is in Run Screens | It also drives Settings, which Shell & Kit owns |

One doc mismatch: `HANDOFF.md`'s file tree lists a `launchd/` folder that does not exist.

## Systems map summary

Paste this into audit, plan and implement sessions.

- **One engine, five interfaces.** `cli`, the app (`api/` + `web/`), `watch`, `mcp_server`
  and the frozen Gradio `ui/` all call the same engine functions; `master.pipeline` is the
  hub (23 importers) and the only place a master is made.
- **Files are the truth, the index is a copy.** Runs, reports, notes and blind tests are
  JSON and WAV under the data root; SQLite is opened per use, migrated on open, filled
  from the files when new and brought level with the run folders on every open.
- **Two boundaries.** Inward: the app binds to 127.0.0.1, `LocalOnly` refuses other hosts
  and origins, and the audio route serves only audio inside the data root. Outward:
  `notes/` is the only code that calls out, with measurements only, after a preview and a
  cap check.
- **Process-wide state is small.** Settings load once per process; the app holds one
  `Context` with a single-worker job runner; everything else is passed as arguments. Long
  work reports `(stage, fraction)` and reaches the page as Server-Sent Events. That report
  is also where a job stops: once a job was asked to cancel, its next report raises
  `jobs.Cancelled` (a `BaseException`), and whatever wrote files takes them back.
- **Layering is clean at runtime but not by subsystem.** There are no import cycles, yet
  several Core & Storage files (`errors`, `index`, `projects`) depend on higher subsystems,
  and `vocal.mix_assistant`, `summary` and `errors` each span most of the engine.

Inter-module dependency map:

```
config, audio_io, db  →  (nothing internal)
analysis  →  config, audio_io, validate
validate  →  analysis.flags, analysis.loudness, config, audio_io
projects  →  analysis.report, config, audio_io
references  →  analysis, projects, validate, stems.separate, config, audio_io
index  →  db, projects, analysis.report, references, blind, monitoring
blind, monitoring  →  projects, config (monitoring also audio_io)
master  →  analysis, references, projects, index, config, audio_io
stems  →  master, references, analysis, projects
preview  →  master, analysis, projects
release  →  master, stems, vocal, analysis, projects
track  →  master, stems, analysis, projects
batch  →  master, analysis, projects
progress  →  analysis, master, projects, views, config
notes  →  master, stems, preview, progress, analysis, projects
vocal  →  master, stems, references, notes, index, analysis, projects
views  →  analysis, master, config
survey  →  master, references, analysis, projects, audio_io, config
summary  →  analysis, master, batch, preview, progress, release, stems, survey, vocal
errors  →  master, notes, preview, references, release, stems, track, vocal, audio_io
watch  →  master, references, index, progress, summary, notify, audio_io
mcp_server  →  master, references, batch, progress, vocal, index, views, audio_io
api  →  every engine package, plus views, summary, errors, fixtures, notify
cli  →  everything, including api, ui, watch, mcp_server (those four lazily)
ui (frozen)  →  every engine package, plus summary, notify

web: screens → analyze, master, vocal, settings, run, player, shell, ui, api, theme
     analyze, master → player, ui, api      player, run, settings, shell → ui, api
     ui → api                                api → (nothing internal)
```
