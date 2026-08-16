/**
 * Core process entry (§2.2) — forked child (Stage 3 Node stand-in for utilityProcess).
 * Owns app.db / catalogs via Stage 1; Main holds no user-data logic.
 */
import {
  makeErr,
  makeEvent,
  makeRes,
  validateInbound,
} from "./ipc.js";
import { LocalArbiter } from "./arbiter.js";
import {
  appendJournalIntent,
  beginOpen,
  writeCleanShutdown,
} from "./markers.js";
import { closeClean, openWithRecovery } from "./recovery.js";
import {
  createWorkspace as stage1Create,
  ensureDevice,
} from "../../stage1/src/workspace.js";
import { openPlain } from "../../stage1/src/stores.js";

const env = process.env;
const arbiter = new LocalArbiter({
  power: env.SHINRAI_POWER || "ac",
  batteryPct: Number(env.SHINRAI_BATTERY_PCT || 100),
  focused: env.SHINRAI_FOCUSED !== "0",
  idleMs: Number(env.SHINRAI_IDLE_MS || 0),
  freeDiskGb: Number(env.SHINRAI_FREE_DISK_GB || 50),
  userActive: env.SHINRAI_USER_ACTIVE === "1",
  thermal: env.SHINRAI_THERMAL || "ok",
});

/** @type {Map<string, any>} */
const open = new Map();

function send(msg) {
  if (typeof process.send === "function") process.send(msg);
}

function bootstrap() {
  const t0 = performance.now();
  const device = ensureDevice(env);
  return {
    device_id: device.device.device_id,
    ready_ms: performance.now() - t0,
  };
}

function listWorkspaces() {
  const { paths } = ensureDevice(env);
  const app = openPlain(paths.appDb, { precious: true });
  const rows = app
    .prepare(
      `SELECT workspace_id AS id, name, product, created_at, last_opened_at FROM workspaces ORDER BY created_at`
    )
    .all();
  app.close();
  return {
    workspaces: rows.map((r) => ({ ...r, open: open.has(r.id) })),
  };
}

function createWorkspace(params) {
  const t0 = performance.now();
  const created = stage1Create({
    name: params.name || "Untitled",
    product: params.product || "corporate",
    env,
  });
  writeCleanShutdown(created.paths.dir);
  const opened = openWithRecovery(created.id, env);
  beginOpen(opened.workspace.paths.dir);
  open.set(created.id, opened.workspace);
  return {
    workspaceId: created.id,
    state: "Ready",
    open_ms: performance.now() - t0,
  };
}

function openWorkspace(params) {
  const t0 = performance.now();
  const id = params.workspaceId;
  if (!id) {
    const err = new Error("workspaceId required");
    err.code = "BAD_PARAMS";
    throw err;
  }
  if (open.has(id)) {
    return {
      workspaceId: id,
      state: "Ready",
      recovered: false,
      open_ms: performance.now() - t0,
    };
  }
  const opened = openWithRecovery(id, env);
  // After recovery decision, mark unclean for the open session (crash ⇒ recover next time).
  beginOpen(opened.workspace.paths.dir);
  open.set(id, opened.workspace);
  appendJournalIntent(opened.workspace.paths.dir, {
    id: `j-${Date.now()}`,
    op: "note",
    title: "in-flight",
    at: new Date().toISOString(),
  });
  return {
    workspaceId: id,
    state: opened.recovered ? "Recovered" : "Ready",
    recovered: opened.recovered,
    open_ms: performance.now() - t0,
    recovery_ms: opened.recovery_ms,
    intents_replayed: opened.intents_replayed,
  };
}

function closeWorkspace(params) {
  const id = params.workspaceId;
  const ws = open.get(id);
  if (!ws) return { ok: true };
  closeClean(ws);
  open.delete(id);
  return { ok: true };
}

function shutdownAll() {
  for (const [, ws] of open) {
    closeClean(ws);
  }
  open.clear();
  return { ok: true };
}

function handleReq(msg) {
  try {
    let result;
    switch (msg.method) {
      case "ping":
        result = { pong: true, ts: Date.now() };
        break;
      case "bootstrap":
        result = bootstrap();
        break;
      case "listWorkspaces":
        result = listWorkspaces();
        break;
      case "createWorkspace":
        result = createWorkspace(msg.params || {});
        break;
      case "openWorkspace":
        result = openWorkspace(msg.params || {});
        break;
      case "closeWorkspace":
        result = closeWorkspace(msg.params || {});
        break;
      case "shutdown":
        result = shutdownAll();
        break;
      case "arbiterAdmit":
        result = arbiter.admit({
          id: msg.params.id,
          class: msg.params.class,
          kind: msg.params.kind,
        });
        break;
      default:
        send(makeErr(msg.id, "IPC_UNKNOWN_METHOD", msg.method));
        return;
    }
    send(makeRes(msg.id, result));
  } catch (err) {
    send(makeErr(msg.id, err.code || "CORE_ERROR", err.message || String(err)));
  }
}

process.on("message", (raw) => {
  const v = validateInbound(raw);
  if (!v.ok) {
    if (raw && raw.id) send(makeErr(raw.id, v.code, v.message));
    return;
  }
  if (raw.kind === "req") handleReq(raw);
});

send(makeEvent("core.ready", { pid: process.pid }));
