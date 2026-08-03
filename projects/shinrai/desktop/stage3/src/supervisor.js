/**
 * Main supervisor (§2.2 · §24) — single-instance lock, Core child, typed IPC client.
 * Holds no user-data logic.
 */
import { fork } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { makeReq, validateInbound } from "./ipc.js";
import { forceClearLock, tryAcquireSingleInstance } from "./lock.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const CORE_ENTRY = path.join(here, "core.js");

export class Supervisor {
  /**
   * @param {object} opts
   * @param {string} opts.dataRoot
   * @param {NodeJS.ProcessEnv} [opts.env]
   * @param {boolean} [opts.clearStaleLock]
   */
  constructor({ dataRoot, env = process.env, clearStaleLock = false } = {}) {
    if (!dataRoot) throw new Error("dataRoot required");
    this.dataRoot = dataRoot;
    this.env = { ...env, SHINRAI_DATA_ROOT: dataRoot };
    this.lock = null;
    this.child = null;
    this._pending = new Map();
    this._ready = null;
    this._readyResolve = null;
    this.boot = { cold_start_ms: null, core_ready_ms: null };
    if (clearStaleLock) forceClearLock(dataRoot);
  }

  async start() {
    const t0 = performance.now();
    const lock = tryAcquireSingleInstance(this.dataRoot);
    if (lock.denied) {
      const err = new Error(`single-instance lock held by pid ${lock.holder}`);
      err.code = "SINGLE_INSTANCE";
      err.holder = lock.holder;
      throw err;
    }
    this.lock = lock;

    this._ready = new Promise((resolve) => {
      this._readyResolve = resolve;
    });

    this.child = fork(CORE_ENTRY, [], {
      env: this.env,
      stdio: ["pipe", "pipe", "pipe", "ipc"],
    });

    this.child.on("message", (msg) => this.#onMessage(msg));
    this.child.on("exit", (code, signal) => {
      for (const [, p] of this._pending) {
        p.reject(new Error(`core exited code=${code} signal=${signal}`));
      }
      this._pending.clear();
    });

    await this._ready;
    this.boot.core_ready_ms = performance.now() - t0;

    const boot = await this.request("bootstrap", {});
    this.boot.cold_start_ms = performance.now() - t0;
    this.boot.device_id = boot.device_id;
    this.boot.bootstrap_ready_ms = boot.ready_ms;
    return this.boot;
  }

  #onMessage(msg) {
    const v = validateInbound(msg);
    if (!v.ok) return;
    if (msg.kind === "event" && msg.type === "core.ready") {
      if (this._readyResolve) {
        this._readyResolve(msg.payload);
        this._readyResolve = null;
      }
      return;
    }
    if (msg.kind === "res") {
      const pending = this._pending.get(msg.id);
      if (!pending) return;
      this._pending.delete(msg.id);
      if (msg.ok) pending.resolve(msg.result);
      else {
        const err = new Error(msg.error?.message || "core error");
        err.code = msg.error?.code || "CORE_ERROR";
        pending.reject(err);
      }
    }
  }

  request(method, params = {}, { deadline_ms = 15000 } = {}) {
    if (!this.child || !this.child.connected) {
      return Promise.reject(Object.assign(new Error("core not connected"), { code: "NO_CORE" }));
    }
    const req = makeReq(method, params, { deadline_ms });
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this._pending.delete(req.id);
        reject(Object.assign(new Error(`deadline ${method}`), { code: "DEADLINE" }));
      }, deadline_ms);
      this._pending.set(req.id, {
        resolve: (r) => {
          clearTimeout(timer);
          resolve(r);
        },
        reject: (e) => {
          clearTimeout(timer);
          reject(e);
        },
      });
      this.child.send(req);
    });
  }

  /** Forced kill — no clean shutdown (recovery path on next start). */
  killCore() {
    if (this.child) {
      this.child.kill("SIGKILL");
      this.child = null;
    }
  }

  async stopClean() {
    try {
      if (this.child && this.child.connected) {
        await this.request("shutdown", {}, { deadline_ms: 3000 });
      }
    } catch {
      /* force */
    }
    if (this.child) {
      this.child.kill();
      this.child = null;
    }
    if (this.lock) {
      this.lock.release();
      this.lock = null;
    }
  }
}
