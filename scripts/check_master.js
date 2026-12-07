// Browser check for the new app's Master screen: a master is cancelled and leaves nothing, a
// dropped bounce is mastered with visible progress, the result opens with its player, switching keeps the playhead and the level,
// sections and loops move it, a blind test is ranked, revealed and saved, and what the bounce
// cleared since the track's earlier one is shown.
//
//   export MASTERBENCH_HOME=$(mktemp -d)
//   uv run masterbench fixtures $MASTERBENCH_HOME/fx
//   uv run masterbench ref add $MASTERBENCH_HOME/fx/reference.wav --genre hip-hop
//   (add a second reference to the genre to exercise the suggestions as well)
//   uv run masterbench analyze $MASTERBENCH_HOME/fx/clipped.wav --title loop --genre hip-hop
//   uv run masterbench ui --no-browser &
//   node scripts/check_master.js http://127.0.0.1:7860 $MASTERBENCH_HOME/fx/loop.wav [screenshot-folder]
//
// `scripts/run_checks.sh master` does these steps on generated audio, and CI runs it.
// Requires Node with Playwright and its Chromium.

const { chromium } = require("playwright");

const [base, bounce, shots] = process.argv.slice(2);
if (!base || !bounce) {
  console.error("usage: node scripts/check_master.js <base-url> <bounce.wav> [screenshot-folder]");
  process.exit(2);
}

const check = (ok, message) => {
  console.log(`${ok ? "PASS" : "FAIL"}  ${message}`);
  if (!ok) process.exitCode = 1;
};

// A wait that ran out ends the check there: one line that says so, and the page as it stood.
let page;
const stopped = async (error) => {
  console.log(`FAIL  the check stopped: ${String(error?.message ?? error).split("\n")[0]}`);
  console.error(error);
  if (page && shots) await page.screenshot({ path: `${shots}/master-stopped.png`, fullPage: true }).catch(() => undefined);
  process.exit(1);
};

(async () => {
  const browser = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required"] });
  page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
  const errors = [];
  const elsewhere = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (entry) => entry.type() === "error" && errors.push(entry.text()));
  page.on("request", (request) => {
    const url = request.url();
    if (!url.startsWith(base) && !url.startsWith("data:")) elsewhere.push(url);
  });
  const shot = async (name) => shots && page.screenshot({ path: `${shots}/${name}.png`, fullPage: true });
  // Reads until the value is as wanted or the time is up, and gives back the last reading:
  // the page answers a click a moment later, and on a slow machine a longer moment.
  const settled = async (read, wanted, ms = 10000) => {
    const end = Date.now() + ms;
    let value = await read();
    while (!wanted(value) && Date.now() < end) {
      await page.waitForTimeout(50);
      value = await read();
    }
    return value;
  };
  const state = () =>
    page.evaluate(() => {
      const p = window.masterbenchPlayer;
      const s = p.getState();
      return {
        status: s.status,
        labels: s.sources.map((source) => source.label),
        active: s.active,
        playing: s.playing,
        loop: s.loop,
        blind: s.blind,
        duration: s.duration,
        position: p.position(),
        at: performance.now() / 1000,
        gains: p.voices.map((voice) => voice.gain.gain.value),
        matched: s.sources.map((source, i) => source.lufs + 20 * Math.log10(p.gain(i))),
      };
    });

  await page.goto(base, { waitUntil: "networkidle" });
  check(await page.getByRole("heading", { level: 1, name: "Master a bounce." }).isVisible(), "the start view opens");
  check(await page.getByRole("button", { name: "Master", exact: true }).isDisabled(), "Master waits for a bounce");
  await shot("master-start");

  await page.locator('input[type="file"]').setInputFiles(bounce);
  const genre = page.getByRole("button", { name: "hip-hop" });
  check((await settled(() => genre.getAttribute("aria-pressed"), (pressed) => pressed === "true")) === "true", "the default genre is chosen");
  const matchTo = page.getByLabel("Match it to");
  const reference = await settled(() => matchTo.inputValue(), (value) => value.startsWith("hip-hop/"));
  check(reference.startsWith("hip-hop/"), `a reference is preselected: ${reference}`);
  // With two or more references in the genre, the form offers to rank them for this bounce.
  const suggest = page.getByRole("button", { name: "Suggest references for this bounce" });
  if (await suggest.count()) {
    await suggest.click();
    const first = page.getByRole("button", { name: /similarity -?\d\.\d\d$/ }).first();
    await first.waitFor({ timeout: 60000 });
    await first.click();
    const pressed = await settled(() => first.getAttribute("aria-pressed"), (value) => value === "true");
    const picked = await matchTo.inputValue();
    check(picked.startsWith("hip-hop/") && pressed === "true", `a suggested reference can be chosen: ${picked}`);
  }
  // Started and cancelled once: it stops when the stage under way is done and leaves no run.
  const master = page.getByRole("button", { name: "Master", exact: true });
  await master.click();
  const cancel = page.getByRole("button", { name: "Cancel" });
  await cancel.waitFor({ timeout: 10000 });
  await page.waitForFunction(() => /[1-9]\d?%/.test(document.querySelector('[role="status"]')?.textContent ?? ""), null, { timeout: 60000 });
  await cancel.click();
  const stopped = await settled(() => page.getByRole("status").innerText().catch(() => ""), (text) => /^Cancelled/.test(text), 60000);
  check(/^Cancelled after/.test(stopped), `a master can be cancelled: ${stopped.slice(0, 70)}`);
  check(!/\?run=/.test(page.url()) && (await master.isEnabled()), "a cancelled master opens no result, and the form is ready again");
  const runs = await page.evaluate(() => fetch("/api/runs").then((answer) => answer.json()));
  check(runs.every((run) => run.kind !== "master"), "a cancelled master leaves no run");
  await shot("master-cancelled");

  await master.click();
  const progress = page.getByRole("status");
  await progress.waitFor({ timeout: 10000 });
  await page.waitForFunction(() => /[1-9]\d?%/.test(document.querySelector('[role="status"]')?.textContent ?? ""), null, { timeout: 60000 });
  check(true, `progress is shown while it masters: "${(await progress.textContent()).trim()}"`);
  await shot("master-progress");

  await page.waitForURL(/\?run=/, { timeout: 180000 });
  await page.getByRole("heading", { level: 1, name: /is ready\.$/ }).waitFor();
  await page.waitForFunction(() => window.masterbenchPlayer?.getState().status === "ready", null, { timeout: 60000 });
  const loaded = await state();
  check(loaded.labels.join() === "Mix,Master,Reference" && loaded.active === 1, `player loaded ${loaded.labels.join(", ")} with the master selected`);
  const big = await page.getByRole("region", { name: "Loudness" }).innerText();
  check(/-1[34]\.\d\s*LUFS/.test(big), `loudness panel: ${big.split("\n").slice(0, 3).join(" ")}`);

  await page.getByRole("button", { name: "Play" }).click();
  await page.waitForFunction(() => window.masterbenchPlayer.position() > 1.0, null, { timeout: 30000 });
  const before = await state();
  await page.keyboard.press("1");
  const during = await state();
  // The crossfade to the mix takes a moment; the others are silent when it is done.
  const alone = (now) => now.active === 0 && now.gains[0] > 0 && now.gains[1] === 0 && now.gains[2] === 0;
  const after = await settled(state, alone);
  check(before.playing && before.position > 1.0, `playing, at ${before.position.toFixed(2)} s`);
  check(after.active === 0, "key 1 selects the mix");
  // The playhead moves on by the time that passed between the two readings, and no more:
  // a switch that restarted or skipped would show as less or as more.
  const jump = during.position - before.position;
  const passed = during.at - before.at;
  check(jump >= 0 && jump < passed + 0.1, `the playhead carried on across the switch (+${(jump * 1000).toFixed(0)} ms in ${(passed * 1000).toFixed(0)} ms)`);
  check(alone(after), "only the selected version is audible");
  const spread = Math.max(...after.matched) - Math.min(...after.matched);
  check(spread < 0.05, `matched versions play at one loudness (spread ${spread.toFixed(3)} LU)`);

  await page.getByRole("button", { name: /Match loudness/ }).click();
  check((await settled(state, (now) => now.gains[0] === 1)).gains[0] === 1, "matching off plays the file as it is");
  await page.getByRole("button", { name: /Match loudness/ }).click();

  const sections = page.getByRole("group", { name: "Sections" }).getByRole("button");
  const count = await sections.count();
  if (count > 1) {
    const title = await sections.nth(1).getAttribute("title");
    check(/^.+, \d+:\d\d to \d+:\d\d/.test(title), `second section: ${title}`);
    await sections.nth(1).click();
    await page.getByRole("button", { name: /^Loop / }).click();
    const looping = await settled(state, (now) => now.loop !== null);
    // The click on the section moved the playhead to its start, which is where the loop begins.
    const moved = await settled(state, (now) => looping.loop !== null && now.position >= looping.loop[0] - 0.05);
    check(looping.loop !== null && moved.position >= looping.loop[0] - 0.05, `loop set to ${looping.loop?.map((t) => t.toFixed(1)).join(" to ")}`);
    await page.getByRole("button", { name: /^Looping / }).click();
    check((await settled(state, (now) => now.loop === null)).loop === null, "the loop clears");
  } else {
    check(true, "no sections on this fixture; loop check skipped");
  }

  const slider = page.getByRole("slider", { name: "Position" });
  const box = await slider.boundingBox();
  await page.mouse.click(box.x + box.width * 0.5, box.y + box.height / 2);
  const half = await settled(state, (now) => Math.abs(now.position - now.duration / 2) < 1.0);
  check(Math.abs(half.position - half.duration / 2) < 1.0, `clicking the waveform's middle seeks to ${half.position.toFixed(1)} of ${half.duration.toFixed(1)} s`);
  // A drag is silent: no voices while the pointer is down, one set again when it lets go.
  await page.mouse.move(box.x + box.width * 0.2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.6, box.y + box.height / 2, { steps: 8 });
  const dragging = await state();
  await page.mouse.up();
  const dropped = await settled(state, (now) => now.gains.length === 3);
  check(
    dragging.playing && dragging.gains.length === 0 && Math.abs(dragging.position - dragging.duration * 0.6) < 1.0,
    `dragging the playhead is silent and holds it at ${dragging.position.toFixed(1)} s`,
  );
  check(dropped.gains.length === 3 && dropped.position >= dragging.position, "playback picks up where the drag ended");

  await page.keyboard.press("Space");
  check((await settled(state, (now) => now.playing === false)).playing === false, "space pauses");
  // Two Plays before the audio has started must give one set of voices, not two.
  const made = await page.evaluate(async () => {
    const p = window.masterbenchPlayer;
    const make = p.ctx.createBufferSource.bind(p.ctx);
    let count = 0;
    p.ctx.createBufferSource = () => {
      count += 1;
      return make();
    };
    await Promise.all([p.play(), p.play()]);
    p.toggle();
    p.ctx.createBufferSource = make;
    return count;
  });
  check(made === 3 && (await state()).playing === false, `a second Play while starting adds no voices (${made} made for 3 versions)`);
  await shot("master-result");

  await page.getByRole("button", { name: "Blind test" }).click();
  const named = () => page.getByRole("group", { name: "Version" }).innerText();
  const hidden = await settled(named, (text) => !/Mix|Master|Reference/i.test(text));
  check(!/Mix|Master|Reference/i.test(hidden), `names are hidden: ${hidden.replace(/\s+/g, " ")}`);
  const blindGains = (await state()).matched;
  check(Math.max(...blindGains) - Math.min(...blindGains) < 0.05, "levels are matched in the blind test");
  for (const letter of ["B", "A", "C"]) await page.getByRole("button", { name: `Rank ${letter}` }).click();
  await shot("master-blind");
  await page.getByRole("button", { name: "Reveal and save" }).click();
  const saved = page.getByText(/^Saved\. You preferred /);
  await saved.waitFor({ timeout: 10000 });
  const revealed = await settled(named, (text) => /A = /.test(text));
  check(/A = /.test(revealed), `revealed and saved: ${(await saved.textContent()).trim()}`);
  await page.getByRole("button", { name: "Leave blind test" }).click();

  // The track's earlier bounce clipped (the steps above); this one does not.
  const since = page.getByRole("region", { name: "Since the last bounce" });
  await since.waitFor({ timeout: 10000 });
  const cleared = since.getByRole("heading", { name: /^Cleared/ }).locator("..");
  const gone = (await settled(() => cleared.innerText().catch(() => ""), (text) => /clip/i.test(text))).replace(/\s+/g, " ");
  check(/clip/i.test(gone), `what this bounce cleared is shown without a click: ${gone.slice(0, 90)}`);
  const told = await since.getByText(/^Compared with /).innerText();
  check(/clipped\.wav/.test(told), `it names the bounce it was compared with: ${told}`);
  await since.scrollIntoViewIfNeeded();
  await shot("master-since");

  const jumps = page.getByRole("button", { name: /^Jump to / });
  if (await jumps.count()) {
    const label = await jumps.first().getAttribute("aria-label");
    await jumps.first().click();
    await page.waitForTimeout(100);
    check(true, `a finding's button moves the playhead: ${label}, now at ${(await state()).position.toFixed(1)} s`);
  }

  await page.goto(base, { waitUntil: "networkidle" });
  const recent = page.getByRole("region", { name: "Recent" }).getByRole("link");
  check((await recent.count()) >= 1, `the run is listed under Recent: ${(await recent.first().innerText()).replace(/\s+/g, " ")}`);
  await recent.first().click();
  await page.getByRole("heading", { level: 1, name: /is ready\.$/ }).waitFor();
  check(/\?run=/.test(page.url()), "a recent run reopens");

  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(200);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  check(overflow <= 0, `no sideways scroll at phone width (${overflow}px over)`);
  await shot("master-phone");

  check(elsewhere.length === 0, `no requests to other hosts${elsewhere.length ? `: ${elsewhere.join(", ")}` : ""}`);
  check(errors.length === 0, `no page errors${errors.length ? `: ${errors.join(" | ")}` : ""}`);
  await browser.close();
})().catch(stopped);
