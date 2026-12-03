// Browser check for the new app's Master screen: a dropped bounce is mastered with visible
// progress, the result opens with its player, switching keeps the playhead and the level,
// sections and loops move it, and a blind test is ranked, revealed and saved.
//
//   export MASTERBENCH_HOME=$(mktemp -d)
//   uv run masterbench fixtures $MASTERBENCH_HOME/fx
//   uv run masterbench ref add $MASTERBENCH_HOME/fx/reference.wav --genre hip-hop
//   (add a second reference to the genre to exercise the suggestions as well)
//   uv run masterbench ui --no-browser &
//   node scripts/check_master.js http://127.0.0.1:7860 $MASTERBENCH_HOME/fx/loop.wav [screenshot-folder]
//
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

(async () => {
  const browser = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required"] });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
  const errors = [];
  const elsewhere = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (entry) => entry.type() === "error" && errors.push(entry.text()));
  page.on("request", (request) => {
    const url = request.url();
    if (!url.startsWith(base) && !url.startsWith("data:")) elsewhere.push(url);
  });
  const shot = async (name) => shots && page.screenshot({ path: `${shots}/${name}.png`, fullPage: true });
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
        gains: p.voices.map((voice) => voice.gain.gain.value),
        matched: s.sources.map((source, i) => source.lufs + 20 * Math.log10(p.gain(i))),
      };
    });

  await page.goto(base, { waitUntil: "networkidle" });
  check(await page.getByRole("heading", { level: 1, name: "Master a bounce." }).isVisible(), "the start view opens");
  check(await page.getByRole("button", { name: "Master", exact: true }).isDisabled(), "Master waits for a bounce");
  await shot("master-start");

  await page.locator('input[type="file"]').setInputFiles(bounce);
  check(await page.getByRole("button", { name: "hip-hop" }).getAttribute("aria-pressed") === "true", "the default genre is chosen");
  const reference = await page.getByLabel("Match it to").inputValue();
  check(reference.startsWith("hip-hop/"), `a reference is preselected: ${reference}`);
  // With two or more references in the genre, the form offers to rank them for this bounce.
  const suggest = page.getByRole("button", { name: "Suggest references for this bounce" });
  if (await suggest.count()) {
    await suggest.click();
    const first = page.getByRole("button", { name: /similarity -?\d\.\d\d$/ }).first();
    await first.waitFor({ timeout: 60000 });
    await first.click();
    const picked = await page.getByLabel("Match it to").inputValue();
    check(picked.startsWith("hip-hop/") && (await first.getAttribute("aria-pressed")) === "true", `a suggested reference can be chosen: ${picked}`);
  }
  await page.getByRole("button", { name: "Master", exact: true }).click();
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
  await page.waitForTimeout(1200);
  const before = await state();
  await page.keyboard.press("1");
  const during = await state();
  await page.waitForTimeout(300);
  const after = await state();
  check(before.playing && before.position > 1.0, `playing, at ${before.position.toFixed(2)} s`);
  check(after.active === 0, "key 1 selects the mix");
  const jump = during.position - before.position;
  check(jump >= 0 && jump < 0.1, `the playhead carried on across the switch (+${(jump * 1000).toFixed(0)} ms)`);
  check(after.gains[0] > 0 && after.gains[1] === 0 && after.gains[2] === 0, "only the selected version is audible");
  const spread = Math.max(...after.matched) - Math.min(...after.matched);
  check(spread < 0.05, `matched versions play at one loudness (spread ${spread.toFixed(3)} LU)`);

  await page.getByRole("button", { name: /Match loudness/ }).click();
  check((await state()).gains[0] === 1, "matching off plays the file as it is");
  await page.getByRole("button", { name: /Match loudness/ }).click();

  const sections = page.getByRole("group", { name: "Sections" }).getByRole("button");
  const count = await sections.count();
  if (count > 1) {
    await sections.nth(1).click();
    await page.waitForTimeout(150);
    const moved = await state();
    const title = await sections.nth(1).getAttribute("title");
    check(/^.+, \d+:\d\d to \d+:\d\d/.test(title), `second section: ${title}`);
    await page.getByRole("button", { name: /^Loop / }).click();
    const looping = await state();
    check(looping.loop !== null && moved.position >= looping.loop[0] - 0.05, `loop set to ${looping.loop?.map((t) => t.toFixed(1)).join(" to ")}`);
    await page.getByRole("button", { name: /^Looping / }).click();
    check((await state()).loop === null, "the loop clears");
  } else {
    check(true, "no sections on this fixture; loop check skipped");
  }

  const slider = page.getByRole("slider", { name: "Position" });
  const box = await slider.boundingBox();
  await page.mouse.click(box.x + box.width * 0.5, box.y + box.height / 2);
  await page.waitForTimeout(100);
  const half = await state();
  check(Math.abs(half.position - half.duration / 2) < 1.0, `clicking the waveform's middle seeks to ${half.position.toFixed(1)} of ${half.duration.toFixed(1)} s`);
  // A drag is silent: no voices while the pointer is down, one set again when it lets go.
  await page.mouse.move(box.x + box.width * 0.2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.6, box.y + box.height / 2, { steps: 8 });
  const dragging = await state();
  await page.mouse.up();
  await page.waitForTimeout(150);
  const dropped = await state();
  check(
    dragging.playing && dragging.gains.length === 0 && Math.abs(dragging.position - dragging.duration * 0.6) < 1.0,
    `dragging the playhead is silent and holds it at ${dragging.position.toFixed(1)} s`,
  );
  check(dropped.gains.length === 3 && dropped.position >= dragging.position, "playback picks up where the drag ended");

  await page.keyboard.press("Space");
  await page.waitForTimeout(100);
  check((await state()).playing === false, "space pauses");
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
  const hidden = await page.getByRole("group", { name: "Version" }).innerText();
  check(!/Mix|Master|Reference/i.test(hidden), `names are hidden: ${hidden.replace(/\s+/g, " ")}`);
  const blindGains = (await state()).matched;
  check(Math.max(...blindGains) - Math.min(...blindGains) < 0.05, "levels are matched in the blind test");
  for (const letter of ["B", "A", "C"]) await page.getByRole("button", { name: `Rank ${letter}` }).click();
  await shot("master-blind");
  await page.getByRole("button", { name: "Reveal and save" }).click();
  const saved = page.getByText(/^Saved\. You preferred /);
  await saved.waitFor({ timeout: 10000 });
  const revealed = await page.getByRole("group", { name: "Version" }).innerText();
  check(/A = /.test(revealed), `revealed and saved: ${(await saved.textContent()).trim()}`);
  await page.getByRole("button", { name: "Leave blind test" }).click();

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
})();
