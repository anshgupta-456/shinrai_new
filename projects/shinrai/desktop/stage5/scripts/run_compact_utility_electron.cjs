/**
 * Electron Main harness — attach DT-2 compact to utilityProcess (Stage 0 Q3 shape).
 * Run: npm run gate:electron-compact  (from stage5; uses stage0 electron install)
 */
const { app, utilityProcess, MessageChannelMain } = require("electron");
const { writeFileSync, mkdirSync, existsSync } = require("node:fs");
const { dirname, join } = require("node:path");
const { pathToFileURL } = require("node:url");

const here = __dirname;
const root = join(here, "..");
const resultsDir = join(root, "results");
mkdirSync(resultsDir, { recursive: true });
const dataRoot = join(root, ".tmp", `stage5-electron-compact-${Date.now()}`);
mkdirSync(dataRoot, { recursive: true });

function finish(report) {
  const out = join(resultsDir, `stage5-electron-compact-${process.platform}-2026-08-03.json`);
  writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify(report, null, 2));
  console.log("wrote", out);
  app.exit(report.ok ? 0 : 1);
}

app.whenReady().then(async () => {
  const report = {
    programme: "phase6-stage5",
    gate: "electron_utilityProcess_compact",
    os: process.platform,
    electron: process.versions.electron,
    generated_at: new Date().toISOString(),
    checks: [],
    ok: false,
  };
  const check = (name, ok, detail = "") => {
    report.checks.push({ name, ok: !!ok, detail });
    console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
    if (!ok) throw new Error(`check failed: ${name}`);
  };

  try {
    const hostMod = await import(pathToFileURL(join(root, "src", "compactUtilityHost.js")).href);
    const denseMod = await import(pathToFileURL(join(root, "src", "dense.js")).href);
    const util = await hostMod.spawnCompactUtility({
      mode: "electron",
      electronApi: { utilityProcess, MessageChannelMain },
    });
    const utilDir = join(dataRoot, "vectors");
    await util.request({ type: "init", dir: utilDir, dim: 64 });
    for (let i = 0; i < 5; i += 1) {
      const vec = Array.from(denseMod.hashEmbed(`e-${i}`, 64));
      await util.request({ type: "append", vec });
    }
    await util.request({ type: "buildTiers" });
    await util.request({ type: "tombstone", rowid: 0 });
    await util.request({ type: "tombstone", rowid: 1 });
    const ok = await util.request({
      type: "compact",
      signals: { power: "ac", focused: false, idleMs: 6 * 60 * 1000, freeDiskGb: 50 },
    });
    check("electron_utility_compacts", ok.result?.compacted === true, JSON.stringify(ok.result));
    check(
      "electron_utility_cow",
      ok.result?.prior_unchanged === true &&
        existsSync(join(utilDir, denseMod.i8GenerationName(0))) &&
        existsSync(join(utilDir, denseMod.i8GenerationName(1)))
    );
    await util.shutdown();
    report.ok = report.checks.every((c) => c.ok);
    finish(report);
  } catch (err) {
    report.ok = false;
    report.error = String(err && err.stack ? err.stack : err);
    finish(report);
  }
});
