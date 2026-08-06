/**
 * Electron gate — BrowserWindow open with SHINRAI_SHELL_ATTACH_CORE=1
 * (utilityProcess Core + desktop mint + Hermes dock SSE). Run: npm run gate:electron-attach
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
const { createServer } = require("node:http");

const here = __dirname;
const root = join(here, "..");
const resultsDir = join(root, "results");
mkdirSync(resultsDir, { recursive: true });

function finish(report) {
  const day = new Date().toISOString().slice(0, 10);
  const out = join(
    resultsDir,
    `shell-electron-attach-${process.platform}-${day}.json`
  );
  writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify(report, null, 2));
  console.log("wrote", out);
  app.exit(report.ok ? 0 : 1);
}

async function waitFor(fn, { timeoutMs = 45_000, intervalMs = 200 } = {}) {
  const start = Date.now();
  let last;
  while (Date.now() - start < timeoutMs) {
    last = await fn();
    if (last) return last;
    await new Promise((r) => setTimeout(r, intervalMs));
  }
  return last;
}

/** Minimal Hermes /v1/runs stand-in for dock SSE prove. */
function startFakeHermes() {
  let runs = 0;
  const server = createServer((req, res) => {
    if (req.method === "POST" && req.url === "/v1/runs") {
      runs += 1;
      let b = "";
      req.on("data", (c) => (b += c));
      req.on("end", () => {
        res.writeHead(202, { "content-type": "application/json" });
        res.end(JSON.stringify({ run_id: `run_dock_${runs}` }));
      });
      return;
    }
    if (req.method === "GET" && req.url && req.url.includes("/events")) {
      res.writeHead(200, { "content-type": "text/event-stream" });
      const send = (o) => res.write(`data: ${JSON.stringify(o)}\n\n`);
      send({ event: "message.delta", delta: "Inbox " });
      send({ event: "message.delta", delta: "triaged." });
      send({
        event: "run.completed",
        output: "Inbox triaged (hermes mock).",
        usage: {},
      });
      res.end();
      return;
    }
    res.writeHead(404).end();
  });
  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      resolve({ server, port, runs: () => runs });
    });
  });
}

app.whenReady().then(async () => {
  const report = {
    programme: "desktop-shell",
    gate: "electron_browserwindow_core_attach",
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

  const dataRoot = mkdtempSync(join(tmpdir(), "shinrai-shell-e-attach-"));
  process.env.SHINRAI_DATA_ROOT = dataRoot;
  process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";
  process.env.SHINRAI_SHELL_ATTACH_CORE = "1";
  delete process.env.SHINRAI_SHELL_CORE_MODE; // utilityProcess default

  let getCore = () => null;
  let fakeHermes = null;
  try {
    fakeHermes = await startFakeHermes();
    process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = `http://127.0.0.1:${fakeHermes.port}`;
    process.env.SHINRAI_AGENT_RUNTIME_KEY_CORPORATE = "r".repeat(40);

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

    const boot = await mainMod.bootShellApp();
    getCore = boot.getCore;
    await new Promise((r) => setTimeout(r, 400));

    const bootAction = await boot.mainWindow.webContents.executeJavaScript(
      `document.body.dataset.bootAction`
    );
    check("renderer_boot_picker", bootAction === "picker", `action=${bootAction}`);

    // Open via renderer so UI + IPC attach path both run
    const openPromise = boot.mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.openWorkspace(${JSON.stringify(corp.id)})`
    );

    const core = await waitFor(() => getCore(), { timeoutMs: 60_000 });
    await openPromise;
    check("core_handle_present", Boolean(core));
    check("core_mode_electron", core.mode === "electron", `mode=${core?.mode}`);
    check(
      "core_ready_handler",
      core.ready?.external === true && core.ready?.hasHandler === true,
      JSON.stringify(core.ready)
    );

    await new Promise((r) => setTimeout(r, 200));
    const openStatus = await boot.mainWindow.webContents.executeJavaScript(
      `document.getElementById("open-status")?.textContent`
    );
    check("ui_core_attached", openStatus === "Core attached", `status=${openStatus}`);

    const snapCore = await boot.mainWindow.webContents.executeJavaScript(
      `window.shinraiShell.snapshot().then(s => s.core_attached)`
    );
    check("ipc_snapshot_core_attached", snapCore === true);

    const pong = await core.ping();
    check("core_ping", pong.type === "pong" && pong.ok === true);

    const mint = await core.mint({ tenant: corp.id, product: "corporate" });
    check(
      "core_mint_sole_signer",
      mint.core_sign_refused === true && mint.minted === true && mint.verify_ok === true,
      JSON.stringify(mint)
    );

    // Seed page-cache (Electron has no better-sqlite3) then prove list UI
    const pageListMod = await import(
      pathToFileURL(join(root, "../stage7/src/pageList.js")).href
    );
    pageListMod.writePageCache(
      dataRoot,
      corp.id,
      "corporate",
      "email",
      [
        {
          id: "th_ui_1",
          title: "Q3 vendor quote",
          subtitle: "Please review the attached quote.",
          at: new Date().toISOString(),
          badge: "unread",
        },
      ]
    );
    pageListMod.writePageCache(
      dataRoot,
      corp.id,
      "corporate",
      "calendar",
      [
        {
          id: "ev_ui_1",
          title: "Design review",
          subtitle: "Room A",
          at: new Date(Date.now() + 3600_000).toISOString(),
          badge: "",
        },
      ]
    );
    pageListMod.writePageCache(
      dataRoot,
      corp.id,
      "corporate",
      "meetings",
      [
        {
          id: "mtg_ui_1",
          title: "Weekly standup",
          subtitle: "transcribed · transcript",
          at: new Date(Date.now() + 3600_000).toISOString(),
          badge: "ready",
        },
      ]
    );

    const emailIpc = await boot.mainWindow.webContents.executeJavaScript(
      `window.shinraiShell.pageList({ page: "email" })`
    );
    check(
      "page_list_email_cache",
      emailIpc?.ok === true &&
        emailIpc?.source === "cache" &&
        emailIpc?.items?.some((it) => /Q3 vendor quote/i.test(it.title)),
      JSON.stringify(emailIpc)
    );

    await boot.mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.renderPage("email")`
    );
    await new Promise((r) => setTimeout(r, 500));
    const emailUi = await boot.mainWindow.webContents.executeJavaScript(`({
      items: document.querySelectorAll("#page-body .page-list-item").length,
      title: document.querySelector("#page-body .page-list-title")?.textContent || "",
      source: document.getElementById("page-body")?.dataset.source || ""
    })`);
    check(
      "page_list_email_ui",
      emailUi.items >= 1 && /Q3 vendor quote/i.test(emailUi.title),
      JSON.stringify(emailUi)
    );

    await boot.mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.renderPage("meetings")`
    );
    await new Promise((r) => setTimeout(r, 500));
    const mtgUi = await boot.mainWindow.webContents.executeJavaScript(`({
      items: document.querySelectorAll("#page-body .page-list-item").length,
      title: document.querySelector("#page-body .page-list-title")?.textContent || "",
      source: document.getElementById("page-body")?.dataset.source || ""
    })`);
    check(
      "page_list_meetings_ui",
      mtgUi.items >= 1 && /Weekly standup/i.test(mtgUi.title),
      JSON.stringify(mtgUi)
    );

    const syncRes = await boot.mainWindow.webContents.executeJavaScript(`
      window.shinraiShell.pageSync({
        page: "email",
        mode: "fixture",
        fixture: {
          email: [{
            id: "th_sync_ui",
            title: "Synced from fixture",
            subtitle: "Electron cache sync",
            badge: "unread"
          }]
        }
      })
    `);
    check(
      "page_sync_fixture_email",
      syncRes?.ok === true &&
        syncRes?.synced === true &&
        syncRes?.applied?.email >= 1,
      JSON.stringify(syncRes)
    );
    await boot.mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.renderPage("email")`
    );
    await new Promise((r) => setTimeout(r, 500));
    const syncUi = await boot.mainWindow.webContents.executeJavaScript(`({
      title: document.querySelector("#page-body .page-list-title")?.textContent || "",
      refreshVisible: document.getElementById("btn-page-refresh")?.hidden === false
    })`);
    check(
      "page_sync_email_ui",
      /Synced from fixture/i.test(syncUi.title) && syncUi.refreshVisible === true,
      JSON.stringify(syncUi)
    );

    // Navigate to email dock + Core dock turn via IPC (Hermes preferred)
    await boot.mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.renderPage("email")`
    );
    await boot.mainWindow.webContents.executeJavaScript(
      `document.getElementById("btn-dock").click()`
    );
    await new Promise((r) => setTimeout(r, 150));
    const dockRes = await boot.mainWindow.webContents.executeJavaScript(
      `window.__shinraiPicker.dock().submitAsk("Summarize inbox")`
    );
    await new Promise((r) => setTimeout(r, 400));
    const dockUi = await boot.mainWindow.webContents.executeJavaScript(`({
      turns: document.querySelectorAll("#dock-turns .dock-turn").length,
      last: document.querySelector("#dock-turns .dock-turn-assistant:last-child")?.textContent || ""
    })`);
    check(
      "dock_core_turn_hermes",
      dockRes?.ok === true &&
        dockRes?.core === true &&
        dockRes?.hermes === true &&
        typeof dockRes?.reply === "string" &&
        /hermes mock/i.test(dockRes.reply),
      JSON.stringify(dockRes)
    );
    check(
      "dock_core_turn_streamed",
      dockRes?.streamed === true &&
        dockRes?.delta_count >= 2 &&
        dockRes?.ui_deltas >= 2,
      JSON.stringify({
        streamed: dockRes?.streamed,
        delta_count: dockRes?.delta_count,
        ui_deltas: dockRes?.ui_deltas,
      })
    );
    check(
      "dock_core_turn_ui",
      dockUi.turns >= 2 && /hermes mock/i.test(dockUi.last),
      JSON.stringify(dockUi)
    );
    check("hermes_runs_recorded", fakeHermes.runs() >= 1, `runs=${fakeHermes.runs()}`);

    await boot.mainWindow.webContents.executeJavaScript(
      `window.shinraiShell.closeWorkspace().then(() => window.__shinraiPicker.refresh())`
    );
    await waitFor(() => !getCore(), { timeoutMs: 15_000 });
    check("close_clears_core", getCore() == null);

    const backToPicker = await boot.mainWindow.webContents.executeJavaScript(
      `document.body.dataset.bootAction`
    );
    check("close_returns_picker", backToPicker === "picker", `action=${backToPicker}`);

    boot.mainWindow.close();
    report.ok = report.checks.every((c) => c.ok);
    report.metrics = {
      check_count: report.checks.length,
      hermes_runs: fakeHermes.runs(),
    };
    finish(report);
  } catch (err) {
    try {
      const c = getCore();
      if (c) await c.shutdown();
    } catch {
      /* ignore */
    }
    report.ok = false;
    report.error = String(err && err.stack ? err.stack : err);
    finish(report);
  } finally {
    try {
      if (fakeHermes && fakeHermes.server) fakeHermes.server.close();
    } catch {
      /* ignore */
    }
    try {
      rmSync(dataRoot, { recursive: true, force: true });
    } catch {
      /* ignore */
    }
  }
});
