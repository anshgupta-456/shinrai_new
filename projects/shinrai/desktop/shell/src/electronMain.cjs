/**
 * Electron Main — BrowserWindow picker chrome over shell boot + Core attach
 * + Stage-12 fleet RSS governor.
 */
const {
  app,
  BrowserWindow,
  ipcMain,
  utilityProcess,
  MessageChannelMain,
} = require("electron");
const path = require("node:path");
const fs = require("node:fs");
const { pathToFileURL } = require("node:url");

const here = __dirname;
const root = path.join(here, "..");
const preloadPath = path.join(here, "preload.cjs");
const pickerHtml = path.join(root, "renderer", "picker.html");

let mainWindow = null;
let host = null;
let activeCore = null;
let unsubDockDelta = null;
let rssAttach = null;
let ipcWired = false;

function clearActiveCore() {
  if (typeof unsubDockDelta === "function") {
    try {
      unsubDockDelta();
    } catch {
      /* ignore */
    }
  }
  unsubDockDelta = null;
  activeCore = null;
}

function bindActiveCore(core) {
  clearActiveCore();
  activeCore = core || null;
  if (activeCore && typeof activeCore.onDockDelta === "function") {
    unsubDockDelta = activeCore.onDockDelta((ev) => {
      if (!mainWindow || mainWindow.isDestroyed()) return;
      try {
        mainWindow.webContents.send("shell:dockDelta", {
          chat_id: ev.chat_id || null,
          page: ev.page || null,
          delta: ev.delta || "",
          run_id: ev.run_id || null,
          hermes: Boolean(ev.hermes),
        });
      } catch {
        /* ignore */
      }
    });
  }
}

async function loadHost() {
  if (host) return host;
  host = await import(pathToFileURL(path.join(here, "mainHost.js")).href);
  return host;
}

async function loadRssAttach() {
  if (rssAttach) return rssAttach;
  const mod = await import(pathToFileURL(path.join(here, "rssAttach.js")).href);
  const intervalMs = Number(process.env.SHINRAI_SHELL_RSS_MS || 2000);
  rssAttach = mod.createShellRssAttach({
    getAppMetrics: () => app.getAppMetrics(),
    intervalMs,
  });
  return rssAttach;
}

function sessionHasWorkspace() {
  try {
    if (!host) return false;
    const session = host.loadSession(process.env);
    return Boolean(session?.last_workspace_id);
  } catch {
    return false;
  }
}

function rssContext() {
  return {
    hasWorkspace: sessionHasWorkspace(),
    hasCore: Boolean(activeCore),
  };
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1100,
    height: 720,
    show: false,
    backgroundColor: "#f7f3ea",
    title: "SHINRAI",
    webPreferences: {
      preload: preloadPath,
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
  });
  mainWindow.once("ready-to-show", () => {
    if (process.env.SHINRAI_SHELL_SHOW === "1") mainWindow.show();
  });
  return mainWindow.loadFile(pickerHtml);
}

function wireIpc() {
  if (ipcWired) return;
  ipcWired = true;

  ipcMain.handle("shell:snapshot", async () => {
    const h = await loadHost();
    const snap = h.shellSnapshot(process.env);
    return {
      ...snap,
      core_attached: Boolean(activeCore),
    };
  });

  ipcMain.handle("shell:rss", async () => {
    const attach = await loadRssAttach();
    // Fresh sample on demand (gates / operator surfaces)
    attach.tick(rssContext());
    return attach.snapshot();
  });

  ipcMain.handle("shell:pageSync", async (_evt, payload) => {
    const h = await loadHost();
    const session = h.loadSession(process.env);
    const workspaceId = session?.last_workspace_id;
    const product =
      payload?.product === "education" || session?.last_product === "education"
        ? "education"
        : "corporate";
    if (!workspaceId) {
      return { ok: false, error: "no_workspace" };
    }
    if (!activeCore || typeof activeCore.pageSync !== "function") {
      return { ok: false, error: "core_not_attached" };
    }
    try {
      const result = await activeCore.pageSync({
        tenant: workspaceId,
        product,
        page: String(payload?.page || "all"),
        mode: payload?.mode === "fixture" ? "fixture" : "live",
        fixture: payload?.fixture || null,
      });
      if (!result || result.ok === false) {
        return {
          ok: false,
          error: result?.error || "page_sync_failed",
          core: true,
          reason: result?.reason || null,
        };
      }
      return {
        ok: true,
        core: true,
        mode: result.mode,
        synced: Boolean(result.synced),
        reason: result.reason || null,
        pages: result.pages || [],
        applied: result.applied || {},
        lists: result.lists || {},
        core_mode: activeCore.mode,
      };
    } catch (err) {
      return { ok: false, error: String(err?.message || err), core: true };
    }
  });

  ipcMain.handle("shell:pageList", async (_evt, payload) => {
    const h = await loadHost();
    const session = h.loadSession(process.env);
    const workspaceId = session?.last_workspace_id;
    const product =
      payload?.product === "education" || session?.last_product === "education"
        ? "education"
        : "corporate";
    if (!workspaceId) {
      return { ok: false, error: "no_workspace" };
    }
    if (!activeCore || typeof activeCore.pageList !== "function") {
      return { ok: false, error: "core_not_attached" };
    }
    try {
      const result = await activeCore.pageList({
        tenant: workspaceId,
        product,
        page: String(payload?.page || "email"),
      });
      if (!result || result.ok === false) {
        return {
          ok: false,
          error: result?.error || "page_list_failed",
          core: true,
        };
      }
      return {
        ok: true,
        core: true,
        page: result.page,
        items: Array.isArray(result.items) ? result.items : [],
        source: result.source || "empty",
        count: result.count ?? (result.items?.length || 0),
        mode: activeCore.mode,
      };
    } catch (err) {
      return { ok: false, error: String(err?.message || err), core: true };
    }
  });

  ipcMain.handle("shell:dockTurn", async (_evt, payload) => {
    const h = await loadHost();
    const session = h.loadSession(process.env);
    const workspaceId = session?.last_workspace_id;
    const product =
      payload?.product === "education" || session?.last_product === "education"
        ? "education"
        : "corporate";
    if (!workspaceId) {
      return { ok: false, error: "no_workspace" };
    }
    if (!activeCore || typeof activeCore.dockTurn !== "function") {
      return { ok: false, error: "core_not_attached" };
    }
    const page = String(payload?.page || "email");
    const prompt = String(payload?.prompt || "");
    const chatId = String(payload?.chat_id || `dock-${page}`);
    try {
      const result = await activeCore.dockTurn({
        tenant: workspaceId,
        product,
        page,
        prompt,
        chat_id: chatId,
      });
      if (!result || result.ok === false) {
        return {
          ok: false,
          error: result?.error || "dock_turn_failed",
          core: true,
        };
      }
      // Electron utilityProcess cannot use better-sqlite3 — journal on Main.
      let journaled = false;
      if (result.persisted !== true) {
        try {
          const root =
            process.env.SHINRAI_DATA_ROOT ||
            path.join(require("node:os").homedir(), ".shinrai");
          const dir = path.join(root, "workspaces", workspaceId, "dock-journal");
          fs.mkdirSync(dir, { recursive: true });
          const line =
            JSON.stringify({
              at: new Date().toISOString(),
              chat_id: result.chat_id || chatId,
              page,
              prompt: prompt.slice(0, 4000),
              reply: result.reply,
              hermes: Boolean(result.hermes),
              run_id: result.run_id || null,
              core: true,
            }) + "\n";
          fs.appendFileSync(path.join(dir, `${chatId}.jsonl`), line, "utf8");
          journaled = true;
        } catch {
          journaled = false;
        }
      }
      return {
        ok: true,
        core: true,
        hermes: Boolean(result.hermes),
        run_id: result.run_id || null,
        streamed: Boolean(result.streamed),
        delta_count: Number(result.delta_count) || 0,
        persisted: Boolean(result.persisted) || journaled,
        journaled,
        chat_id: result.chat_id || chatId,
        reply: result.reply,
        mode: activeCore.mode,
      };
    } catch (err) {
      return { ok: false, error: String(err?.message || err), core: true };
    }
  });

  ipcMain.handle("shell:open", async (_evt, workspaceId) => {
    const h = await loadHost();
    try {
      if (activeCore) {
        try {
          await activeCore.shutdown();
        } catch {
          /* ignore */
        }
        clearActiveCore();
      }
      const attachCore = process.env.SHINRAI_SHELL_ATTACH_CORE === "1";
      if (attachCore) {
        // Default utilityProcess inside Electron; fork only if explicitly requested.
        const mode =
          process.env.SHINRAI_SHELL_CORE_MODE === "fork" ? "fork" : "electron";
        const opened = await h.openWorkspaceWithCore({
          workspaceId: String(workspaceId),
          env: process.env,
          mode,
          electronApi:
            mode === "electron"
              ? { utilityProcess, MessageChannelMain }
              : undefined,
        });
        bindActiveCore(opened.core);
        try {
          const attach = await loadRssAttach();
          attach.tick(rssContext());
        } catch {
          /* ignore */
        }
        return {
          ok: true,
          workspace: opened.workspace,
          core_attached: true,
          core_mode: opened.core?.mode || mode,
        };
      }
      const opened = h.openWorkspaceInSession(String(workspaceId), process.env);
      try {
        const attach = await loadRssAttach();
        attach.tick(rssContext());
      } catch {
        /* ignore */
      }
      return {
        ok: true,
        workspace: opened.workspace,
        core_attached: false,
      };
    } catch (err) {
      return { ok: false, error: String(err?.message || err) };
    }
  });

  ipcMain.handle("shell:close", async () => {
    const h = await loadHost();
    if (activeCore) {
      try {
        await activeCore.shutdown();
      } catch {
        /* ignore */
      }
      clearActiveCore();
    }
    h.closeWorkspaceInSession(process.env);
    try {
      const attach = await loadRssAttach();
      attach.tick(rssContext());
    } catch {
      /* ignore */
    }
    return { ok: true };
  });
}

async function bootShellApp() {
  wireIpc();
  await loadHost();
  const attach = await loadRssAttach();
  await createWindow();
  attach.start(rssContext);
  return {
    mainWindow,
    getCore: () => activeCore,
    getRss: () => rssAttach,
  };
}

module.exports = {
  bootShellApp,
  createWindow,
  wireIpc,
  loadHost,
  loadRssAttach,
};

if (require.main === module) {
  app.whenReady().then(async () => {
    await bootShellApp();
    if (process.env.SHINRAI_SHELL_SHOW === "1") {
      mainWindow?.show();
    }
  });
}
