/**
 * Electron gate — product shell Main with Stage-12 FleetRssGovernor attached.
 * Run: npm run gate:electron-rss
 */
const { app } = require("electron");
const {
  writeFileSync,
  mkdirSync,
  mkdtempSync,
  rmSync,
} = require("node:fs");
const { join } = require("node:path");
const { tmpdir } = require("node:os");
const { pathToFileURL } = require("node:url");

const here = __dirname;
const root = join(here, "..");
const resultsDir = join(root, "results");
mkdirSync(resultsDir, { recursive: true });

function finish(report) {
  const day = new Date().toISOString().slice(0, 10);
  const out = join(
    resultsDir,
    `shell-electron-rss-${process.platform}-${day}.json`
  );
  writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify(report, null, 2));
  console.log("wrote", out);
  app.exit(report.ok ? 0 : 1);
}

app.whenReady().then(async () => {
  const report = {
    programme: "desktop-shell",
    gate: "electron_shell_rss_governor",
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

  const dataRoot = mkdtempSync(join(tmpdir(), "shinrai-shell-e-rss-"));
  process.env.SHINRAI_DATA_ROOT = dataRoot;
  process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";
  process.env.SHINRAI_SHELL_RSS_MS = "500";
  delete process.env.SHINRAI_SHELL_ATTACH_CORE;

  try {
    const brokerMod = await import(
      pathToFileURL(join(root, "../stage7/src/keyBroker.js")).href
    );
    const hostMod = await import(pathToFileURL(join(root, "src/mainHost.js")).href);
    const mainMod = require(join(root, "src/electronMain.cjs"));

    hostMod.clearSession(process.env);
    const corp = brokerMod.seedWorkspaceForBroker({
      name: "Corp Desk",
      product: "corporate",
      env: process.env,
    });

    const { mainWindow, getRss } = await mainMod.bootShellApp();
    await new Promise((r) => setTimeout(r, 500));

    const attach = getRss();
    check("rss_attach_present", Boolean(attach));

    const idle = attach.tick({ hasWorkspace: false, hasCore: false });
    report.metrics.idle = {
      state: idle.state,
      total_rss: idle.total_rss,
      product_rss: idle.product_rss,
      hard_ok: idle.hard_ok,
      footprint_ok: idle.footprint_ok,
      level: idle.level,
      roles: idle.roles.map((r) => r.role),
    };
    check("idle_state", idle.state === "idle_no_workspace");
    check("hard_ceiling_ok_idle", idle.hard_ok === true);
    check(
      "idle_footprint_ok_260",
      idle.footprint_ok === true,
      `product_rss=${idle.product_rss} budget=${idle.footprint_budget}`
    );
    check(
      "classified_main_or_renderer",
      idle.roles.some((r) => r.role === "main" || r.role === "renderer"),
      idle.roles.map((r) => r.role).join(",")
    );

    await mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.openWorkspace(${JSON.stringify(corp.id)})`
    );
    await new Promise((r) => setTimeout(r, 300));

    const openEval = attach.tick({ hasWorkspace: true, hasCore: false });
    report.metrics.open = {
      state: openEval.state,
      total_rss: openEval.total_rss,
      hard_ok: openEval.hard_ok,
      footprint_ok: openEval.footprint_ok,
    };
    check("open_state_one_workspace", openEval.state === "one_workspace_idle");
    check("hard_ceiling_ok_open", openEval.hard_ok === true);

    const ipcRss = await mainWindow.webContents.executeJavaScript(
      `window.shinraiShell.rss()`
    );
    check("ipc_rss_state", ipcRss?.state === "one_workspace_idle", `state=${ipcRss?.state}`);
    check("ipc_rss_hard_ok", ipcRss?.hard_ok === true);
    check(
      "ipc_rss_no_secrets",
      !JSON.stringify(ipcRss).includes("MOAT") &&
        !JSON.stringify(ipcRss).includes("CRED_ENC"),
      "content-free"
    );

    await mainWindow.webContents.executeJavaScript(
      `window.shinraiShell.closeWorkspace().then(() => window.__shinraiPicker.refresh())`
    );
    await new Promise((r) => setTimeout(r, 200));
    const closed = attach.tick({ hasWorkspace: false, hasCore: false });
    check("close_returns_idle_state", closed.state === "idle_no_workspace");

    attach.stop();
    mainWindow.close();
    report.ok = report.checks.every((c) => c.ok);
    report.metrics.check_count = report.checks.length;
    finish(report);
  } catch (err) {
    report.ok = false;
    report.error = String(err && err.stack ? err.stack : err);
    finish(report);
  } finally {
    try {
      rmSync(dataRoot, { recursive: true, force: true });
    } catch {
      /* ignore */
    }
  }
});
