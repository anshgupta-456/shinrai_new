/**
 * Compact utility child — Electron utilityProcess (MessagePort) or Node fork (IPC).
 * Owns DenseIndex in-process; Main never mutates mapped generations across the boundary.
 *
 * Protocol:
 *   init { dir, dim } → { ok }
 *   append { vec: number[] } → { rowid }
 *   buildTiers → { meta }
 *   tombstone { rowid } → { ok }
 *   compact { signals } → IndexCompactJob result
 *   shutdown → { ok } + exit
 */
const path = require("node:path");

let dense = null;
let IndexCompactJob = null;
let LocalArbiter = null;
let DenseIndex = null;

async function ensureMods() {
  if (DenseIndex) return;
  const denseMod = await import(pathToFileUrl(path.join(__dirname, "dense.js")));
  const maint = await import(pathToFileUrl(path.join(__dirname, "indexMaintenance.js")));
  DenseIndex = denseMod.DenseIndex;
  IndexCompactJob = maint.IndexCompactJob;
  LocalArbiter = maint.LocalArbiter;
}

function pathToFileUrl(p) {
  let u = path.resolve(p).replace(/\\/g, "/");
  if (!u.startsWith("/")) u = `/${u}`;
  return `file://${u}`;
}

async function handle(msg) {
  await ensureMods();
  const type = msg && msg.type;
  if (type === "init") {
    dense = new DenseIndex({ dir: msg.dir, dim: msg.dim || 64 });
    return { ok: true, type: "init" };
  }
  if (type === "append") {
    if (!dense) throw new Error("not initialized");
    const rowid = dense.append(Float32Array.from(msg.vec));
    return { ok: true, type: "append", rowid };
  }
  if (type === "buildTiers") {
    if (!dense) throw new Error("not initialized");
    const meta = dense.buildTiers();
    return { ok: true, type: "buildTiers", generation: meta.generation, active_i8: meta.active_i8 };
  }
  if (type === "tombstone") {
    if (!dense) throw new Error("not initialized");
    dense.tombstone(msg.rowid);
    return { ok: true, type: "tombstone", ratio: dense.tombstoneRatio() };
  }
  if (type === "compact") {
    if (!dense) throw new Error("not initialized");
    const signals = msg.signals || { power: "ac", focused: false, idleMs: 6 * 60 * 1000 };
    const arbiter = new LocalArbiter(signals);
    const job = new IndexCompactJob({ index: dense, arbiter });
    const result = job.run({ id: msg.id || `util-compact-${Date.now()}` });
    return { ok: true, type: "compact", result };
  }
  if (type === "shutdown") {
    dense = null;
    return { ok: true, type: "shutdown" };
  }
  throw new Error(`unknown type ${type}`);
}

function bindPort(port) {
  port.on("message", async (ev) => {
    const msg = ev && Object.prototype.hasOwnProperty.call(ev, "data") ? ev.data : ev;
    try {
      const reply = await handle(msg);
      port.postMessage({ id: msg.id, ...reply });
      if (msg.type === "shutdown") {
        setTimeout(() => process.exit(0), 10);
      }
    } catch (err) {
      port.postMessage({
        id: msg && msg.id,
        ok: false,
        error: String(err && err.message ? err.message : err),
      });
    }
  });
  if (typeof port.start === "function") port.start();
  port.postMessage({ type: "ready" });
}

if (process.parentPort) {
  // Electron utilityProcess
  process.parentPort.once("message", (e) => {
    try {
      const ports = e.ports || [];
      const p = ports[0];
      if (!p) {
        process.stderr.write("compact-utility-child: no port\n");
        process.exit(2);
        return;
      }
      bindPort(p);
    } catch (err) {
      process.stderr.write(`compact-utility-child: ${err}\n`);
      process.exit(3);
    }
  });
} else if (typeof process.send === "function") {
  // Node fork IPC stand-in (Stage 3 Core pattern)
  process.on("message", async (msg) => {
    try {
      if (msg && msg.type === "port-shim-ready") {
        process.send({ type: "ready" });
        return;
      }
      const reply = await handle(msg);
      process.send({ id: msg.id, ...reply });
      if (msg.type === "shutdown") {
        setTimeout(() => process.exit(0), 10);
      }
    } catch (err) {
      process.send({
        id: msg && msg.id,
        ok: false,
        error: String(err && err.message ? err.message : err),
      });
    }
  });
  process.send({ type: "ready" });
} else {
  process.stderr.write("compact-utility-child: no parentPort/IPC\n");
  process.exit(4);
}
