# Roadmap

What is planned beyond the fixes in `NOTES.md`, with a plan for each item. Written on
2026-12-04, after the broad scan's batches and the items settled after them. R2 was done
the same day, R1 on 2026-12-06, R3, R6 and step A of R5 on 2026-12-07, and the first
step of R7 (the survey command) on 2026-12-09; nothing else has been started. `HANDOFF.md` is the record of what was built and decided; `NOTES.md`
holds the findings, the follow-on items (FO) and what is still to verify on the Mac.

An item is done when its "Done when" line holds and the docs say so. Sizes are in working
sessions of the kind that made the scan's batches: one session is one pull request.

## Order

The Mac trial is the next step whatever else is done: nothing has run there or on a real
song yet. `MAC_TRIAL.md` is the order to do it in; `NOTES.md` ("Still to verify on the
Mac") holds each item in full. R1, R2, R3, R6 and step A of R5 are done, and so is the
part of R7 that needs no Mac. Several later items wait for the trial.

| Order | Item | Size | Waits for |
|---|---|---|---|
| done | R2 Faster tests (2026-12-04) | 1 | |
| done | R1 An install check that tests the real pieces (2026-12-06) | 1 | |
| done | R3 Browser checks in CI (2026-12-07) | 1 | |
| done | R6 "Did my fix land?" (2026-12-07) | 1 | |
| done | R5 Cancel a running job, step A (2026-12-07) | 1 | |
| | *The Mac trial* | | Robin |
| 4 | R10 Remove the old Gradio app | 1 | the new app used on the Mac |
| 5 | R4 Storage management | 2 | better after real file sizes are seen |
| 6 | R7 Calibrate on real tracks | step 1 done (2026-12-09); a run on the Mac, 1 | the Mac and two folders of songs |
| 7 | R8 Habits by root cause | 1 to 2 | better after R7 |
| 8 | R9 Follow-through on mix notes | 1 | the first live request |
| later | R5 step B: heavy jobs in a worker process | 2 | a reason (see R5; FO-70 and Mac item 6ab) |

R2 came first because every later session waits on the test suite.

## R1 An install check that tests the real pieces

**Done on 2026-12-06.** `masterbench doctor` runs fifteen checks in about fifteen seconds
and the app's "Check this install" shows the same rows. What was built, the decisions and
what is left are in `NOTES.md` ("The install check"). Five things went differently from
the plan below. The encoders are not only asked for: each encodes a second of audio and
decodes it again, through the code the previews use. A watch-folder check was added, since
Mac item 5 was to say "run `masterbench doctor`" and nothing in the plan covered it. The
plugin check tries up to three plugins before it gives up, because the first one in a
folder may be the one that needs a licence. `scripts/verify_stack.py` stays as the spike's
record. And the app's panel is in `web/src/screens/Settings.tsx`. The command runs in both
Python jobs of CI and passed in each on its first run: on macOS with plugins and stem
models skipped, as "Done when" asks. The plan is kept as it was written.

**Why.** The first hour on the Mac is spent finding out which piece is missing. Two
checks exist and neither answers that. `scripts/verify_stack.py` is the Phase 0 spike: a
script, not a command, with fourteen checks of which some are spent (Gradio). The app's
"Check this install" (`api/routes/system.py`, `self_check`) measures one loop and looks
for `ffmpeg` and `rubberband` on the path, no more. It would pass with an ffmpeg that has
no Vorbis encoder. Recorded as G2.

**Plan.**

1. A module `src/masterbench/doctor.py`: a list of checks, each giving a name, a state
   (pass, warning, fail, skipped), one line of finding and one line of what to do.
2. The checks: ffmpeg runs and which encoders it has (`libvorbis`, `libopus`, `aac_at` or
   `aac`), asked the way `preview/streaming.py` asks; Rubber Band runs and its latency can
   be measured; libsndfile reads and writes WAV, AIFF and FLAC; `pyworld` runs on a second
   of audio; Matchering matches a short loop; the data folder can be written, whether it
   counts as synced and where the index then lives; the index opens and migrates; Node is
   there and the front end is built; a key for Claude is found (nothing is sent); which
   notification tool is present; whether stem model weights are downloaded (no download).
3. Plugin hosting, the check that matters most on the Mac: scan for plugins, then host
   the first one found on the main thread and on a background thread. Each runs in a
   process of its own, since a process that has hosted on a background thread can no
   longer host on its main thread (`CLAUDE.md`, "Hosted plugins and threads").
4. One check analyzes a few seconds of generated audio. On a new install that compiles
   librosa's routines and fills numba's folder, which two processes must not do at the
   same moment (FO-53). The check says that it did.
5. `masterbench doctor [--only NAME] [--json]` in `cli.py`; status 1 when a check fails.
6. The app's "Check this install" runs the same list as a job and shows the rows
   (`api/routes/system.py`, `web/src/settings/panels.tsx`, `web/src/api/types.ts`).
7. `scripts/verify_stack.py` goes, or stays as the spike's record with a line pointing
   here. The README's setup section and Mac items 1 to 3, 5 and 6 say "run
   `masterbench doctor`".

**Tests.** Each check with its tool hidden (`shutil.which` patched) gives a fail row with
its fix line; the plugin check with the child process stood in for; `scripts/check_app.js`
expects the rows.

**Done when.** `masterbench doctor` runs in the macOS CI job and passes there, with
plugins and model weights skipped, and a missing Vorbis encoder shows as one failing row
that names `ffmpeg-full`.

**Related.** G2, FO-53; Mac items 1, 2, 3, 5, 6, 6p.

## R2 Faster tests

**Done on 2026-12-04.** The suite takes about six minutes here, from 22 min 43 s, with
513 tests where there were 509. What was done, the decisions and the measurements are in
`NOTES.md` ("Faster tests"). Two things went differently from the plan below. Sharing
results "as long as no test changes it" would have shared almost nothing, so seven files
now fill a data folder once and each test gets it put back as it was made. And xdist's
own order of files is by their number of tests, so a short list in `tests/conftest.py`
hands the longest out first. The plan is kept as it was written.

**Why.** The Python suite takes about twenty minutes on four cores and uses one. Every
batch of the scan waited for it at least once, and CI runs it twice per push.

**Where the time goes.** Measured on 2026-12-04, one process, Linux: 509 tests in
22 min 43 s. The forty slowest add up to 581 s, about 43% of the run, and none takes
longer than 47 s. The rest is spread over some 470 tests, so no handful of fixes ends the
wait: using the other three cores is the main lever, and sharing results the second.

| File | Seconds among the forty slowest | What they are |
|---|---|---|
| `tests/test_vocal_mix.py` | 104 | most tests mix and master a vocal and a beat |
| `tests/test_auto_reference.py` | 83 | masters against a bank of references |
| `tests/test_cli.py` | 83 | deep analysis (34 s), the vocal mix command (24 s) |
| `tests/test_api_stems_vocal.py` | 54 | one test of 47 s that mixes and masters |
| `tests/test_mcp.py` | 45 | the same setup of about 8.5 s, made four times |
| `tests/test_ui.py` | 44 | the old app; these go with R10 |
| `tests/test_reference_quality.py` | 43 | references analyzed one test at a time |
| `tests/test_track.py` | 40 | re-bounces of one track, each analyzed again |

After those come `tests/test_vocal_workflow.py` (24 s), `tests/test_curves.py` (22 s),
`tests/test_api_screens.py` (13 s) and `tests/test_spike.py` (11 s).

**Plan.**

1. Run the suite across cores with `pytest-xdist` (a dev dependency), grouped by file
   (`--dist loadfile`) so that tests which share a file's fixtures stay together.
2. Before trusting it, check the three things that could differ between one process and
   several: the session fixture `fx` is then written once per worker, which is correct but
   costs a few seconds each; the numeric libraries start their own threads, so set
   `OMP_NUM_THREADS=1` and its like under xdist or the workers fight over the cores; and
   the plugin tests need their own process's main thread, which a per-file grouping gives
   them, but see that `tests/test_chain.py` passes ten times in a row.
3. Look at the slowest tests from the table above. Where one test masters the same
   fixture several times for separate assertions, share the result through a
   module-scoped fixture, as long as no test changes it.
4. `addopts` in `pyproject.toml` gets `-n auto --dist loadfile`; `-n 0` is the way back
   to one process for debugging. `CLAUDE.md` and the README say so, with the new time.
5. CI: the same options in both Python jobs. GitHub's runners have two to four cores,
   so expect less there than locally.

**Tests.** The suite itself: the same count of passes, three runs in a row on Linux and
one on the macOS runner, and one run with the tests in random file order.

**Done when.** The full suite takes under eight minutes here and both CI jobs are
measurably shorter, with no test skipped, removed or marked slow to get there.

**Risks.** A test that only passed because of the order it ran in will show up. That is
a finding, not a reason to go back.

**Related.** FO-23 (a test that catches its bug three runs in four).

## R3 Browser checks in CI

**Done on 2026-12-07.** `scripts/run_checks.sh` runs the five checks (117 lines of PASS),
each against an app of its own, in about two minutes here, and CI runs it as a fourth job
on every pull request: 3 min 41 s for the whole job in its first run, all 117 passing. What was done, the decisions and the measurements are in `NOTES.md`
("Browser checks in CI"). Four things went differently from the plan below. Step 5 found
more than values read after a heading: the checks read straight after a click, or slept
a fixed time and then read, in about fifty places, and each of those reads now waits for
the value it expects. A check whose
wait runs out used to end in a stack trace and no picture; it now prints a FAIL line and
keeps the page as it stood. The script analyzes a loop once before the first check, as a
new install is told to, so that no check is the one that waits for librosa's routines to
compile. And of the plan's two tests, the broken selector was tried here, twice, not in
the job; "three pull requests in a row" is counted in runs of the job, which `NOTES.md`
lists. Separating stays unpressed (FO-12, a decision). The plan is kept as it was written.

**Why.** The five `scripts/check_*.js` files hold 114 checks of the real app in a real
browser. They run only when someone runs them, so a front-end regression can reach `main`
with CI green. Recorded as G5.

**Plan.**

1. `scripts/run_checks.sh`: for each check, a new data folder, `masterbench fixtures`,
   the reference added, the app started on a free port, a wait for `/api/system`, the
   check, the app stopped. The checks' own headers already list these steps; the script
   is those steps in one place.
2. What two of the checks need beyond the fixtures (a second reference, two more bounces,
   a folder of stems) comes from `fixtures.py`: `masterbench fixtures --extra` writes them,
   the stems from `fixtures.song_stems`.
3. Playwright's version is pinned in `web/package.json` as a dev dependency, so the checks
   and the runner agree on a browser.
4. A fourth CI job, "Browser checks", on Linux: the system packages of the Python job,
   `uv sync`, Node, the front end built, `npx playwright install --with-deps chromium`,
   then `scripts/run_checks.sh`. Screenshots are kept as an artifact when it fails.
5. Go through the checks for a value read straight after a heading appears, the fault
   fixed once in batch 8 (FO-35). On a slower runner those will fail first.
6. "Separate this bounce" stays unpressed (FO-12): it needs the model's weights, several
   hundred megabytes. Decide later between caching the weights in CI and not covering it.

**Tests.** A selector broken on purpose fails the job; three pull requests in a row pass.

**Done when.** The job runs on every pull request, takes under ten minutes, and
`CLAUDE.md` no longer says the browser checks are not part of CI.

**Related.** G5, FO-12, FO-35.

## R4 Storage management

**Why.** Nothing in the app or on the command line deletes a run, and nothing prunes.
Each master keeps a copy of the bounce, a 24-bit and a 16-bit file, and on demand the
decoded streaming previews, the speaker simulations, alternate versions and stem sets
(one 32-bit file per stem, and every import or separation leaves the earlier sets in
place, FO-21). By arithmetic that is a few hundred megabytes for each version of a song;
it has not been measured on a real one.

**Plan.**

1. Engine, `src/masterbench/storage.py`:
   - `usage(paths)`: bytes per track and per run, split into bounces, masters, previews,
     versions, stems, vocal mixes, references and uploads. It also lists what belongs to
     nothing: a run folder with no `run.json`, a bounce no run uses (FO-46).
   - `delete_run(paths, run_id)`: the run folder, its versions, the bounce if no other run
     uses it, and the mentions of it in the fresh-ears queue. A blind test that included
     it keeps its record. The index drops the run at its next open, as it already does
     for a folder that is gone.
   - `prune(paths, track, keep=3)`: the newest three masters stay, and so does any run
     marked "keep".
   - `clear_previews(paths, run_id)` and `clear_old_stems(paths, track)`: the cheap wins,
     since previews can be rendered again and only the preferred stem set is used.
2. Deleting moves to `.trash/` in the data folder, emptied after seven days the way
   `uploads.sweep` empties uploads. A personal tool should let a wrong click be undone.
3. A "keep" mark on a run (the version that was released), stored with the track's
   hand corrections in `overrides.json`, not in `run.json`, which is never rewritten.
4. Command line: `masterbench storage`, `masterbench run delete RUN_ID`,
   `masterbench prune TRACK [--keep 3] [--dry-run]`.
5. API and app: `GET /api/storage`, `DELETE /api/runs/{id}`, the prune route; a Storage
   panel in Settings with a row per track, and "Delete" beside a run in the run picker,
   asked twice. A run that a waiting or running job uses is refused. The screens must cope
   with the current run being the one deleted (`web/src/run/currentRun.ts`).

**Tests.** After a delete, the index equals a rebuilt one; a bounce stays while another
run uses it; a kept run survives a prune; the trash is emptied by age; a delete during a
job on that run is refused.

**Invariants.** INV-02 says a bounce is never removed except by a failed run; it needs a
clause for a delete that was asked for. INV-03 has to hold after every delete.

**For Robin to decide.** Trash or delete at once; how many masters a prune keeps; whether
analysis-only runs are pruned with the masters.

**Done when.** The app shows what each track takes, a run can be deleted and brought
back within a week, and a prune of a track with ten masters leaves three and the kept one.

**Related.** FO-21, FO-46, G4.

## R5 Cancel a running job

**Why.** A separation or a long master cannot be stopped from the app; the choice is to
wait or to quit. Ctrl-C on `masterbench ui` waited for the job as well (FO-32; since
2026-12-09 it asks the job to stop at its next stage, as Cancel does). Jobs run
on one background thread in the app's own process (`api/jobs.py`), which is also why a
hosted plugin runs off the main thread (Mac item 6p). Recorded as ST3.

**Step A was done on 2026-12-07.** Every progress bar in the app has a Cancel button. A
job that is waiting is taken out at once; one that is running stops when the stage under
way is done, and a cancelled master leaves no run, no bounce and no upload. What was
built, the decisions and what is left are in `NOTES.md` ("Cancelling a job"). Three things
went differently from the plan below. The stop is not an ordinary error (`Cancelled` is a
`BaseException`), because a batch carries on after one track's error and must not carry
on after this. A job in its last stage finishes: most kinds of job have one stage, a
separation among them, so Cancel does nothing for those until step B. And the vocal mix
got an undo of its own, since it writes its parts before the master that `_Attempt`
covers. Step B is still open, and now has its reason written down (FO-70). On 2026-12-09
the loose ends were tied: a set that is stopped keeps a record of what it finished, a
rebalance that is stopped takes its mix back, and Ctrl-C stops the running job at its next
stage (`NOTES.md`, "Before the Mac trial").

**Plan, step A: stop between stages.** One session.

1. A job gets a "cancel asked for" mark. The progress function every engine already calls
   between stages raises `Cancelled` when the mark is set, so a master stops at its next
   stage. A job still waiting in the queue is simply taken out.
2. `POST /api/jobs/{id}/cancel`; a Cancel button in `web/src/ui/Progress.tsx`; a job that
   ends this way shows "Cancelled", not an error.
3. Nothing is left behind: since 2026-12-03 a run that stops with any error takes back
   what it wrote (`pipeline._Attempt`).
4. The limit, said in the app: a stage that is under way finishes first. Separating a
   full song is one stage of minutes.

**Plan, step B: a process of its own.** Two sessions, and only for a reason: the plugin
check on the Mac fails (item 6p), or step A's limit turns out to matter.

1. The 22 places that hand a job to the runner pass a closure today. A closure cannot
   cross to another process, so each becomes a named function with plain arguments
   (`api/jobwork.py`).
2. The runner starts one child process per heavy job, takes progress over a pipe, and
   cancels by ending the process. Plugins are then hosted on the child's main thread,
   Ctrl-C quits at once, and Matchering's process-wide log is no longer shared.
3. A process that is ended runs no cleanup, so the runner clears up after it with R4's
   list of what belongs to nothing.
4. Tests swap in stand-ins (`ctx.separator`, the fake API client, a patched plugin scan)
   that do not cross a process either. The in-process runner stays for them, and the
   process runner gets a small set of tests of its own.

**Done when.** Step A: Cancel stops a master within one stage and leaves no file.
Step B: a hosted plugin works from the app on the Mac, and cancel stops a separation at
once.

**Related.** ST3, FO-32, FO-9 and G1 (a job indicator that survives a reload, which step
B's runner makes easy to add), Mac item 6p.

## R6 "Did my fix land?"

**Done on 2026-12-07.** A second bounce of a song now says what it did to the first one's
findings: in the app, a panel "Since the last bounce" on the Master result and on Analyze;
on the command line, a line under the summary and `masterbench changes RUN_ID`; in the
watch folder's notification, the same line. What was built, the decisions and what is left
are in `NOTES.md` ("Did my fix land?"). Six things went differently from the plan below.
The panel is on the Master result as well as on Analyze, since that is the screen a
dropped bounce opens. A run made from stems or from a vocal mix is not counted as a
bounce, so the last bounce is the last file that came from Logic. Findings are compared
on the mix, never on the master. A bounce that is longer or shorter is tried both ways,
cut at its end and cut at its start, and the earlier findings are moved when the start is
what changed. Findings that are not tied to a moment are paired too, by section or by
frequency. And `masterbench changes` has `--json`. Nothing has been tried on a real song
(Mac item 6aa).

**Why.** The loop this tool exists for is: bounce, read the findings, fix the mix, bounce
again. After the second bounce the app shows a fresh analysis and leaves the comparing to
memory. `views.compare(a, b, role)` already works out what changed between two runs
(loudness, band balance at equal loudness, section loudness, flags), but only the MCP
server offers it.

**Plan.**

1. Engine: `progress.changes(paths, run)` finds the track's previous bounce (the newest
   earlier run whose bounce is a different file) and sorts what it finds into cleared,
   still there (better, worse or the same, from the flag's own figure), and new. Bands
   are said to have moved toward or away from what they are compared with. It builds on
   `views.compare`.
2. It says when a comparison would mislead: the song's length changed, the sections no
   longer line up, the reference or the genre changed between the two.
3. Findings tied to a moment (`harsh_at`, `phase_at`) are matched by time with a
   tolerance, so that "harsh at 1:12" and "harsh at 1:13" are one finding.
4. Command line: `masterbench changes RUN_ID [--against RUN_ID]`, and one line in the
   summary that `analyze` and `master` print ("Since the last bounce: 2 cleared, 1 new").
   The watch folder's notification carries the same line.
5. App: `GET /api/runs/{id}/changes` and a panel "Since the last bounce" at the top of
   the Analyze screen's findings, with a way to pick another run to compare with.

**Tests.** The clipped fixture against its clean version (one cleared); a fault added
(one new); the same bounce analyzed twice (nothing to compare, said so); a shorter
re-bounce (compared, with the warning).

**Done when.** Dropping a second bounce of a song shows, without a click, what the
changes since the first did to its findings.

**Related.** R9 builds on step 1.

## R7 Calibrate on real tracks

**Why.** Every one of the thirty-odd thresholds behind a warning was tuned on generated
audio. Nobody knows yet how often each warning fires on a finished record, where it
should almost never, or on a rough mix, where it should when the fault is there. Recorded
as ST1. Two open findings wait on the same listening: whether the vocal chain's
corrective EQ should be on by default (F38) and what "closest reference" should mean
(F34).

**Plan.**

1. **Done on 2026-12-09.** A command that measures a folder and stores nothing:
   `masterbench survey FOLDER [--genre G] [--out FILE] [--anonymous]`, on
   `pipeline.measure` (`src/masterbench/survey.py`). It writes one file of numbers
   (`survey-FOLDER.json`, where the command was run): for each warning, the share of
   tracks that raise it and the values it gave; for the nine thresholds whose figure
   every analysis holds (loudness, true peak, crest, the two stereo correlations, the low
   end's, the largest band difference, hook over verse, bass harmonics), where the
   tracks' own figures lie against the threshold (the 10th, 50th and 90th of a hundred)
   and the share past it; and each track's own row. The warnings that are judged moment
   by moment or note by note (sibilance, resonance, harshness, vocal jumps, the bass's
   tuning) have their warnings' values only: what a song that stayed under scored is not
   measured (FO-76).
2. Robin runs it twice on the Mac: on a folder of trusted released songs, and on a
   folder of Robin's own mixes before mastering (`MAC_TRIAL.md`, part 7). Audio stays
   where it is; the file of numbers is what a session reads. `--anonymous` replaces
   titles with numbers and leaves the folder's name out, for a file that is to be pasted
   into a session.
3. A session reads the two files. A warning raised on a third of the trusted records is
   too eager; one that never separates the two folders tells nothing. Each threshold in
   `config.Thresholds` is then kept, with its figure written down, or moved, with the
   rate before and after.
4. The same pass looks at F34 (does the ranking match Robin's ear on the library's own
   references, item 6j) and F38 (item 6i), since both need the same songs.

**Tests.** The survey command on the fixtures (`tests/test_survey.py`, since step 1); the
fixtures' own truth tests after any threshold moves.

**Done when.** `NOTES.md` has a table with each warning's rate on both folders, and
every threshold is either confirmed or changed with its reason.

**Related.** ST1, F34, F38, Mac items 6c, 6i, 6j.

## R8 Habits by root cause

**Why.** Habits are counted signal by signal: seven bands each way, fifteen warnings,
the vocal sharp or flat (`progress.habits`). One fault in a mix raises several of them,
so one habit is listed as four, and in the scan's experiment the real cause came fourth
(F43). This is the weakest part of the learning loop. Recorded as ST4.

**Plan.**

1. A table of causes in one place (`progress.py`, or a TOML file beside it), each with
   the signals that count as evidence for it. A first draft: low end too heavy (sub over,
   bass over, mud); bass that does not carry (too few harmonics, sub over with bass
   under); top end pushed (presence or air over, harsh, harsh moments); trouble in mono
   (low end not mono, wide image, cancelling); low end out of tune (detuned, out of key);
   arriving too hot (clipped, already limited); no lift into the hook; vocal sharp or
   flat.
2. A track shows a cause when its signals do. A habit is a cause shown on at least three
   tracks and 60% of those looked at, ranked as now by how sure the count is. Each habit
   lists the signals under it, so nothing is hidden by the grouping.
3. A signal that fits no cause is listed on its own, as today.
4. What goes to Claude for a trend summary changes shape, so `trends_prompt.md` gets a
   new version and stored answers are not reused. The payload stays numbers and labels
   (INV-17).
5. The Progress screen shows a habit with its evidence folded under it; `masterbench
   habits` and the MCP tool `get_habits` give the same.

**Tests.** The scan's case for F43 (one fault, the real cause first); a track with two
unrelated faults gives two habits; the payload test for INV-17.

**Done when.** One recurring fault reads as one habit with its evidence, on the scan's
case and on Robin's own tracks.

**Risks.** The table is a guess until real tracks say which signals travel together.
That is why it comes after R7, and why it lives in one place that is easy to change.

**Related.** F43, ST4.

## R9 Follow-through on mix notes

**Why.** Claude's notes list issues, each with a fix for the mix and one for the master.
Nothing records whether the next bounce moved the way a note asked. Without that there is
no way to tell whether the notes are worth what they cost, or which kind of note helps.

**Plan.**

1. A note has to point at something that can be measured. Each issue in the reply gets a
   field `watch`: one or more handles chosen from a list the prompt gives, which are this
   project's own labels (a warning's code, a band and a direction, loudness, stereo
   width). It adds a few tokens to a reply and nothing to what is sent beyond the list.
   `prompt.md` gets a new version; notes stored before it have no handles and are left
   out.
2. `notes.follow_through(paths, run)`: when the track has a later bounce (found as in
   R6), each issue is marked moved the right way, unchanged, moved the wrong way, or
   cannot tell. It is worked out on the machine and stored beside the notes. No request
   is made for it.
3. The Analyze screen says, above a new bounce's findings, what became of the last
   notes ("2 of 3 acted on and improved"). The Progress screen keeps the count over all
   tracks, by the impact the note claimed.
4. Later, and only after a look at INV-17: the next request could carry the last notes'
   handles and what became of them, so that a note is not repeated.

**Tests.** A stored set of notes with handles and two bounces, one fixed and one not; an
old set with no handles is skipped without an error; the reply's shape in the fake API.

**Done when.** After a re-bounce the app says which of the last notes were followed by
an improvement, and Progress shows the share over time.

**Honest limit.** An improvement after a note is not proof that the note caused it.

**Related.** R6; Mac item 6a (the first live request has not been made yet).

## R10 Remove the old Gradio app

**Why.** The new app has been the default since 2026-11-30. The old one is frozen, kept
only as `masterbench ui --classic` in case the new one cannot be used on the Mac. It
brings two large dependencies and is the only reason several open items exist (FO-18,
FO-33, FO-40, FO-48). This is the end of slice 10f in `HANDOFF.md`.

**Waits for.** The new app used on the Mac (items 6k to 6p), and Robin's word.

**Plan.**

1. Delete `src/masterbench/ui/`, `tests/test_ui.py`, `scripts/check_player.js` and
   `scripts/check_vocal.js`. `LONGEST_FILES` in `tests/conftest.py` names `test_ui.py`:
   time the files again and bring the list up to date (FO-51).
2. `cli.py`: `--classic` and the "next port" logic go; so does its test in
   `tests/test_cli.py`. `tests/test_vocal_mix.py` imports `ui.vocal_tab`: what it checks
   through it is moved to the engine or dropped.
3. `pyproject.toml` loses `gradio` and `plotly`; the lock file is made again.
4. `mix_assistant.mix` and `from_stems` lose their `notes` parameter, the last way to
   send in one step (FO-40).
5. Docs: the Gradio subsystem, the frozen-subsystem entry, scenario S4, the mention of
   `ui/app.py` in INV-21, the gotchas that name the old app, the README's `--classic`,
   `SYSTEMS_MAP.md`. FO-18, FO-33, FO-40 and FO-48 are closed.
6. Run `/setup-cycle` again, as `CLAUDE.md` asks after this removal.

**Done when.** `uv sync` installs neither package, the suite passes, and "gradio" is
found only where the docs tell the history.

## Also on the list

Recorded in `NOTES.md` ("Ideas, not fixes") with no plan yet: a job indicator that
survives a reload (G1, FO-9; see R5 step B); choosing what enters a blind test (G3); a
repair command for leftovers and index drift (G4; R4's `usage` is its first half); a
second pitch tracker as a test oracle (ST2); run records with paths relative to the data
folder (ST5, FO-6).
