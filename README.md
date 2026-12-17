# MasterBench

A personal, local-first mastering, mix-analysis and learning workbench. Audio never leaves
the machine; the opt-in AI notes send numbers only.

- `HANDOFF.md` is the plan: goals, feature specs, phases and acceptance criteria.
- `NOTES.md` records working versions, API differences and what is still unverified.
- `SYSTEMS_MAP.md` is the architecture at a glance: entry points, modules, three data paths
  and what depends on what.
- `ROADMAP.md` is what is planned next, with a plan for each item.

**Status:** Phases 0 to 9 are built: mastering against a reference or a genre target curve,
processing chains with hosted VST3/AU plugins, stems, batch/EP mode, AI mix notes, and
analysis of loudness, balance, stereo, key, tempo, song sections, the 808 and common mix
problems, with streaming previews, speaker simulation, a level-matched A/B/C player with
blind tests, a progress view, the reference library, the watch folder, an MCP server,
alternate versions, habit detection, vocal tuning and the vocal mix assistant. Phase 10
replaced the first UI with a new app, which `masterbench ui` now opens; the old one stays
behind `--classic` until the new one has been used on the Mac, and is removed after that.
Everything is tested on generated audio; none of it has met real music or run on the Mac
yet.

## Setup (macOS)

```bash
xcode-select --install
```

```bash
brew install uv ffmpeg-full libsndfile rubberband node
```

```bash
brew link ffmpeg-full
```

It has to be `ffmpeg-full`: Homebrew's plain `ffmpeg` is built without the Vorbis encoder, so
the Spotify-like preview would be skipped. Homebrew does not always put `ffmpeg-full` on the
path by itself; the second command makes sure, and says "Already linked" when there was
nothing to do. If plain `ffmpeg` is already installed, run `brew unlink ffmpeg` first.

Node builds the app's front end the first time `masterbench ui` runs, and again after a
pull that changes `web/`.

```bash
uv sync
```

```bash
uv run masterbench init
```

`init` creates `~/MasterBench` and the SQLite index. To keep the data in iCloud Drive instead:

```bash
uv run masterbench init --icloud
```

`--home PATH` puts it anywhere else. With a synced folder the index stays on the Mac (in
`~/Library/Application Support/MasterBench`) and is rebuilt from the files when missing.

Then see that every piece works on this Mac:

```bash
uv run masterbench doctor
```

`doctor` tries each piece on a few seconds of generated audio, the way the tool uses it:
the analysis, ffmpeg and its three encoders, Rubber Band, the WORLD vocoder, Matchering,
the data folder and its index, the watch folder, and one of your plugins on a main thread
and on a background thread. Each row says what was found and, where that is bad news, what
to do about it. It sends nothing and downloads nothing, and ends with status 1 when a check
fails. `--only NAME` runs one check and `--json` prints the rows as data. Settings in the
app runs the same list ("Check this install").

Run it before anything else on a new install. It also compiles the routines a first
analysis needs, which two commands started at the same moment must not do together.
A folder counts as synced when it is in iCloud Drive, Dropbox, OneDrive or Google Drive,
is a link into one of them, or is in Documents or Desktop on a Mac that has iCloud Drive;
`init` says where it put the index.
In Finder, set the MasterBench folder to "Keep Downloaded" so audio is always on disk.

## Use

Add a reference track for a genre (the first one becomes that genre's default):

```bash
uv run masterbench ref add ~/Music/reference.wav --genre hip-hop
```

Master a bounce against the genre default, to -14 LUFS and -1 dBTP:

```bash
uv run masterbench master ~/Music/Bounces/song.wav --genre hip-hop
```

Open the web UI (127.0.0.1 only):

```bash
uv run masterbench ui
```

Analyze bounces as they land in `~/MasterBench/Inbox/<genre>/`:

```bash
uv run masterbench watch
```

Bouncing again to the same file name counts as a new bounce and is analyzed too.

Run a chain before or after matching, and build one around a plugin:

```bash
uv run masterbench master ~/Music/Bounces/song.wav --pre streaming-safe --post warm
```

```bash
uv run masterbench preset add-plugin my-chain "/Library/Audio/Plug-Ins/VST3/Some Plugin.vst3"
```

`masterbench preset list` shows the presets, `masterbench plugins` the plugins found. Presets
are TOML files in `~/MasterBench/presets/chains/`.

Separate a mix into stems and see how the vocal, drums and bass sit:

```bash
uv run masterbench separate ~/Music/Bounces/song.wav --genre hip-hop
```

Better, when you have them: import stems exported from Logic, then nudge the balance and
master the result as a new run of the same track.

```bash
uv run masterbench stems import ~/Music/Bounces/song-stems --title "Song" --genre hip-hop
```

```bash
uv run masterbench rebalance song --gain lead-vox=+2 --gain drums=-1
```

Build a genre's target curve from its references, then master toward it instead of
toward one song:

```bash
uv run masterbench curve build hip-hop
```

```bash
uv run masterbench master ~/Music/Bounces/song.wav --curve --genre hip-hop
```

The curve makes the master; a reference is still what the result is compared with. That
is the genre's default (or the closest one, if that is your setting) unless you name one
with `--ref`.

Every analysis reports the key and tempo, the song's sections, out-of-tune 808 notes and
moments worth a listen. To look closer, or to correct what was detected:

```bash
uv run masterbench sections RUN_ID
```

```bash
uv run masterbench sections RUN_ID --set "0 intro, 0:14 verse, 0:41 hook, 1:08 verse"
```

Sections set by hand apply to every later bounce of the track. When a new bounce is
shorter or starts later, a marker that no longer fits is left out and the analysis says
which; the other sections keep your labels.

```bash
uv run masterbench key night-drive "F minor"
```

```bash
uv run masterbench lowend RUN_ID
```

Hear a master as a phone, earbuds, a car, a laptop or a club system would roughly play it:

```bash
uv run masterbench speakers RUN_ID
```

`masterbench ref suggest song.wav --genre hip-hop` ranks your references by how close they
sit to a mix; `masterbench ref list` shows each reference's quality badge.

A genre can hold a bank of references, say a boom-bap one and a trap one. `--ref auto`
masters against whichever is closest to the mix and says which it picked and why:

```bash
uv run masterbench master ~/Music/Bounces/song.wav --genre hip-hop --ref auto
```

Closeness is judged on tempo, major or minor, tonal balance, dynamics and stereo width.
To make this the default everywhere (mastering, analysis, the watch folder, batch, vocal
mix), set `default_reference = "auto"` in `settings.toml`; a reference you name still wins.

Master an EP the same way and check that the tracks sit together:

```bash
uv run masterbench batch ~/Music/Bounces/EP/*.wav --genre hip-hop --name "My EP"
```

Ask Claude for mix notes on a run. Only measurements are sent, never audio, and no file
names: a stem goes by what it is ("vocals"), not by what its file was called. `--payload`
prints exactly what would go out, with a cost estimate, and sends nothing. Without it the
command shows the cost and what you have spent this month, then asks before sending;
`--yes` skips the question (a script needs it: no answer counts as no). An answer that is
already stored is shown without asking, since nothing is sent for it. In the app the
preview always comes first, and a send is tied to the preview it follows.

```bash
uv run masterbench notes 20261124-185126-7f55cf --payload
```

```bash
uv run masterbench notes 20261124-185126-7f55cf --intent "Dark and heavy, vocal up front"
```

Every paid request is counted toward `notes_monthly_cap_usd` (5 dollars a month unless you
change it), from a small record of its own in `spend/` in the data folder. That includes
a reply that was paid for and could not be used (cut off, or not what was asked for): the
error says what it cost.

The key is read from `ANTHROPIC_API_KEY`, or from the macOS Keychain if you store it there:

```bash
security add-generic-password -s masterbench-anthropic -a anthropic -w
```

Make an instrumental and an a cappella that get the same processing as a master. This
needs stems for the track (from Logic, or separated) and reports how closely the two add
up to the master:

```bash
uv run masterbench versions 20261124-185126-7f55cf
```

The newest stems are used, Logic's before separated ones; the app's Release screen offers
"From which stems" when a track has more than one set. A master made by rebalancing stems
gets versions with the same rebalance, and a vocal-mix master gets them from its own
vocal and instrumental.

See what a new bounce did to the findings of the one before it. `analyze` and `master`
end with one line of it ("Since the last bounce: 2 cleared, 1 new."), the watch folder's
notification carries the same line, and the app shows the whole of it above the findings
as soon as the bounce is in. Two files are bounces of one song when their names agree
apart from a take number (`Song v2`, `Song_mix3`), or when you give both the same
`--title`:

```bash
uv run masterbench changes 20261124-185126-7f55cf
```

`--against RUN_ID` compares with a run you name; the app's "Compare with" does the same.
A bounce that got longer or shorter, or was measured against another reference or genre,
is still compared, with a note about what that does to the comparison.

See what keeps happening across your recent tracks, and ask Claude for the top habits with
an exercise for each (numbers only; `--payload` shows what would be sent, and without it
`trends` asks before sending, as `notes` does):

```bash
uv run masterbench habits
```

```bash
uv run masterbench trends --payload
```

See how the warnings behave on a whole folder of songs, without storing any of them. Every
audio file under the folder is measured as `analyze` measures it; no project and no run is
made. It prints how many songs raised each warning and where the songs' figures lie against
each threshold, and writes the same as one file of numbers, `survey-FOLDER.json`, in the
folder you ran it from. It is how the thresholds in `settings.toml` are checked against
real music: one folder of finished records you trust, one of your own mixes.

```bash
uv run masterbench survey ~/Music/Finished --genre hip-hop
```

`--out FILE` names the file (one that exists is never written over), and `--anonymous`
leaves every title and the folder's name out of it, with the songs numbered instead. A
file that cannot be measured is listed with the reason, and the rest go on.

Set a repeatable listening level: this writes 30 seconds of band-limited pink noise at
-20 dBFS RMS and prints the steps. The app plays the same file on its Settings screen and
reminds you to take a break every 50 minutes. A listening session ends once the app's page
has been closed for half an hour, even if the app itself keeps running; the next time you
open it you start fresh, and the picks you put aside for fresh ears are offered.

```bash
uv run masterbench calibrate
```

Let Claude Code query your runs over MCP (read-only unless `mcp_allow_writes = true`):

```bash
claude mcp add masterbench -- uv run --project "$PWD" masterbench mcp
```

The tools are `list_tracks`, `list_runs`, `get_analysis`, `compare_runs`, `analyze_file`,
`suggest_reference`, `pitch_report`, `get_progress_trends`, `get_habits`,
`changes_since_last_bounce`, and, with writes on,
`master_file` and `run_batch`. Files outside the data folder are refused unless their
folder is listed in `mcp_allowed_dirs`; that goes for a reference given as a file too. For the Claude desktop app, add this under
`mcpServers` in its config file:

```json
"masterbench": {
  "command": "uv",
  "args": ["run", "--project", "/path/to/mystro", "masterbench", "mcp"]
}
```

Check how in tune a vocal is, then tune it to the song's key. Use a dry vocal exported
from Logic. The report changes nothing; tuning writes a new file beside a copy of the
vocal, with the same length and start, ready to drag back into the session.

```bash
uv run masterbench vocal report ~/Music/Bounces/song-lead-vox.wav --track "Song"
```

```bash
uv run masterbench vocal tune ~/Music/Bounces/song-lead-vox.wav --track "Song"
```

`--preset tight` or `--preset hard-tune` change the character (`masterbench vocal presets`
lists them); `--amount`, `--retune` and `--humanize` adjust it; `--key "F minor"`,
`--scale dorian` or `--notes "F G# A# C"` set what counts as in tune; `--bypass 3,7` leaves
notes alone and `--set 5=G#3` sends one somewhere else. The app's Vocal screen does the same
with an A/B player and a note editor. A long take opens showing about half a minute; the
editor scrolls sideways and has Zoom in, Zoom out and Show all.

With only a full mix, the vocal is separated first and put back after tuning. That is
preview quality, for trying ideas:

```bash
uv run masterbench vocal tune-mix ~/Music/Bounces/song.wav --genre hip-hop
```

Compare the two tuning engines, and the same vocal tuned elsewhere, in a blind test:

```bash
uv run masterbench vocal benchmark ~/Music/Bounces/song-lead-vox.wav --add "Waves=~/Music/Bounces/song-waves.wav"
```

Mix a dry vocal into its instrumental and master the result in one go. Both files must be
bounced from the same point in the project. The vocal goes through a chain (`gentle`,
`modern-rap` or `aggressive`; `masterbench vocal chains` lists them), is ridden so it holds
its level against the beat, and gets reverb and a tempo-synced delay; the beat is dipped
slightly where the vocal lives. The processed vocal and instrumental are written beside
the mix, to take back into Logic.

```bash
uv run masterbench vocal mix ~/Music/Bounces/song-lead-vox.wav ~/Music/Bounces/song-beat.wav --title "Song" --genre hip-hop
```

`--target -1` sets how loud the vocal sits against the beat (in LU), `--ride` how far the
rider may move, `--carve` and `--duck` how much room is made in the beat, `--adlib FILE`
adds ad-libs, and `--notes` asks for AI mix notes on the result: the mix is made first,
then the cost is shown and you are asked before anything is sent (in the app, ask for them
on the finished run's Analyze screen, where the preview is). Your own vocal chains are
TOML files in `~/MasterBench/presets/vocal/`; `insert = "name"` in one runs a chain preset
of yours (a Soundtoys plugin, say) after the built-in steps.

See what the codecs and Spotify's normalization do to a master:

```bash
uv run masterbench preview 20261124-185126-7f55cf
```

A codec ffmpeg could not encode is skipped and named. Once the encoder is installed, the
same command, or "Encode again" in the app, adds it.

The index keeps up with the files by itself: each time it is opened it adds runs it does
not know and drops runs whose folder is gone. To read everything again from the files on
disk, and be told of any file that could not be read:

```bash
uv run masterbench reindex
```

Each master is a new folder under `~/MasterBench/projects/<track>/runs/` holding
`master_24.wav`, `master_16.wav`, `run.json` and `analysis.json`. The input is copied into
the project and never modified. `masterbench master --help` lists the options (`--ref`,
`--lufs`, `--ceiling`, `--match-loudness`, `--title`).

Three things a master will not do. It will not take more than 6 dB off with the limiter:
a target that needs more comes out quieter than asked, and so does `--match-loudness`
against a much louder reference, with a warning that says by how much. It will not take
a mix or a reference shorter than 3 seconds, or a silent one. And it will not take a WAV,
AIFF or FLAC that stops before its end (a bounce still being written, a copy that broke
off); wait for it to finish or make it again. A lossy file is flagged whatever it is
named: MP3 or AAC audio in a file called `.wav` counts as lossy. The app, which takes
lossless files only, refuses such a file when you drop it.

Defaults can be changed in `~/MasterBench/settings.toml`:

```toml
default_genre = "house"
default_reference = "auto"
watch_auto_master = true

break_interval_min = 45
mcp_allow_writes = true
mcp_allowed_dirs = ["~/Music/Bounces"]

[targets]
lufs_i = -11.0
true_peak_dbtp = -1.0
```

A name the file gets wrong, or a value of the wrong kind, stops every command with one
line that names the file and the setting, and the nearest real name for a misspelt one.

## The app

`masterbench ui` opens the app: ten sections (Master, Compare, Analyze, Stems, Vocal, Batch,
Release, Progress, Library, Settings) over the engine. It has been built and checked on
generated audio in a headless browser only, not yet on a Mac or in Safari. Long work runs
one job at a time and shows its stage; Cancel takes a waiting job out at once and stops a
running one when the stage under way is done, leaving nothing half-made (a job in its last
stage finishes, and separating a song is a single stage). Ctrl-C in the terminal does the
same to the job that is running, says which job it is waiting for, and closes the app when
that stage is done. The UI it replaced is still there as a fallback:

```bash
uv run masterbench ui --classic
```

The app serves on `127.0.0.1:7860` and rebuilds its front end first when `web/` has changed
(`--no-build` skips that). To work on the front end with hot reload, run the API and Vite
side by side:

```bash
uv run masterbench ui --no-build --no-browser
```

```bash
cd web && npm run dev
```

Vite sends `/api` to `http://127.0.0.1:7860`; set `MASTERBENCH_API` to point it at an API
on another port.

Things to know about the app's state:

- The first `masterbench ui` installs the front end's packages, so it needs the npm
  registry once. After that the app makes no request to any host but its own.
- The theme, the run you last opened and the vocal you last opened are remembered by the
  browser, not in the data folder: another browser starts fresh.
- A file you drop on the app is staged in `uploads/` in the data folder and removed when
  its job ends. The copy that is kept is the one in the track's project. If the app is
  stopped with a job waiting or running, the staged file stays; it is removed at a later
  start, once it is a day old.
- In the player, dragging along the waveform is silent, and playback picks up where you
  let go. A loop set past the end of a shorter version plays silence there for that
  version, so all versions stay in step.
- A job in progress is known to the screen that started it: reloading the page or leaving
  the screen loses sight of it, though the job runs on and its result is saved. Vocal Mix
  lists the mixes already made under "Earlier".
- A version whose file is gone or outside the data folder is named as unavailable; the
  other versions still play.

## Checks

```bash
uv run pytest
```

```bash
uv run python scripts/verify_stack.py
```

```bash
uv run ruff check . && uv run ruff format --check . && uv run pyright
```

The front end has its own:

```bash
cd web && npm run lint && npm test && npm run build
```

`scripts/check_app.js`, `check_master.js`, `check_screens.js`, `check_vocal_stems.js` and
`check_rest.js` drive the new app in a headless browser. One script runs them all, each
against an app of its own with a new data folder and generated audio, so nothing of yours is
touched:

```bash
scripts/run_checks.sh
```

It takes a little over two minutes. `scripts/run_checks.sh master rest` runs only those
two, and `SHOTS=folder scripts/run_checks.sh` keeps the screenshots and the app's logs. The
stems check also separates a bounce for real when this machine has the separation model
already (it works on a copy), and prints a SKIP line when it has not; it downloads
nothing. It needs the browser once:

```bash
cd web && npm ci && npx playwright install chromium
```

The suite runs side by side, one worker for each core, and takes about six minutes on four
cores. `uv run pytest -n 0` runs it in one process, which is the way to debug a test and takes
about twenty-three minutes. `pytest -m "not slow"` skips the test that drives the third-party
libraries.
`verify_stack.py` is the record of the first phase: it exercises every library on
generated audio and downloads one separation model (about 65 MB) the first time. To check
an install, use `masterbench doctor` (see Setup).

GitHub runs the same Python and front-end checks on every pull request and on each push to
`main` (`.github/workflows/ci.yml`), on Linux, and the browser checks in a job of their own;
when one fails, the run keeps the screenshots and the app's logs to download. Another job
installs the project on a macOS runner the way the setup above does and runs the Python
suite there; when GitHub cancels that job before it starts, which it does now and then, a
second workflow asks for it once more (`.github/workflows/retry-macos.yml`). The browser
checks run in Chromium only, and a hosted macOS runner is not your Mac: no Safari, no
plugins of yours, no real audio, nobody listening. `MAC_TRIAL.md` is the list of what to
try on the Mac itself, in order.

## Layout

```
src/masterbench/
  cli.py            Typer entry point (`masterbench`)
  config.py         paths, targets, thresholds, settings.toml
  audio_io.py       load, save (TPDF dither), hashing
  validate.py       pre-flight checks on a mix
  analysis/         loudness, spectrum, stereo, key and tempo, sections, detectors,
                    low end, flags, AnalysisReport
  master/           Matchering wrapper, curve match, chains and presets, limiter, pipeline
  references/       reference library, quality checks, suggestions, target curves
  projects.py       projects, runs, manifests
  db.py, index.py   SQLite migrations, indexing, reindex
  watch.py          watch folder
  stems/            separation, Logic stem import, balance, rebalance
  preview/          codec round trips, platform normalization, speaker simulation
  track.py          hand-set key and sections, low-end report
  batch.py          EP mode and consistency report
  notes/            AI mix notes: payload, prompt, API call
  notes/trends.py   AI trend summary across tracks
  progress.py       per-track trends, recurring flags, habits, blind-test history, and what a
                    bounce changed since the last one
  release/          instrumental and a cappella versions with locked processing
  monitoring.py     calibration noise, listening sessions, break reminders
  mcp_server.py     MCP tools over the engine
  vocal/            pitch tracking, pitch report, tuning (WORLD or Rubber Band), presets,
                    and the vocal mix assistant (chain, de-esser, rider, sends)
  errors.py         the errors the engine raises on purpose
  doctor.py         the install check: each piece tried for real, one row for each
  survey.py         a folder of songs measured against the thresholds, nothing stored
  views.py          runs and analyses as plain data, for the MCP server and the API
  api/              HTTP API, job runner, and server for the new app
  ui/               the old Gradio app, behind `masterbench ui --classic` until removed
  fixtures.py       synthetic test audio with known ground truth
  migrations/       numbered SQL files, applied in order
web/                      the new app's front end (Vite, React, TypeScript)
scripts/verify_stack.py   Phase 0 verification spike
scripts/check_player.js   browser check of the old app's A/B/C player
scripts/check_vocal.js    browser check of the old app's Vocal tab and pitch editor
scripts/check_app.js      browser check of the new app's shell
scripts/check_master.js   browser check of the new app's Master screen and player
scripts/check_screens.js  browser check of the new app's Compare and Analyze screens
scripts/check_vocal_stems.js  browser check of the new app's Vocal and Stems screens, and of making release versions
scripts/check_rest.js     browser check of Library, Batch, Release, Progress and Settings
scripts/run_checks.sh     runs the new app's five browser checks, each against an app of its own
quick_action/             Finder Quick Action script and install steps
.github/workflows/ci.yml  the checks GitHub runs on pull requests and on main
.github/workflows/retry-macos.yml  asks once more for a macOS job that never started
MAC_TRIAL.md              what to try on the Mac, in order, with room for notes
.claude/commands/         cycle workflow slash commands (from claude-workflow-tools)
tests/                    generated fixtures only; no audio is committed
```

Matchering is GPLv3. This project is for personal use and is not distributed.
