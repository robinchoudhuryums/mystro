// Browser check for the new app's Compare and Analyze screens, on a track that has been
// mastered twice (so there is another master to add).
//
//   export MASTERBENCH_HOME=$(mktemp -d)
//   uv run masterbench fixtures $MASTERBENCH_HOME/fx
//   uv run masterbench ref add $MASTERBENCH_HOME/fx/reference.wav --genre hip-hop
//   uv run masterbench master $MASTERBENCH_HOME/fx/loop.wav --genre hip-hop
//   uv run masterbench master $MASTERBENCH_HOME/fx/loop.wav --genre hip-hop --lufs -10
//   uv run masterbench ui --no-browser &
//   node scripts/check_screens.js http://127.0.0.1:7860 [screenshot-folder]
//
// Nothing is sent to Claude: the notes step stops at the preview.
// `scripts/run_checks.sh screens` does these steps on generated audio, and CI runs it.
// Requires Node with Playwright and its Chromium.

const { chromium } = require("playwright");

const [base, shots] = process.argv.slice(2);
if (!base) {
  console.error("usage: node scripts/check_screens.js <base-url> [screenshot-folder]");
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
  if (page && shots) await page.screenshot({ path: `${shots}/screens-stopped.png`, fullPage: true }).catch(() => undefined);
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
  const ready = () =>
    page.waitForFunction(() => window.masterbenchPlayer?.getState().status === "ready", null, { timeout: 90000 });
  const state = () =>
    page.evaluate(() => {
      const p = window.masterbenchPlayer;
      const s = p.getState();
      return {
        ids: s.sources.map((source) => source.id),
        active: s.active,
        loop: s.loop,
        position: p.position(),
        at: performance.now() / 1000,
        matched: s.sources.map((source, i) => source.lufs + 20 * Math.log10(p.gain(i))),
      };
    });

  // Compare
  await page.goto(`${base}/compare`, { waitUntil: "networkidle" });
  await page.getByRole("heading", { level: 1, name: /side by side\.$/ }).waitFor();
  await ready();
  const versions = page.getByRole("group", { name: "Version" });
  const first = await state();
  check(first.ids.slice(0, 3).join() === "mix,master,reference", `the newest run opens with ${first.ids.join(", ")}`);
  const listed = (words) => settled(() => versions.innerText(), (text) => words.test(text));
  check(/LUFS, (played|as it is)/.test(await listed(/LUFS, (played|as it is)/)), "each version says what it is played at");

  const other = page.getByRole("group", { name: "Other masters of this track" }).getByRole("checkbox");
  check((await other.count()) >= 1, "another master of the track is offered");
  await other.first().check();
  await page.waitForFunction(() => window.masterbenchPlayer?.getState().sources.some((s) => s.id.startsWith("master_")), null, { timeout: 90000 });
  await ready();
  check(/Master at /.test(await listed(/Master at /)), "the other master joins the list");

  // On a second run of this check the previews already exist and the buttons say "again".
  await page.getByRole("button", { name: /As the streaming services encode it|Encode again/ }).click();
  await page.getByRole("region", { name: "After streaming" }).waitFor({ timeout: 120000 });
  const streaming = await page.getByRole("region", { name: "After streaming" }).innerText();
  check(/dBTP/.test(streaming), `after streaming: ${streaming.split("\n").slice(2, 6).join(" ")}`);
  await page.getByRole("button", { name: /On a phone, earbuds, a car|Simulate again/ }).click();
  await page.getByRole("status").waitFor({ state: "detached", timeout: 120000 }).catch(() => undefined);
  await page.getByRole("region", { name: "On other speakers" }).waitFor({ timeout: 120000 });
  // The panel is drawn before the player has taken the new versions in and decoded them.
  await page
    .waitForFunction(
      () => {
        const s = window.masterbenchPlayer?.getState();
        return s?.status === "ready" && s.sources.filter((source) => source.id.startsWith("speaker_")).length >= 3;
      },
      null,
      { timeout: 90000 },
    )
    .catch(() => undefined);
  const full = await state();
  const groups = (prefix) => full.ids.filter((id) => id.startsWith(prefix)).length;
  check(groups("codec_") >= 1 && groups("speaker_") >= 3, `encoded and simulated versions are in the player: ${full.ids.length} versions`);
  const spread = Math.max(...full.matched) - Math.min(...full.matched);
  check(spread < 0.05, `all ${full.ids.length} versions are matched (spread ${spread.toFixed(3)} LU)`);

  await page.getByRole("button", { name: "Play", exact: true }).click();
  await page.waitForFunction(() => window.masterbenchPlayer.position() > 0.5, null, { timeout: 30000 });
  const before = await state();
  await page.keyboard.press("5");
  const after = await settled(state, (now) => now.active === 4, 2000);
  // The playhead moves on by the time that passed between the two readings, and no more.
  const jump = after.position - before.position;
  check(after.active === 4 && jump >= 0 && jump < after.at - before.at + 0.1, "key 5 switches without moving the playhead");
  await page.getByRole("button", { name: "Loop from here" }).click();
  await page.waitForTimeout(600);
  await page.getByRole("button", { name: "Loop to here" }).click();
  const looped = await settled(state, (now) => now.loop !== null);
  check(looped.loop !== null && looped.loop[1] > looped.loop[0], `a free loop is set: ${looped.loop?.map((t) => t.toFixed(2)).join(" to ")}`);
  await page.getByRole("button", { name: "Clear loop" }).click();
  check((await settled(state, (now) => now.loop === null)).loop === null, "the loop clears");
  await page.keyboard.press("Space");
  await shot("compare");

  await page.getByRole("button", { name: "Put this aside for later" }).click();
  await page.getByText(/is put aside/).waitFor();
  check(true, "the comparison is put aside for a later session");

  // Analyze
  await page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name: /Analyze/ }).click();
  await page.getByRole("heading", { level: 1, name: "What the mix is doing." }).waitFor();
  const chart = page.getByRole("img", { name: /^Spectrum of the mix against/ });
  await chart.waitFor();
  check((await chart.locator("path").count()) >= 2, `the chart is drawn: ${await chart.getAttribute("aria-label")}`);
  const bands = await page.getByRole("table", { name: /Each band against/ }).innerText();
  check(/sub/i.test(bands) && /air/i.test(bands) && /mix/i.test(bands), "the seven bands are tabled for mix and master");
  const song = page.getByRole("region", { name: "Song" });
  const heard = await settled(() => song.innerText(), (text) => /F minor/.test(text) && /140 BPM/.test(text));
  check(/F minor/.test(heard) && /140 BPM/.test(heard), "key and tempo are shown");
  const bass = await page.getByRole("region", { name: "Bass tuning" }).innerText();
  check(/\+35/.test(bass) && /sharp/.test(bass), "the sharp bass note is called out");

  // Both runs are of one file, so there is no earlier bounce; the other run can still be named.
  const since = page.getByRole("region", { name: "Since the last bounce" });
  await since.waitFor({ timeout: 10000 });
  const why = await since.getByText(/^Every earlier run/).innerText();
  check(/no earlier bounce/.test(why), `a run with no earlier bounce says why: ${why}`);
  const others = since.getByLabel("Compare with");
  await others.selectOption({ index: 1 });
  const named = page.getByRole("region", { name: "Since an earlier run" });
  await named.getByText(/^Compared with /).waitFor({ timeout: 10000 });
  const warned = await named.getByText(/Both runs are of the same file/).innerText();
  check(/not from the mix/.test(warned), `another run can be picked, with a warning when it is the same file: ${warned.slice(0, 60)}`);

  await song.getByText("Fix the sections or the key").click();
  await song.getByLabel("Key").fill("g minor");
  await song.getByRole("button", { name: "Save the key" }).click();
  await song.getByText(/Key set to G minor/).waitFor();
  await song.getByLabel("Key").fill("");
  await song.getByRole("button", { name: "Save the key" }).click();
  await song.getByText(/detected again/).waitFor();
  check(true, "the key can be set by hand and cleared");

  const notes = page.getByRole("region", { name: "Mix notes from Claude" });
  await notes.getByLabel("What are you going for?").fill("Dark and heavy");
  await notes.getByRole("button", { name: "See what would be sent" }).click();
  await notes.getByText(/Spent this month/).waitFor();
  await notes.getByText("Exactly what would be sent").click();
  const payload = JSON.parse(await notes.locator("pre").innerText());
  check(payload.intent === "Dark and heavy", "the preview shows the exact numbers, with the intent");
  check(!/\/(tmp|Users|home)\//.test(JSON.stringify(payload)), "no file path is in what would be sent");
  check(await notes.getByRole("button", { name: /^Send/ }).isVisible(), "sending is a separate, second step");
  await shot("analyze");

  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(200);
  const analyzeOver = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  await shot("analyze-phone");
  await page.goto(`${base}/compare`, { waitUntil: "networkidle" });
  await page.getByRole("heading", { level: 1, name: /side by side\.$/ }).waitFor();
  const compareOver = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  check(analyzeOver <= 0 && compareOver <= 0, `no sideways scroll at phone width (${analyzeOver}px, ${compareOver}px over)`);

  check(elsewhere.length === 0, `no requests to other hosts${elsewhere.length ? `: ${elsewhere.join(", ")}` : ""}`);
  check(errors.length === 0, `no page errors${errors.length ? `: ${errors.join(" | ")}` : ""}`);
  await browser.close();
})().catch(stopped);
