# The Mac trial, in one pass

Everything in MasterBench has been tested on generated audio, on Linux. Nothing has met a
real song or run on the Mac. This is the list of what is still to verify there, in the
order that wastes the least time. `NOTES.md` ("Still to verify on the Mac") holds every
item in full, with the reason for it; the number in brackets after a step is its item
there. This file is the order, the step and what to write down.

How to use it:

- Tick a box when a step is done, and write what you saw on its `Note:` line. "Fine" is a
  useful note.
- When a step fails, write what happened and go on. Only part 1 has to work for the rest
  to make sense; the other parts do not depend on each other.
- Commit the file with your notes, or paste it into the next session. The list at the end
  says what else that session will ask for.

Written on 2026-12-09. A Mac item added to `NOTES.md` after that date gets a step here too.

## Have ready

- Homebrew, and ten minutes for `xcode-select --install` if the Command Line Tools are not
  there.
- One Logic project you can bounce from, and from it, with the master bus bypassed:
  - the mix as a WAV, and once more as an AIFF;
  - its stems (all exported from the same start);
  - the dry lead vocal and the instrumental, bounced from the same start.
- Optional, for part 6: that vocal through Waves Tune and through Flex Pitch (same region,
  same sample rate).
- Five or more reference tracks for one genre, lossless where you have them.
- Two folders for part 7: finished records you trust, and your own mixes before mastering.
- A phone with an SPL meter app (part 9).
- An Anthropic API key, for the two steps that send numbers to Claude. Each shows what it
  would send and what it costs, and asks first.

## Part 1. Install, and the install check

About 20 minutes. The rest depends on this part.

- [ ] The README's setup lines: `brew install uv ffmpeg-full libsndfile rubberband node`,
  `brew link ffmpeg-full` (after `brew unlink ffmpeg` if plain ffmpeg was installed), then
  `uv sync`, which compiles `pyworld` and `diffq`. [2, 3]
  Note (any error, and how long `uv sync` took):
- [ ] `ffmpeg -encoders | grep -E "libvorbis|libopus|aac_at"` lists all three. [2]
  Note:
- [ ] `uv run masterbench init` (or `--icloud`, or `--home PATH`). If the data folder is in
  iCloud Drive, Documents, Desktop, Dropbox, OneDrive or Google Drive, it should say the
  index is kept on this Mac. [6t]
  Note (where the data folder is, and what `init` said about the index):
- [ ] `uv run masterbench doctor`. Let it finish before you start anything else: two first
  analyses at the same moment can crash (FO-53). [6z, 1, 5, 6]
  Note (each row that is not "pass"; which plugin the plugin row hosted, and whether an
  Audio Unit was among them; what the Watch folder, Key for Claude and Notifications rows
  say; how long the whole list took):
- [ ] `uv run masterbench ui`. The first start runs `npm ci` and a build, a minute or so.
  Open it in Safari. [6k, 6q]
  Note (did it come up; if the page loads but nothing in it works in Safari, say so and
  carry on in Chrome: the cross-site guard is the first suspect):
- [ ] In Settings: switch Night and Day, press "Check this install", play the calibration
  noise. [6k, 6z]
  Note (fonts and both themes readable; any row that differs from the terminal's):

## Part 2. The tests on the Mac

About 10 minutes of waiting; read on meanwhile, but start nothing else from MasterBench.

- [ ] Look in iCloud Drive first: is there a `MasterBench` folder, and what is in it? [6r]
  Note:
- [ ] `uv run pytest`, with your plugins installed. It should pass in a few minutes and use
  every core. If a chain test fails, run `uv run pytest -n 0` and say whether it passes
  there. [6y]
  Note (passed or the failing test's name and output; how long it took):
- [ ] Look in iCloud Drive again: nothing was created or changed. [6r]
  Note:

## Part 3. A first real master

About 30 minutes. This is the centre of the tool.

- [ ] Drop the WAV bounce on the Master screen, keep the default genre and reference (add a
  reference first if the genre has none), press Master. [8, 6l]
  Note (how long it took; does the result open with Mix, Master and Reference):
- [ ] Listen to the master: the limiter on 808-heavy material, and whether it is a master
  you would use. [8]
  Note:
- [ ] Press play, then keys 1, 2, 3. Turn Match loudness off and on. Run a blind test and
  reveal it. Watch memory in Activity Monitor with a full-length track. [6l, 7]
  Note (any click or level jump when switching; memory used):
- [ ] In Safari and in Chrome: play, pause, click and drag on the waveform, set and clear a
  loop; press Space twice quickly on a page that has just loaded. With a reference
  shorter than the mix, loop a section near the end and switch to the reference. [6w a–d]
  Note (any click; and would you rather hear the audio while dragging, FO-36):
- [ ] Master the AIFF bounce, a file that has been through iCloud Drive, and one with
  "Broadcast Wave" metadata. All should be taken. [6v a, 8]
  Note (if one is called incomplete or lossy: its first twelve bytes and its size):
- [ ] Start a master and press Cancel while the bar moves. [6ab]
  Note (seconds until it said "Cancelled after"; nothing new under Recent):
- [ ] Start a master and press Ctrl-C in the terminal. It should print which job it is
  stopping, and the prompt should come back when the stage under way is done. Start the
  app again: nothing new under Recent. [6ad]
  Note (the line it printed; seconds until the prompt came back):
- [ ] `uv run masterbench master FILE --genre hip-hop` from the terminal, and once with
  `--match-loudness` against a much louder reference: the summary should say the master
  was turned down, and by how much. [6v d]
  Note:

## Part 4. A second bounce, Compare and Analyze

About 30 minutes.

- [ ] Fix one thing a finding named, bounce again as `Song v2` (or under the same name),
  and drop it on Master. "Since the last bounce" should appear without a click, with what
  you fixed under Cleared or "Still there, better". [6aa]
  Note (was anything listed as new that you can hear was there before; any finding paired
  wrongly):
- [ ] Bounce once more starting a bar later. Does the panel say the bounces were lined up?
  And is a renamed bounce (`Song final`) the same track for you, or not? [6aa]
  Note:
- [ ] Compare: add another master, the encoded versions and the speaker simulations, and
  switch between them. Play each speaker simulation with Match loudness off: none should
  distort. If a streaming preview was made before `ffmpeg-full`, "Encode again" should
  add the Ogg Vorbis version. [6m, 6u a b]
  Note:
- [ ] Analyze: does the tonal balance chart match what you hear, and do the findings? Check
  the key, the sections (`uv run masterbench sections RUN_ID`) and the 808 table
  (`uv run masterbench lowend RUN_ID`). [6m, 6c]
  Note (each finding you disagree with, and each thing you hear that was not found):
- [ ] Set the sections by hand, then analyze a bounce with the ending cut off: the sections
  that remain keep your labels, and the analysis says which marker was left out. [6v c]
  Note:
- [ ] Analyze a mono bounce against a stereo reference: the band differences should look
  like those of the stereo bounce of the same mix. [6v b]
  Note:
- [ ] The first live call to Claude: on Analyze, ask for mix notes. Read the preview, then
  send. Afterwards `spend/` in the data folder holds one record. [6m, 6a]
  Note (the cost shown and the cost recorded; were the notes any use):

## Part 5. Stems, Release and a set

About 40 minutes, more with the slow models.

- [ ] Stems: bring in the Logic stems (choose all the files at once), try a rebalance, and
  master it. [6n]
  Note:
- [ ] Release, for that run: make the instrumental and the a cappella. "Stems versus
  bounce" should be far under -25 dB; if it is poor, export the stems with the mix-bus
  processing off or printed. [6e, 6u c]
  Note (both figures):
- [ ] Stems, for a run with no stems: "Separate this bounce" with the default model. Queue
  a master behind it, cancel the master (it should go at once), then cancel the
  separation (it will finish first). [6n, 6ab]
  Note (minutes the separation took: this decides whether step B of R5 is worth doing):
- [ ] With two stem sets on a track, Release offers "From which stems". [6u d]
  Note:
- [ ] Time each model on one song: `uv run masterbench separate song.wav --model mdx-2`,
  then `roformer-2`, `demucs-4-fast`, `demucs-4`. Does the vocal-to-beat figure match what
  you hear? [4]
  Note (minutes for each):
- [ ] Batch: master two or three bounces as a set. Then start another set and press Cancel
  after the first track is done: the screen should show the set as stopped, "after 1 of
  3", with the master that finished. [6o, 6ad]
  Note:
- [ ] Optional, once a separation has run: `cd web && npm ci && npx playwright install
  chromium`, then `scripts/run_checks.sh`. The five browser checks, the separation with
  your Mac's copy of the model among them. [6ae]
  Note (the last line it printed; any FAIL line):

## Part 6. Vocal

About 45 minutes. Skip the blind test if you have no Waves or Flex Pitch version.

- [ ] `uv run masterbench vocal report vocal.wav`: compare the notes it lists with what you
  hear. On a take with room tone or hum, it should list no note where nobody sings. [6h]
  Note:
- [ ] Vocal screen: bring the dry vocal in, press Check pitch. The note editor should open
  on about half a minute, scroll sideways with the trackpad and zoom with its three
  buttons. Click one note to leave it alone, press Tune, and play original against
  tuned. [6n, 6w e]
  Note:
- [ ] Listen to the tuned vocal: the first and last consonant of a tuned phrase, consonants
  and breaths in the middle of one, a breathy or creaky note, and the room just before
  and after each phrase. In a legato phrase, leave one note alone beside a tuned one,
  with each engine: does the note left alone sound untouched? [6h]
  Note (that last answer settles F42 and FO-16):
- [ ] The blind test that picks the engine:
  `uv run masterbench vocal benchmark vocal.wav --track "Song" --add "Waves=waves.wav" --add "Flex Pitch=flex.wav"`,
  then on the Vocal screen choose the vocal, press Check pitch, and Blind test in the
  player. [6g]
  Note (which engine won: it becomes the presets' default):
- [ ] Vocal Mix: the dry lead and its instrumental, each of the three chains. Listen to
  `lead_vocal.wav` alone first: is the de-esser too much, does the corrective cut take
  something that belongs, do the rider's moves sound natural? [6i]
  Note (and whether the corrective EQ should be on by default, F38):

## Part 7. References, the curve and the survey

About 30 minutes of your time; the surveys run by themselves.

- [ ] Library: add five or more references to one genre, make one the default, build the
  genre's curve. Open a chain and use "Find my plugins". [6c, 6o]
  Note:
- [ ] `uv run masterbench ref suggest song.wav --genre hip-hop` on a few of your mixes, with
  two contrasting references in the genre. Does the ranking match your own judgement?
  Only then set `default_reference = "auto"`. [6j]
  Note (this is also the answer F34 waits for):
- [ ] The survey of records you trust, where a warning should almost never fire:
  `uv run masterbench survey ~/Music/Trusted --genre hip-hop --anonymous --out survey-released.json`
  [6ac]
  Note (how many songs, how long it took, any song left out and why):
- [ ] The survey of your own mixes before mastering, where a warning should fire when the
  fault is there:
  `uv run masterbench survey ~/Music/MyMixes --genre hip-hop --anonymous --out survey-mixes.json`
  [6ac]
  Note (the same; and any warning in the printed table that you know to be wrong):

Both files hold numbers only, and with `--anonymous` no title and no folder name. They are
what the calibration session (R7 in `ROADMAP.md`) reads.

## Part 8. Your plugins

About 20 minutes.

- [ ] A preset round trip with one of your own plugins:
  `uv run masterbench preset add-plugin NAME /path/to/Plugin.vst3`, then master twice
  through it and compare. An Audio Unit as well, and Waves through its WaveShell
  (`--plugin-name`). [1]
  Note:
- [ ] Master a bounce through that chain from the app. If it fails, crashes or sounds wrong
  there but `uv run masterbench master FILE --pre CHAIN` is fine, the plugin needs the
  main thread. [6p]
  Note (this decides step B of R5 as well):

## Part 9. What runs in the background

Spread over a day of ordinary work.

- [ ] `uv run masterbench watch`, then bounce a song from Logic into
  `~/MasterBench/Inbox/<genre>/`: one analysis and a notification. Bounce it again with
  Logic's "Replace": a second analysis. [8, 6s, 6]
  Note (and, with the Inbox in iCloud Drive, whether the terminal shows files being read
  again for no reason):
- [ ] The Quick Action, from `quick_action/README.md`, and the LaunchAgent. [6b, 6]
  Note:
- [ ] Leave the app open in a tab, work in Logic for 40 minutes without looking at it, and
  come back: the session readout should still count from when you started. Does a break
  notification appear after 50 minutes? [6x, 6f]
  Note:
- [ ] `uv run masterbench calibrate` with the phone's SPL meter. [6f]
  Note:
- [ ] `claude mcp add masterbench -- uv run --project "$PWD" masterbench mcp`, then ask it
  to compare two runs, to say what your last bounce changed, and to list your habits. [6d]
  Note:
- [ ] In Settings, change the loudness target and reload the page: it is still there, and
  `settings.toml` has it (any comments you had in the file are gone after the first
  save). Then put a typo in `settings.toml`: every command answers with one line naming
  the file and the setting. [6o, 6w h]
  Note:
- [ ] With "Follow the Mac's appearance" on, switch macOS between light and dark while a
  screen other than Settings is open. With VoiceOver on, follow a link in the nav: the
  new screen's name is read. [6w f g]
  Note:

## What the next session will ask for

- This file, with its notes.
- `survey-released.json` and `survey-mixes.json`.
- The output of `uv run masterbench doctor`, and of any test that failed.
- Your answers to the questions asked along the way:
  - should the audio be heard while dragging on the waveform (FO-36);
  - does a note left alone inside a tuned phrase sound untouched (F42, FO-16);
  - which tuning engine won the blind test;
  - is a renamed bounce the same track, and were shifted bounces lined up (FO-66);
  - did Safari behave differently from Chrome anywhere (FO-62);
  - how long a separation takes, and whether a hosted plugin works from the app (step B
    of R5);
  - should the corrective EQ be on by default (F38), and does "closest reference" match
    your ear (F34).
- Whether the new app can replace the old one. When it can, the old Gradio app is removed
  (R10).
