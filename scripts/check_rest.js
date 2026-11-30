// Browser check for the new app's Library, Batch, Release, Progress and Settings screens.
//
//   export MASTERBENCH_HOME=$(mktemp -d)
//   uv run masterbench fixtures $MASTERBENCH_HOME/fx
//   uv run masterbench ref add $MASTERBENCH_HOME/fx/reference.wav --genre hip-hop
//   uv run masterbench app --no-browser --port 7861 &
//   node scripts/check_rest.js http://127.0.0.1:7861 <second-reference.wav> <bounce-1.wav> <bounce-2.wav> [screenshot-folder]
//
// Nothing is sent to Claude: the trend summary stops at the preview.
// Requires Node with Playwright and its Chromium.

const { chromium } = require("playwright");

const [base, secondReference, bounceOne, bounceTwo, shots] = process.argv.slice(2);
if (!base || !secondReference || !bounceOne || !bounceTwo) {
  console.error("usage: node scripts/check_rest.js <base-url> <second-reference.wav> <bounce-1.wav> <bounce-2.wav> [screenshot-folder]");
  process.exit(2);
}

const check = (ok, message) => {
  console.log(`${ok ? "PASS" : "FAIL"}  ${message}`);
  if (!ok) process.exitCode = 1;
};

(async () => {
  const browser = await chromium.launch();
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

  // Library
  await page.goto(`${base}/library`, { waitUntil: "networkidle" });
  await page.getByRole("heading", { level: 1, name: "What your masters are measured against." }).waitFor();
  const references = page.getByRole("region", { name: "References" });
  check(await references.getByRole("button", { name: "hip-hop", exact: true }).getAttribute("aria-pressed") === "true", "the genre that has references is shown first");
  check(await references.getByText("Genre default").isVisible(), "the default reference is marked");
  await references.getByLabel(/A reference track to add/).setInputFiles(secondReference);
  await references.getByRole("button", { name: "Add it" }).click();
  await references.getByRole("button", { name: "Make default" }).waitFor({ timeout: 120000 });
  check((await references.getByRole("button", { name: /^Remove / }).count()) === 2, "a second reference is added and measured");
  await references.getByRole("button", { name: "Make default" }).click();
  await page.waitForTimeout(500);
  check((await references.getByText("Genre default").count()) === 1, "the default can be moved");

  const curve = page.getByRole("region", { name: "The hip-hop curve" });
  await curve.getByRole("button", { name: "Build the curve" }).click();
  await curve.getByRole("button", { name: "Rebuild the curve" }).waitFor({ timeout: 120000 });
  check(/From 2 references/i.test(await curve.innerText()), "the target curve is built from both");

  const chains = page.getByRole("region", { name: "Mastering chains" });
  await chains.getByRole("button", { name: /^warm/ }).click();
  const editor = chains.getByLabel("The chain, as TOML");
  await editor.waitFor();
  check((await editor.inputValue()).includes("[[module]]"), "a chain opens as editable TOML");
  await chains.getByLabel("Save as").fill("my-warm");
  await chains.getByRole("button", { name: "Save the chain" }).click();
  await chains.getByText("Saved as my-warm.").waitFor();
  check(await chains.getByRole("button", { name: /^my-warm/ }).isVisible(), "a chain is saved under a new name");
  await shot("library");

  // Batch
  await page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name: /Batch/ }).click();
  await page.getByRole("heading", { level: 1, name: "Master a set." }).waitFor();
  await page.getByLabel("The bounces: choose all of them at once").setInputFiles([bounceOne, bounceTwo]);
  await page.getByLabel("Name of the set").fill("Check EP");
  await page.getByRole("button", { name: "Master the set" }).click();
  await page.getByRole("heading", { level: 1, name: "2 tracks that sit together." }).waitFor({ timeout: 240000 });
  const rows = await page.getByRole("region", { name: "Check EP" }).getByRole("row").count();
  check(rows === 3, "both tracks are tabled against the set");
  check(/LU/.test(await page.getByText("between the quietest and loudest track").locator("..").innerText()), "the spread across the set is shown");
  await shot("batch");

  // Release
  await page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name: /Release/ }).click();
  await page.getByRole("heading", { level: 1, name: /ready to go\.$/ }).waitFor();
  const checks = page.getByRole("region", { name: "Before you upload" });
  check((await checks.getByRole("img", { name: "Passed" }).count()) >= 2, "loudness and true peak are checked off");
  check((await checks.getByRole("img", { name: "Not checked yet" }).count()) >= 1, "what is not done yet is shown as open");
  check((await page.getByRole("region", { name: "Files" }).getByRole("link", { name: "Save a copy" }).count()) === 2, "both master files are offered");
  await shot("release");

  // Progress
  await page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name: /Progress/ }).click();
  await page.getByRole("heading", { level: 1, name: "What keeps happening." }).waitFor();
  const chart = page.getByRole("img", { name: /^Sub for \d+ tracks/ });
  await chart.waitFor();
  await page.getByRole("group", { name: "Measure" }).getByRole("button", { name: "Bass" }).click();
  check(await page.getByRole("img", { name: /^Bass for \d+ tracks/ }).isVisible(), "the chart switches measure");
  const practice = page.getByRole("region", { name: "Turn these into practice" });
  await practice.getByRole("button", { name: "See what would be sent" }).click();
  await practice.getByText(/Spent this month/).waitFor();
  check(await practice.getByRole("button", { name: /^Send/ }).isVisible(), "the trend summary shows its cost before sending");
  await shot("progress");

  // Settings
  await page.goto(`${base}/settings`, { waitUntil: "networkidle" });
  const mastering = page.getByRole("region", { name: "Mastering" });
  const target = mastering.getByLabel("Loudness target, LUFS");
  await target.fill("-13");
  await target.press("Enter");
  await page.getByText(/^Saved to /).waitFor();
  await page.reload({ waitUntil: "networkidle" });
  check((await page.getByRole("region", { name: "Mastering" }).getByLabel("Loudness target, LUFS").inputValue()) === "-13", "a setting is saved to the file and read back");
  await page.getByRole("region", { name: "Mastering" }).getByLabel("Pick the closest one in the genre").click();
  await page.getByText(/^Saved to /).waitFor();
  const again = page.getByRole("region", { name: "Mastering" }).getByLabel("Loudness target, LUFS");
  await again.fill("-14");
  await again.press("Enter");
  await page.waitForTimeout(400);
  check(await page.getByRole("region", { name: "Mastering" }).getByLabel("Pick the closest one in the genre").isChecked(), "the reference rule can be switched");
  await shot("settings-full");

  await page.setViewportSize({ width: 390, height: 844 });
  const over = [];
  for (const route of ["/library", "/batch", "/release", "/progress", "/settings"]) {
    await page.goto(`${base}${route}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(300);
    over.push(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth));
  }
  check(over.every((px) => px <= 0), `no sideways scroll at phone width (${over.join(", ")}px over)`);

  check(elsewhere.length === 0, `no requests to other hosts${elsewhere.length ? `: ${elsewhere.join(", ")}` : ""}`);
  check(errors.length === 0, `no page errors${errors.length ? `: ${errors.join(" | ")}` : ""}`);
  await browser.close();
})();
