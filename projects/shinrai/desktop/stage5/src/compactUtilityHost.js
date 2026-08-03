/**
 * Main-side host for DT-2 compact in a utilityProcess (Electron) or Node fork stand-in.
 * Mirrors Stage 0 MessageChannel / Stage 3 fork patterns without requiring Electron for hermetic gates.
 */
import { fork } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const here = path.dirname(fileURLToPath(import.meta.url));
const CHILD = path.join(here, "compactUtilityChild.cjs");

let reqId = 0;

/**
 * @param {'fork'|'electron'} [mode]
 */
export async function spawnCompactUtility({ mode = "fork", electronApi = null } = {}) {
  if (mode === "electron") {
    return spawnElectron(electronApi);
  }
  return spawnFork();
}

function spawnFork() {
  const child = fork(CHILD, [], {
    stdio: ["ignore", "pipe", "pipe", "ipc"],
  });
  let readyResolve;
  const ready = new Promise((resolve, reject) => {
    readyResolve = resolve;
    const t = setTimeout(() => reject(new Error("compact utility fork ready timeout")), 15000);
    child.on("message", (msg) => {
      if (msg && msg.type === "ready") {
        clearTimeout(t);
        resolve();
      }
    });
    child.once("error", reject);
  });

  const pending = new Map();
  child.on("message", (msg) => {
    if (!msg || msg.type === "ready") return;
    const p = pending.get(msg.id);
    if (p) {
      pending.delete(msg.id);
      if (msg.ok === false) p.reject(new Error(msg.error || "child error"));
      else p.resolve(msg);
    }
  });

  async function request(payload) {
    await ready;
    const id = `r${++reqId}`;
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      child.send({ ...payload, id });
    });
  }

  return {
    mode: "fork",
    request,
    async shutdown() {
      try {
        await request({ type: "shutdown" });
      } catch {
        /* ignore */
      }
      try {
        child.kill();
      } catch {
        /* ignore */
      }
    },
  };
}

async function spawnElectron(electronApi) {
  const { utilityProcess, MessageChannelMain } = electronApi;
  const child = utilityProcess.fork(CHILD, [], {
    stdio: ["ignore", "pipe", "pipe"],
    serviceName: "shinrai-stage5-compact",
  });
  await new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error("electron utility spawn timeout")), 15000);
    child.once("spawn", () => {
      clearTimeout(t);
      resolve();
    });
    child.once("error", reject);
  });

  const { port1, port2 } = new MessageChannelMain();
  const pending = new Map();
  await new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error("electron port ready timeout")), 10000);
    port2.once("message", (ev) => {
      if (ev.data && ev.data.type === "ready") {
        clearTimeout(t);
        resolve();
      }
    });
    port2.start();
    child.postMessage({ type: "port" }, [port1]);
  });

  port2.on("message", (ev) => {
    const msg = ev.data;
    if (!msg || msg.type === "ready") return;
    const p = pending.get(msg.id);
    if (p) {
      pending.delete(msg.id);
      if (msg.ok === false) p.reject(new Error(msg.error || "child error"));
      else p.resolve(msg);
    }
  });

  function request(payload) {
    const id = `r${++reqId}`;
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      port2.postMessage({ ...payload, id });
    });
  }

  return {
    mode: "electron",
    request,
    async shutdown() {
      try {
        await request({ type: "shutdown" });
      } catch {
        /* ignore */
      }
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
  };
}

/** Detect Electron main and return APIs, or null. */
export function tryLoadElectron() {
  try {
    const require = createRequire(import.meta.url);
    // Prefer sibling stage0 install
    const electronPath = require.resolve("electron", {
      paths: [path.join(here, "../../stage0"), here],
    });
    // electron package exports a path string to binary when required from Node —
    // only real when running *inside* Electron. Check process.versions.electron.
    if (!process.versions.electron) {
      return { binary: electronPath, inProcess: false };
    }
    // eslint-disable-next-line import/no-commonjs
    const electron = require("electron");
    return { inProcess: true, ...electron, binary: electronPath };
  } catch {
    return null;
  }
}
