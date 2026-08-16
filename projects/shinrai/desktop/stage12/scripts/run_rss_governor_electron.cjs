/**
 * Electron Main probe — sample app.getAppMetrics() through FleetRssGovernor.
 * Run: npm run gate:electron-rss  (uses stage0 electron install)
 */
const { app, BrowserWindow } = require("electron");
const { writeFileSync, mkdirSync } = require("node:fs");
const { dirname, join } = require("node:path");
const { pathToFileURL } = require("node:url");

const here = __dirname;
const root = join(here, "..");
const resultsDir = join(root, "results");
mkdirSync(resultsDir, { recursive: true });

function finish(report) {
  const out = join(
    resultsDir,
    `stage12-electron-rss-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
  );
  writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify(report, null, 2));
  console.log("wrote", out);
  app.exit(report.ok ? 0 : 1);
}

app.whenReady().then(async () => {
  const report = {
    programme: "phase6-stage12",
    gate: "electron_fleet_rss_governor",
    os: process.platform,
    electron: process.versions.electron,
    generated_at: new Date().toISOString(),
    checks: [],
    metrics: {},
    ok: false,
  };
  const check = (name, ok, detail = "") => {
    report.checks.push({ name, ok: !!ok, detail });
    console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
    if (!ok) throw new Error(`check failed: ${name}`);
  };

  try {
    // One renderer so Tab metrics exist (shell not product UI).
    const win = new BrowserWindow({
      show: false,
      width: 400,
      height: 300,
      webPreferences: { sandbox: true, contextIsolation: true },
    });
    await win.loadURL("data:text/html,<html><body>shinrai-rss-probe</body></html>");
    await new Promise((r) => setTimeout(r, 300));

    const metrics = app.getAppMetrics();
    check("app_metrics_nonempty", Array.isArray(metrics) && metrics.length >= 1, `n=${metrics.length}`);

    const mod = await import(pathToFileURL(join(root, "src", "rssGovernor.js")).href);
    const gov = new mod.FleetRssGovernor({ state: "idle_no_workspace" });
    const evaled = gov.observeAppMetrics(metrics);
    report.metrics.evaluation = {
      total_rss: evaled.total_rss,
      level: evaled.level,
      action: evaled.action,
      footprint_ok: evaled.footprint_ok,
      hard_ok: evaled.hard_ok,
      roles: evaled.roles.map((r) => ({
        role: r.role,
        rss: r.rss,
        level: r.pressure?.level,
      })),
      fleet_signals: evaled.fleet_signals,
    };
    check("governor_ran", !!evaled && typeof evaled.total_rss === "number");
    check("hard_ceiling_ok", evaled.hard_ok === true);
    check(
      "classified_main_or_browser",
      evaled.roles.some((r) => r.role === "main" || r.role === "renderer"),
      evaled.roles.map((r) => r.role).join(",")
    );

    win.destroy();
    report.ok = report.checks.every((c) => c.ok);
    finish(report);
  } catch (err) {
    report.ok = false;
    report.error = String(err && err.stack ? err.stack : err);
    finish(report);
  }
});
