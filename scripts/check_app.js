// Browser check for the new app's shell: every section is reachable, the theme switches and
// is remembered, the install check reports progress and a result, the session readout
// answers to Settings, and the page asks nothing of any other host.
//
//   MASTERBENCH_HOME=$(mktemp -d) uv run masterbench ui --no-browser &
//   node scripts/check_app.js http://127.0.0.1:7860 [screenshot-folder]
//
// Start the app fresh for each run: the check expects a new listening session.
// `scripts/run_checks.sh app` does these steps on generated audio, and CI runs it.
// Requires Node with Playwright and its Chromium.

const { chromium } = require("playwright");

const [base, shots] = process.argv.slice(2);
if (!base) {
  console.error("usage: node scripts/check_app.js <base-url> [screenshot-folder]");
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
  if (page && shots) await page.screenshot({ path: `${shots}/app-stopped.png`, fullPage: true }).catch(() => undefined);
  process.exit(1);
};

(async () => {
  const browser = await chromium.launch();
  page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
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
  const theme = () => page.evaluate(() => document.documentElement.dataset.theme);

  await page.goto(base, { waitUntil: "networkidle" });
  const nav = page.getByRole("navigation", { name: "Sections" });
  const labels = await nav.locator("a:not([aria-label])").allTextContents();
  check(labels.length === 10 && labels[0] === "01Master" && labels[9] === "10Settings", `nav: ${labels.join(" ")}`);
  check((await nav.locator('[aria-current="page"]').textContent()) === "01Master", "Master is current at /");
  check(await page.evaluate(() => document.fonts.check("15px 'Geist Variable'")), "Geist is loaded");
  await shot("master-start");

  await nav.getByRole("link", { name: /Compare/ }).click();
  await page.getByRole("heading", { level: 1, name: /side by side\.$|^Nothing to compare yet\.$/ }).waitFor();
  check(page.url() === `${base}/compare`, "nav changes the address and the screen");
  const arrived = await page.evaluate(() => [document.title, document.activeElement?.tagName, document.activeElement?.getAttribute("aria-label")]);
  check(arrived.join("|") === "Compare · MasterBench|MAIN|Compare", `a screen change names the screen and moves focus to it: ${arrived.join(" | ")}`);

  await page.goto(`${base}/settings`, { waitUntil: "networkidle" });
  check(await page.getByRole("heading", { level: 1, name: "Settings." }).isVisible(), "a deep link loads its screen");
  check((await theme()) === "night", "night by default");
  await shot("settings-night");

  await page.getByRole("button", { name: "Day" }).click();
  check((await settled(theme, (now) => now === "day")) === "day", "Day switches the theme");
  await shot("settings-day");
  await page.reload({ waitUntil: "networkidle" });
  check((await settled(theme, (now) => now === "day")) === "day", "the theme is remembered across a reload");
  await page.getByRole("button", { name: "Night" }).click();

  const readout = page.getByRole("link", { name: "Listening session" });
  const reads = (words) => settled(() => readout.textContent(), (text) => text.includes(words));
  check((await reads("Level not set")).includes("Level not set"), "session readout starts uncalibrated");
  await page.getByRole("button", { name: "Mark as calibrated" }).click();
  await page.getByRole("button", { name: "Calibrated for this session" }).waitFor();
  check((await reads("Calibrated")).includes("Calibrated"), "marking calibrated updates the readout");

  const noise = page.getByRole("button", { name: "Play calibration noise" });
  await noise.click();
  await page.getByRole("button", { name: "Stop the noise" }).click();
  check(await settled(() => noise.isVisible(), Boolean), "the calibration noise starts and stops");

  await page.getByRole("button", { name: "Check this install" }).click();
  const progress = page.getByRole("status");
  await progress.waitFor({ timeout: 10000 });
  const stage = await progress.textContent();
  check(stage.length > 0, `progress is shown while it runs: "${stage}"`);
  const findings = page.getByRole("list", { name: "What the check found" });
  await findings.waitFor({ timeout: 120000 });
  const rows = findings.getByRole("listitem");
  const said = async (found) => (await found.allInnerTexts()).map((text) => text.replace(/\n+/g, " | "));
  check((await rows.count()) >= 12, `the check ends with a row for each piece (${await rows.count()})`);
  const analysis = await said(findings.locator('li[data-state="pass"]', { hasText: "Analysis" }));
  check(/F minor, 140 BPM/.test(analysis[0] ?? ""), `the analysis row passes: ${analysis[0]}`);
  const matched = await findings.locator('li[data-state="pass"]', { hasText: "Matchering" }).count();
  check(matched === 1, "the Matchering row passes");
  const failing = await said(findings.locator('li[data-state="fail"]'));
  check(failing.length === 0, `no row fails on this machine${failing.length ? `: ${failing.join(" || ")}` : ""}`);
  await shot("settings-checked");

  await page.setViewportSize({ width: 390, height: 844 });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  check(overflow <= 0, `no sideways scroll at phone width (${overflow}px over)`);
  await shot("settings-phone");

  check(elsewhere.length === 0, `no requests to other hosts${elsewhere.length ? `: ${elsewhere.join(", ")}` : ""}`);
  check(errors.length === 0, `no page errors${errors.length ? `: ${errors.join(" | ")}` : ""}`);
  await browser.close();
})().catch(stopped);
