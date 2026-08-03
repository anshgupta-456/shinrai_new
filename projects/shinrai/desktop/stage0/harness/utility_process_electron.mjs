/**
 * Q3 — Electron utilityProcess + MessagePort throughput (Stage 0).
 * Run: npm run probe:ipc:electron
 */
import { app, utilityProcess } from "electron";
import { writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const here = dirname(fileURLToPath(import.meta.url));
const outDir = join(here, "..", "results");
mkdirSync(outDir, { recursive: true });

const ROUNDS = Number(process.env.STAGE0_IPC_ROUNDS || 2000);

async function measure() {
  const childPath = join(here, "utility_process_child.cjs");
  const child = utilityProcess.fork(childPath, [], {
    stdio: "pipe",
    serviceName: "shinrai-stage0-ipc",
  });

  await new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error("child spawn timeout")), 15000);
    child.once("spawn", () => {
      clearTimeout(t);
      resolve();
    });
    child.once("error", reject);
  });

  const { MessageChannelMain } = require("electron");
  const { port1, port2 } = new MessageChannelMain();
  child.postMessage({ type: "port" }, [port2]);

  await new Promise((resolve) => {
    port1.once("message", (ev) => {
      if (ev.data && ev.data.type === "ready") resolve();
    });
    port1.start();
  });

  const t0 = performance.now();
  let got = 0;
  await new Promise((resolve, reject) => {
    const t = setTimeout(
      () => reject(new Error(`timeout after ${got}/${ROUNDS}`)),
      30000
    );
    port1.on("message", (ev) => {
      if (ev.data && ev.data.type === "pong") {
        got += 1;
        if (got >= ROUNDS) {
          clearTimeout(t);
          resolve();
        }
      }
    });
    for (let i = 0; i < ROUNDS; i += 1) {
      port1.postMessage({ type: "ping", i });
    }
  });
  const ms = performance.now() - t0;
  const rps = (ROUNDS / ms) * 1000;
  child.kill();
  port1.close();

  // Gate: sustain ≥ 5k msg/s round-trip on a quiet laptop is a soft floor;
  // record raw number — Stage 3 tunes. Fail only if rounds incomplete.
  return {
    id: "Q3",
    os: process.platform,
    status: got === ROUNDS ? "pass" : "fail",
    rounds: ROUNDS,
    got,
    ms: Number(ms.toFixed(2)),
    msgs_per_sec: Number(rps.toFixed(1)),
    detail: "Electron utilityProcess + MessageChannelMain ping/pong",
    electron: process.versions.electron,
  };
}

app.whenReady().then(async () => {
  let report;
  try {
    report = await measure();
  } catch (err) {
    report = {
      id: "Q3",
      os: process.platform,
      status: "fail",
      detail: String(err && err.message ? err.message : err),
    };
  }
  const out = join(outDir, `q3-electron-${Date.now()}.json`);
  writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify(report, null, 2));
  console.log("wrote", out);
  app.exit(report.status === "pass" ? 0 : 1);
});
