/**
 * Core launcher — Electron main spawns Core with keyBroker env (utilityProcess
 * or Node fork stand-in). Child installs desktop mint from injected secret.
 */
import { fork } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import { brokerCoreEnvFromWorkspace } from "./keyBroker.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const CHILD = path.join(here, "coreBeChild.mjs");
const CHILD_ELECTRON = path.join(here, "coreBeChildElectron.cjs");

let reqId = 0;

function defaultBaseEnv(env) {
  const out = {
    PATH: env.PATH,
    SYSTEMROOT: env.SYSTEMROOT,
    USERPROFILE: env.USERPROFILE,
    HOME: env.HOME,
    TMP: env.TMP,
    TEMP: env.TEMP,
  };
  // Dock Hermes client needs product runtime URL/key in Core (not in WDK).
  for (const [k, v] of Object.entries(env)) {
    if (
      typeof v === "string" &&
      (k.startsWith("SHINRAI_AGENT_RUNTIME_") || k === "SHINRAI_DOCK_HERMES_TIMEOUT_MS")
    ) {
      out[k] = v;
    }
  }
  return out;
}

function brokerOpts(opts) {
  const env = opts.env || process.env;
  return brokerCoreEnvFromWorkspace(opts.workspaceId, {
    env,
    baseEnv: opts.baseEnv || defaultBaseEnv(env),
    localFirst: opts.localFirst,
    externalMint: opts.externalMint,
  });
}

function attachRequestApi(sendFn, shutdownExtra) {
  const pending = new Map();
  const deltaListeners = new Set();

  function onMessage(msg) {
    if (!msg || msg.type === "ready") return;
    if (msg.type === "dock_delta") {
      for (const fn of deltaListeners) {
        try {
          fn(msg);
        } catch {
          /* ignore */
        }
      }
      return;
    }
    const p = pending.get(msg.id);
    if (!p) return;
    pending.delete(msg.id);
    if (msg.ok === false) p.reject(new Error(msg.error || "child error"));
    else p.resolve(msg);
  }

  async function request(payload, timeoutMs = 15_000) {
    const id = `r${++reqId}`;
    return new Promise((resolve, reject) => {
      const t = setTimeout(() => {
        pending.delete(id);
        reject(new Error(`core request timeout: ${payload.type}`));
      }, timeoutMs);
      pending.set(id, {
        resolve: (v) => {
          clearTimeout(t);
          resolve(v);
        },
        reject: (e) => {
          clearTimeout(t);
          reject(e);
        },
      });
      sendFn({ ...payload, id });
    });
  }

  return {
    onMessage,
    request,
    onDockDelta(fn) {
      if (typeof fn !== "function") return () => {};
      deltaListeners.add(fn);
      return () => deltaListeners.delete(fn);
    },
    async mint(params = {}) {
      return request({ type: "mint", ...params });
    },
    async ping() {
      return request({ type: "ping" });
    },
    async dockTurn(params = {}) {
      return request({ type: "dock_turn", ...params }, 60_000);
    },
    async pageList(params = {}) {
      return request({ type: "page_list", ...params });
    },
    async pageSync(params = {}) {
      return request({ type: "page_sync", ...params }, 60_000);
    },
    async shutdown() {
      try {
        await request({ type: "shutdown" });
      } catch {
        /* ignore */
      }
      if (shutdownExtra) await shutdownExtra();
    },
  };
}

/**
 * @param {{ workspaceId: string, env?: NodeJS.ProcessEnv, baseEnv?: NodeJS.ProcessEnv, readyTimeoutMs?: number, mode?: 'fork'|'electron', electronApi?: object }} opts
 */
export async function spawnCoreWithBrokeredEnv(opts) {
  const mode = opts.mode || "fork";
  if (mode === "electron") {
    return spawnElectron(opts);
  }
  return spawnFork(opts);
}

async function spawnFork(opts) {
  const { readyTimeoutMs = 20_000 } = opts;
  const brokered = brokerOpts(opts);

  const child = fork(CHILD, [], {
    cwd: path.resolve(here, "../../../BE"),
    execArgv: ["--experimental-strip-types"],
    env: {
      ...brokered.env,
      NODE_OPTIONS: [brokered.env.NODE_OPTIONS, "--experimental-strip-types"]
        .filter(Boolean)
        .join(" "),
    },
    stdio: ["ignore", "pipe", "pipe", "ipc"],
  });

  let stderr = "";
  child.stderr?.on("data", (b) => {
    stderr += b.toString();
  });

  const readyInfo = await new Promise((resolve, reject) => {
    const t = setTimeout(() => {
      reject(
        new Error(
          `core spawn ready timeout (${readyTimeoutMs}ms)${stderr ? ": " + stderr.slice(-500) : ""}`,
        ),
      );
    }, readyTimeoutMs);
    child.on("message", (msg) => {
      if (msg && msg.type === "ready") {
        clearTimeout(t);
        resolve(msg);
      }
    });
    child.once("error", (err) => {
      clearTimeout(t);
      reject(err);
    });
    child.once("exit", (code) => {
      clearTimeout(t);
      reject(
        new Error(
          `core child exited before ready code=${code}${stderr ? ": " + stderr.slice(-500) : ""}`,
        ),
      );
    });
  });

  const api = attachRequestApi((payload) => child.send(payload), async () => {
    try {
      child.kill();
    } catch {
      /* ignore */
    }
  });
  child.on("message", api.onMessage);

  return {
    mode: "fork",
    workspaceId: opts.workspaceId,
    dataRoot: brokered.dataRoot,
    keys: brokered.keys,
    ready: readyInfo,
    ...api,
  };
}

async function spawnElectron(opts) {
  const { readyTimeoutMs = 30_000 } = opts;
  const electronApi = opts.electronApi || tryLoadElectron();
  if (!electronApi?.utilityProcess || !electronApi?.MessageChannelMain) {
    throw new Error("electron utilityProcess/MessageChannelMain required for mode=electron");
  }
  if (!process.versions.electron && !opts.electronApi) {
    throw new Error("mode=electron requires running inside Electron (or pass electronApi)");
  }

  const brokered = brokerOpts(opts);
  const { utilityProcess, MessageChannelMain } = electronApi;

  const child = utilityProcess.fork(CHILD_ELECTRON, [], {
    cwd: path.resolve(here, "../../../BE"),
    stdio: ["ignore", "pipe", "pipe"],
    serviceName: "shinrai-core-be",
    env: { ...brokered.env },
  });

  let stderr = "";
  child.stderr?.on("data", (b) => {
    stderr += String(b);
  });

  await new Promise((resolve, reject) => {
    const t = setTimeout(
      () => reject(new Error(`electron utility spawn timeout${stderr ? ": " + stderr.slice(-400) : ""}`)),
      readyTimeoutMs,
    );
    child.once("spawn", () => {
      clearTimeout(t);
      resolve();
    });
    child.once("error", reject);
    child.once("exit", (code) => {
      clearTimeout(t);
      reject(new Error(`electron core exited early code=${code} stderr=${stderr.slice(-400)}`));
    });
  });

  const { port1, port2 } = new MessageChannelMain();
  const readyInfo = await new Promise((resolve, reject) => {
    const t = setTimeout(
      () =>
        reject(
          new Error(
            `electron port ready timeout stderr=${stderr.slice(0, 500)}`,
          ),
        ),
      readyTimeoutMs,
    );
    port2.once("message", (ev) => {
      if (ev.data && ev.data.type === "ready") {
        clearTimeout(t);
        resolve(ev.data);
      }
    });
    port2.start();
    child.postMessage({ type: "port" }, [port1]);
  });

  const api = attachRequestApi(
    (payload) => port2.postMessage(payload),
    async () => {
      try {
        child.kill();
      } catch {
        /* ignore */
      }
      try {
        port2.close();
      } catch {
        /* ignore */
      }
    },
  );
  port2.on("message", (ev) => api.onMessage(ev.data));

  return {
    mode: "electron",
    workspaceId: opts.workspaceId,
    dataRoot: brokered.dataRoot,
    keys: brokered.keys,
    ready: readyInfo,
    ...api,
  };
}

/** Detect Electron main APIs, or { binary } when only the package path is available. */
export function tryLoadElectron() {
  try {
    const require = createRequire(import.meta.url);
    const electronPath = require.resolve("electron", {
      paths: [path.join(here, "../../stage0"), here],
    });
    if (!process.versions.electron) {
      return { binary: electronPath, inProcess: false };
    }
    const electron = require("electron");
    return { inProcess: true, ...electron, binary: electronPath };
  } catch {
    return null;
  }
}
