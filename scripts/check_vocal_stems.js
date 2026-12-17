// Browser check for the new app's Vocal and Stems screens: a dry vocal is brought in,
// checked, a note is left alone in the editor, it is tuned and played; then stems are
// imported, a rebalance is mastered, and its instrumental and a cappella are made. With
// SEPARATE=1 the bounce is also separated with the real model, which has to be in the state
// folder's models/ already or be downloaded (about 70 MB); without it that part is skipped.
//
//   export MASTERBENCH_HOME=$(mktemp -d)
//   uv run masterbench fixtures $MASTERBENCH_HOME/fx
//   uv run masterbench ref add $MASTERBENCH_HOME/fx/reference.wav --genre hip-hop
//   uv run masterbench ui --no-browser &
//   node scripts/check_vocal_stems.js http://127.0.0.1:7860 $MASTERBENCH_HOME/fx/vocal.wav <stems-folder> [screenshot-folder]
//
// <stems-folder> holds at least two stems exported from one project (WAV files).
// `scripts/run_checks.sh vocal_stems` does these steps on generated audio, and CI runs it.
// Requires Node with Playwright and its Chromium.

const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const [base, vocal, stemsFolder, shots] = process.argv.slice(2);
if (!base || !vocal || !stemsFolder) {
  console.error("usage: node scripts/check_vocal_stems.js <base-url> <vocal.wav> <stems-folder> [screenshot-folder]");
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
  if (page && shots) await page.screenshot({ path: `${shots}/vocal_stems-stopped.png`, fullPage: true }).catch(() => undefined);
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

  // Vocal: bring in, check, edit, tune
  await page.goto(`${base}/vocal`, { waitUntil: "networkidle" });
  await page.getByRole("heading", { level: 1, name: "Tune the lead." }).waitFor();
  await page.getByText("Bring in a new vocal").waitFor();
  await page.getByLabel("A dry vocal from Logic").setInputFiles(vocal);
  await page.getByLabel("Track it belongs to").fill("Check Song");
  await page.getByRole("button", { name: "Bring it in" }).click();
  await page.getByRole("region", { name: "The vocal" }).waitFor({ timeout: 60000 });
  const named = await settled(() => page.url(), (url) => /vocal=check-song%2F|vocal=check-song\//.test(url));
  check(/vocal=check-song%2F|vocal=check-song\//.test(named), "the vocal is brought in and named in the address");

  await page.getByRole("textbox", { name: /^Key/ }).fill("F minor");
  await page.getByRole("button", { name: "Check pitch" }).click();
  const notes = page.getByRole("button", { name: /^Note \d+, sung / });
  await notes.first().waitFor({ timeout: 120000 });
  const count = await notes.count();
  const labels = await notes.evaluateAll((all) => all.map((note) => note.getAttribute("aria-label")));
  const sharp = labels.filter((label) => /(2\d|3\d) cents sharp/.test(label));
  check(count === 8 && sharp.length === 2, `${count} notes drawn, ${sharp.length} of them sharp: ${sharp.join(" | ")}`);

  // Zoomed in, the roll is wider than its view and scrolls; a note still takes a click.
  const zoom = page.getByRole("group", { name: "Zoom" });
  const widths = () => page.locator("[class*='_view_']").evaluate((view) => [view.scrollWidth, view.clientWidth]);
  const [fitted, across] = await widths();
  await zoom.getByRole("button", { name: "Zoom in" }).click();
  const [zoomed] = await settled(widths, ([wide]) => wide >= across * 1.9);
  check(fitted <= across + 1 && zoomed >= across * 1.9, `zooming in doubles the roll (${zoomed}px in a ${across}px view)`);
  // What a note's label says once the page has answered the click or the key.
  const says = (note, words) => settled(() => note.getAttribute("aria-label"), (label) => words.test(label));
  const last = page.getByRole("button", { name: /^Note 8, / });
  await last.click();
  check(/left alone/.test(await says(last, /left alone/)), "a note out of view is scrolled to and clicked");
  await last.click();
  await says(last, /goes to/);
  await zoom.getByRole("button", { name: "Show all" }).click();
  check((await settled(widths, ([wide]) => wide <= across + 1))[0] <= across + 1, "Show all fits the vocal again");

  const sixth = page.getByRole("button", { name: /^Note 6, / });
  await sixth.click();
  check(/left alone/.test(await says(sixth, /left alone/)), "a click leaves a note alone");
  await sixth.click();
  check(/goes to/.test(await says(sixth, /goes to/)), "a second click undoes it");
  await sixth.focus();
  await page.keyboard.press("ArrowUp");
  const sent = await says(sixth, /set by hand/);
  check(/set by hand/.test(sent), `the up arrow sends it elsewhere: ${sent}`);
  await page.keyboard.press("ArrowDown");
  await sixth.click();
  check(/left alone/.test(await says(sixth, /left alone/)), "note 6 is left alone for the tune");
  await shot("vocal-editor");

  await page.getByText("Advanced: scale, retune speed, humanize, engine").click();
  const scales = await page.getByLabel("Scale").locator("option").allTextContents();
  check(scales.includes("minor pentatonic") && (await page.getByLabel("Or only these notes").isVisible()), "another scale or a hand-picked set of notes can be chosen");

  await page.getByRole("button", { name: "Tune", exact: true }).click();
  await page.getByText("notes tuned; the rest were fine or left alone").waitFor({ timeout: 180000 });
  const tiles = await page.getByText(/^\d+ of \d+$/).first().innerText();
  check(tiles === "1 of 8", `one note was tuned and one left alone: ${tiles}`);
  // The tuned version joins the player a moment after the tiles are drawn.
  const versions = await settled(
    () => page.getByRole("group", { name: "Version" }).innerText(),
    (text) => /original/i.test(text) && /natural/i.test(text),
    30000,
  );
  check(/original/i.test(versions) && /natural/i.test(versions), "original and tuned are in the player");
  await ready();
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await page.waitForFunction(() => window.masterbenchPlayer.position() > 0.3, null, { timeout: 30000 });
  await page.keyboard.press("1");
  const heard = () =>
    page.evaluate(() => {
      const p = window.masterbenchPlayer;
      return { active: p.getState().active, position: p.position() };
    });
  const playing = await settled(heard, (now) => now.active === 0, 2000);
  check(playing.active === 0 && playing.position > 0.3, "tuned and original switch while playing");
  await page.keyboard.press("Space");
  await shot("vocal-tuned");

  // The original stands in for "the same vocal tuned elsewhere": it has the right length.
  await page.getByText("Add a version tuned elsewhere, to compare blind").click();
  await page.getByLabel("The same vocal, tuned in Waves or Flex Pitch").setInputFiles(vocal);
  await page.getByLabel("What made it").fill("Outside tool");
  await page.getByRole("button", { name: "Add it to the player" }).click();
  await page.getByRole("group", { name: "Version" }).getByText(/outside tool/i).waitFor({ timeout: 60000 });
  check(true, "a version tuned elsewhere joins the player");

  // Vocal Mix opens with the tuned version on offer
  await page.getByRole("link", { name: "Vocal Mix" }).click();
  await page.getByRole("heading", { level: 1, name: "Vocal plus beat, in one go." }).waitFor();
  const tuned = page.getByLabel("Or one you tuned here");
  // The list is drawn once the screen's choices have arrived, a moment after its heading.
  await tuned.waitFor({ timeout: 10000 }).catch(() => undefined);
  check((await settled(() => tuned.locator("option").count(), (count) => count >= 2)) >= 2, "the tuned vocal is offered as the lead for a mix");
  check(await page.getByRole("button", { name: "Mix and master" }).isDisabled(), "mixing waits for a vocal and a beat");
  await page.getByText("More: rider range, room in the beat, ad-libs").click();
  const more = ["How far the rider may move", "Dip in the beat under the vocal", "Duck the whole beat in the hooks", "Where ad-libs sit"];
  const shown = await Promise.all(more.map((label) => page.getByLabel(label).isVisible()));
  check(shown.every(Boolean) && (await page.getByLabel("Master toward the genre's curve, not a reference").isVisible()), "the rider, dip, duck, ad-lib and curve options are there");
  await shot("vocal-mix");

  // Stems: import, see the balance, rebalance and master
  await page.goto(`${base}/stems`, { waitUntil: "networkidle" });
  const files = fs.readdirSync(stemsFolder).filter((name) => name.endsWith(".wav")).map((name) => path.join(stemsFolder, name));
  await page.getByLabel("The stems: choose all of them at once").setInputFiles(files);
  await page.getByRole("region", { name: "Stems from Logic" }).getByLabel("Track title").fill("Stem Song");
  await page.getByRole("region", { name: "Stems from Logic" }).getByLabel("Genre").selectOption("hip-hop");
  await page.getByRole("button", { name: "Bring them in" }).click();
  await page.getByRole("heading", { level: 1, name: "Stem Song, taken apart." }).waitFor({ timeout: 180000 });
  const sliders = page.getByRole("region", { name: "Stems", exact: true }).getByRole("slider");
  check((await settled(() => sliders.count(), (count) => count === files.length)) === files.length, `${files.length} stems are listed with a gain each`);
  const sits = await settled(() => page.getByRole("region", { name: "How it sits" }).innerText(), (text) => /Vocal against the beat/.test(text));
  check(/Vocal against the beat/.test(sits), `the balance is measured: ${sits.split("\n").slice(1, 3).join(" ")}`);
  check(await page.getByRole("button", { name: "Rebalance and master" }).isDisabled(), "rebalancing waits for a change");
  await sliders.last().focus();
  for (let i = 0; i < 4; i++) await page.keyboard.press("ArrowRight");
  await shot("stems");
  await page.getByRole("button", { name: "Rebalance and master" }).click();
  await page.waitForURL(/\/\?run=/, { timeout: 240000 });
  await page.getByRole("heading", { level: 1, name: "Stem Song is ready." }).waitFor();
  check(true, "the rebalance is mastered and opens as a new run of the track");

  // Release: the versions are made by the real engine, and the page settles afterwards
  const run = new URL(page.url()).searchParams.get("run");
  await page.goto(`${base}/release?run=${run}`, { waitUntil: "networkidle" });
  const versionsPanel = page.getByRole("region", { name: "Instrumental and a cappella" });
  await versionsPanel.getByRole("button", { name: "Make them", exact: true }).click();
  await versionsPanel.getByRole("button", { name: "Make them again" }).waitFor({ timeout: 240000 });
  const made = await versionsPanel.innerText();
  const copies = await versionsPanel.getByRole("link", { name: "Save a copy" }).count();
  check(/instrumental/i.test(made) && /a cappella|acapella/i.test(made) && copies >= 2, `the instrumental and a cappella are made (${copies} files)`);
  const sum = made.match(/within (-?\d+) dB/);
  check(sum !== null && Number(sum[1]) <= -25, `together they add up to the master (${sum ? sum[1] : "no figure"} dB)`);
  await page.waitForLoadState("networkidle");
  let reads = 0;
  const tally = (request) => request.url().includes("/api/runs/") && reads++;
  page.on("request", tally);
  await page.waitForTimeout(2000);
  page.off("request", tally);
  check(reads === 0, `the page is quiet once they are made (${reads} requests in 2 s)`);
  await shot("release-versions");

  // Stems again: the bounce separated by the real model, beside the stems from Logic
  if (process.env.SEPARATE === "1") {
    await page.goto(`${base}/stems?run=${run}`, { waitUntil: "networkidle" });
    await page.getByRole("heading", { level: 1, name: "Stem Song, taken apart." }).waitFor();
    const sources = page.getByRole("group", { name: "Stem source" }).getByRole("button");
    check((await sources.count()) === 0, "with one set of stems there is nothing to choose between");
    await page.getByRole("button", { name: "Separate this bounce" }).click();
    // The model is loaded, and downloaded where it is not there yet, before it separates.
    await sources.nth(1).waitFor({ timeout: 900000 });
    const names = await sources.allInnerTexts();
    check(names.length === 2 && names.includes("From Logic") && names.some((name) => /^Separated \(mdx-2-/.test(name)), `the bounce is separated and offered beside the others: ${names.join(", ")}`);
    check((await sources.filter({ hasText: "From Logic" }).getAttribute("aria-pressed")) === "true", "the stems from Logic are still the ones in use");
    await page.waitForLoadState("networkidle");
    reads = 0;
    page.on("request", tally);
    await page.waitForTimeout(2000);
    page.off("request", tally);
    check(reads === 0, `the page is quiet once it is separated (${reads} requests in 2 s)`);
    await sources.filter({ hasText: "Separated" }).click();
    const parts = page.getByRole("region", { name: "Stems", exact: true }).getByRole("slider");
    check((await settled(() => parts.count(), (count) => count === 2)) === 2, "the separated set has a vocal and an instrumental, each with a gain");
    await shot("stems-separated");
  } else {
    console.log("SKIP  separating a bounce: no stem model here (STEM_MODELS names a folder to keep one in)");
  }

  await page.setViewportSize({ width: 390, height: 844 });
  const over = [];
  for (const route of ["/vocal", "/vocal/mix", "/stems"]) {
    await page.goto(`${base}${route}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(300);
    over.push(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth));
  }
  check(over.every((px) => px <= 0), `no sideways scroll at phone width (${over.join(", ")}px over)`);

  check(elsewhere.length === 0, `no requests to other hosts${elsewhere.length ? `: ${elsewhere.join(", ")}` : ""}`);
  check(errors.length === 0, `no page errors${errors.length ? `: ${errors.join(" | ")}` : ""}`);
  await browser.close();
})().catch(stopped);
