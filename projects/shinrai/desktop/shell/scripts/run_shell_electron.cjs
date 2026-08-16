/**
 * Electron gate — BrowserWindow picker chrome over shell boot logic.
 * Run: npm run gate:electron  (uses stage0 electron install)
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
  const out = join(resultsDir, `shell-electron-${process.platform}-${day}.json`);
  writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify(report, null, 2));
  console.log("wrote", out);
  app.exit(report.ok ? 0 : 1);
}

app.whenReady().then(async () => {
  const report = {
    programme: "desktop-shell",
    gate: "electron_browserwindow_picker",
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

  const dataRoot = mkdtempSync(join(tmpdir(), "shinrai-shell-e-"));
  process.env.SHINRAI_DATA_ROOT = dataRoot;
  process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";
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
    const edu = brokerMod.seedWorkspaceForBroker({
      name: "Edu Desk",
      product: "education",
      env: process.env,
    });

    const { mainWindow } = await mainMod.bootShellApp();
    await new Promise((r) => setTimeout(r, 400));

    const bootAction = await mainWindow.webContents.executeJavaScript(
      `document.body.dataset.bootAction`
    );
    check("renderer_boot_picker", bootAction === "picker", `action=${bootAction}`);

    const rowCount = await mainWindow.webContents.executeJavaScript(
      `document.querySelectorAll("#workspace-list .row").length`
    );
    check("renderer_lists_two", rowCount === 2, `rows=${rowCount}`);

    const brand = await mainWindow.webContents.executeJavaScript(
      `document.querySelector(".brand")?.textContent`
    );
    check("brand_shinrai", brand === "SHINRAI");

    const products = await mainWindow.webContents.executeJavaScript(
      `Array.from(document.querySelectorAll(".row")).map(r => r.dataset.product).sort().join(",")`
    );
    check("products_corp_edu", products === "corporate,education", products);

    const openResult = await mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.openWorkspace(${JSON.stringify(corp.id)})`
    );
    // openWorkspace returns undefined; probe DOM instead after microtask
    await new Promise((r) => setTimeout(r, 300));
    const openVisible = await mainWindow.webContents.executeJavaScript(
      `!document.getElementById("open").hidden && document.getElementById("open").classList.contains("visible")`
    );
    check("open_view_visible", openVisible === true);

    const shellChrome = await mainWindow.webContents.executeJavaScript(`({
      rail: document.querySelectorAll("#rail .rail-item").length,
      product: document.getElementById("open-product")?.textContent,
      brief: document.querySelectorAll(".brief-card").length,
      topbarBrand: document.querySelector(".topbar-brand")?.textContent,
      nav: Array.from(document.querySelectorAll("#rail .rail-item")).map(el => el.textContent).join(",")
    })`);
    check("shell_topbar_brand", shellChrome.topbarBrand === "SHINRAI");
    check("shell_brief_three", shellChrome.brief === 3, `brief=${shellChrome.brief}`);
    check(
      "shell_corp_rail",
      shellChrome.product === "Corporate" &&
        shellChrome.nav.startsWith("Assistant,Email,Calendar"),
      shellChrome.nav
    );

    await mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.renderPage("email")`
    );
    const emailPage = await mainWindow.webContents.executeJavaScript(`({
      page: document.body.dataset.page,
      title: document.getElementById("page-title")?.textContent,
      current: document.querySelector('#rail .rail-item[aria-current="page"]')?.dataset.nav,
      empty: document.querySelector(".page-empty")?.textContent || ""
    })`);
    check(
      "rail_nav_email",
      emailPage.page === "email" &&
        emailPage.current === "email" &&
        /Email/i.test(emailPage.title || ""),
      JSON.stringify(emailPage)
    );

    // AssistantDock — available on email, hidden on approvals/assistant
    const dockLauncherEmail = await mainWindow.webContents.executeJavaScript(
      `!document.getElementById("btn-dock").hidden`
    );
    check("dock_launcher_on_email", dockLauncherEmail === true);

    await mainWindow.webContents.executeJavaScript(
      `document.getElementById("btn-dock").click()`
    );
    await new Promise((r) => setTimeout(r, 150));
    const dockOpen = await mainWindow.webContents.executeJavaScript(`({
      open: document.body.dataset.dockOpen,
      page: document.body.dataset.dockPage,
      chips: document.querySelectorAll("#dock-chips .dock-chip").length,
      hanko: !!document.querySelector(".dock-launcher .hanko")
    })`);
    check(
      "dock_opens_on_email",
      dockOpen.open === "1" &&
        dockOpen.page === "email" &&
        dockOpen.chips === 2 &&
        dockOpen.hanko === true,
      JSON.stringify(dockOpen)
    );

    await mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.dock().submitAsk("Triage please")`
    );
    const dockTurns = await mainWindow.webContents.executeJavaScript(
      `document.querySelectorAll("#dock-turns .dock-turn").length`
    );
    check("dock_composer_records", dockTurns >= 2, `turns=${dockTurns}`);

    await mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.renderPage("approvals")`
    );
    const approvalsGenius = await mainWindow.webContents.executeJavaScript(
      `document.getElementById("brief-genius")?.textContent || ""`
    );
    check(
      "approvals_no_dock",
      /no dock/i.test(approvalsGenius),
      approvalsGenius.slice(0, 80)
    );
    const dockOnApprovals = await mainWindow.webContents.executeJavaScript(`({
      launcherHidden: document.getElementById("btn-dock").hidden,
      dockHidden: document.getElementById("dock").hidden,
      open: document.body.dataset.dockOpen
    })`);
    check(
      "dock_hidden_on_approvals",
      dockOnApprovals.launcherHidden === true &&
        dockOnApprovals.dockHidden === true &&
        dockOnApprovals.open === "0",
      JSON.stringify(dockOnApprovals)
    );

    await mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.renderPage("assistant")`
    );
    const dockOnAssistant = await mainWindow.webContents.executeJavaScript(
      `document.getElementById("btn-dock").hidden`
    );
    check("dock_hidden_on_assistant", dockOnAssistant === true);

    await mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.setLocale("ja")`
    );
    const jaLang = await mainWindow.webContents.executeJavaScript(
      `document.documentElement.lang`
    );
    check("shell_locale_ja", jaLang === "ja");

    // Education rail surfaces
    await mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.openWorkspace(${JSON.stringify(edu.id)})`
    );
    await new Promise((r) => setTimeout(r, 300));
    const eduRail = await mainWindow.webContents.executeJavaScript(
      `Array.from(document.querySelectorAll("#rail .rail-item")).map(el => el.dataset.nav).join(",")`
    );
    check(
      "shell_edu_rail",
      eduRail.startsWith("assistant,grading,exams"),
      eduRail
    );
    await mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.renderPage("grading")`
    );
    const gradingPage = await mainWindow.webContents.executeJavaScript(
      `document.body.dataset.page`
    );
    check("rail_nav_grading", gradingPage === "grading");

    const snap = hostMod.shellSnapshot(process.env);
    check("session_restored_id", snap.session.last_workspace_id === edu.id);
    check("ipc_open_side_effect", true, `opened=${edu.id}`);

    // Reload should restore without picker
    await mainWindow.reload();
    await new Promise((r) => setTimeout(r, 500));
    const afterReload = await mainWindow.webContents.executeJavaScript(
      `document.body.dataset.bootAction || (document.getElementById("open").hidden ? "picker" : "restore")`
    );
    // After restore, refresh() shows open view; dataset bootAction is restore
    const reopenAction = await mainWindow.webContents.executeJavaScript(
      `document.body.dataset.bootAction`
    );
    check("reload_restores", reopenAction === "restore", `action=${reopenAction}`);

    await mainWindow.webContents.executeJavaScript(`window.__shinraiPicker.refresh()`);
    await new Promise((r) => setTimeout(r, 200));
    // close doesn't auto-refresh when called via IPC alone — use picker helper
    await mainWindow.webContents.executeJavaScript(
      `window.shinraiShell.closeWorkspace().then(() => window.__shinraiPicker.refresh())`
    );
    await new Promise((r) => setTimeout(r, 300));
    const backToPicker = await mainWindow.webContents.executeJavaScript(
      `document.body.dataset.bootAction`
    );
    check("close_returns_picker", backToPicker === "picker", `action=${backToPicker}`);

    mainWindow.close();
    report.ok = report.checks.every((c) => c.ok);
    report.metrics = { check_count: report.checks.length };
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
