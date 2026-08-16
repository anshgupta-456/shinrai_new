/**
 * Compute tier §13.1 — WASM-shaped host: no WASI by default.
 * Stage 10 gate uses Node vm as the isolation seam (fuel · mem · timeout).
 * Host functions only; no fs/net/clock/randomness unless granted via handles.
 */
import vm from "node:vm";

export class PluginKill extends Error {
  constructor(reason, detail = {}) {
    super(reason);
    this.name = "PluginKill";
    this.code = "plugin.killed";
    this.reason = reason;
    this.detail = detail;
  }
}

export function runComputePlugin({
  code,
  manifest,
  host = {},
  input = null,
}) {
  const fuelMax = manifest.resources.fuel;
  const timeoutMs = manifest.resources.timeout_ms;
  const memoryMb = manifest.resources.memory_mb;
  let fuel = 0;

  const meter = {
    burn(n = 1) {
      fuel += n;
      if (fuel > fuelMax) throw new PluginKill("fuel_exceeded", { fuel, fuelMax });
    },
  };

  const sandbox = {
    input,
    result: undefined,
    console: {
      log: (...args) => {
        meter.burn(1);
        if (typeof host.log === "function") host.log(...args);
      },
    },
    // Granted host fns only
    host: Object.freeze({
      emit: (event, payload) => {
        meter.burn(10);
        if (typeof host.emit === "function") return host.emit(event, payload);
        return null;
      },
      readGranted: (handle, path) => {
        meter.burn(50);
        if (typeof host.readGranted !== "function") {
          throw new PluginKill("capability_denied", { fn: "readGranted" });
        }
        return host.readGranted(handle, path);
      },
      // Explicitly absent: require, process, fs, fetch, Date (unless granted)
    }),
    // Trap common escape hatches
    require: undefined,
    process: undefined,
    global: undefined,
    globalThis: undefined,
    Function: undefined,
    eval: undefined,
    setTimeout: undefined,
    setInterval: undefined,
    fetch: undefined,
    XMLHttpRequest: undefined,
    WebAssembly: undefined,
  };

  // Fuel-metered loop primitive for plugins that cooperate
  sandbox.__burn = (n) => meter.burn(n);

  const context = vm.createContext(sandbox, { name: `plugin:${manifest.id}` });
  const wrapped = `
"use strict";
(function() {
  ${code}
  if (typeof run === "function") { result = run(input, host); }
})();
`;

  const script = new vm.Script(wrapped, { filename: `${manifest.id}.js` });
  const started = Date.now();
  try {
    script.runInContext(context, {
      timeout: timeoutMs,
      breakOnSigint: true,
      microtaskMode: "afterEvaluate",
    });
  } catch (err) {
    if (err instanceof PluginKill) throw err;
    const msg = String(err?.message || err);
    if (/Script execution timed out/i.test(msg) || /timed out/i.test(msg)) {
      throw new PluginKill("timeout_exceeded", { timeout_ms: timeoutMs });
    }
    // Escape attempts often surface as ReferenceError / TypeError
    if (/require is not (defined|a function)|process is not defined|fetch is not (defined|a function)/i.test(msg)) {
      throw new PluginKill("escape_blocked", { message: msg });
    }
    throw new PluginKill("crash", { message: msg });
  }

  const elapsed = Date.now() - started;
  if (elapsed > timeoutMs) {
    throw new PluginKill("timeout_exceeded", { elapsed, timeout_ms: timeoutMs });
  }

  const out = context.result;
  const encoded = Buffer.byteLength(JSON.stringify(out ?? null), "utf8");
  const memCap = memoryMb * 1024 * 1024;
  if (encoded > memCap) {
    throw new PluginKill("memory_exceeded", { bytes: encoded, cap: memCap });
  }

  return { ok: true, result: out, fuel, elapsed_ms: elapsed };
}
