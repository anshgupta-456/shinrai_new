/**
 * Q3 — Electron utilityProcess + MessagePort throughput (Stage 0).
 * Protocol matches Electron docs: send port1 to child, listen on port2.
 */
const { app, utilityProcess, MessageChannelMain } = require("electron");
const { writeFileSync, mkdirSync } = require("node:fs");
const { dirname, join } = require("node:path");

const here = __dirname;
const outDir = join(here, "..", "results");
mkdirSync(outDir, { recursive: true });
const ROUNDS = Number(process.env.STAGE0_IPC_ROUNDS || 2000);

function finish(report) {
  const out = join(outDir, `q3-electron-${Date.now()}.json`);
  writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify(report, null, 2));
  console.log("wrote", out);
  app.exit(report.status === "pass" ? 0 : 1);
}

async function measure() {
  const childPath = join(here, "utility_process_child.cjs");
  const child = utilityProcess.fork(childPath, [], {
    stdio: ["ignore", "pipe", "pipe"],
    serviceName: "shinrai-stage0-ipc",
  });

  let childErr = "";
  if (child.stderr) {
    child.stderr.on("data", (b) => {
      childErr += b.toString();
    });
  }
  let childOut = "";
  if (child.stdout) {
    child.stdout.on("data", (b) => {
      childOut += b.toString();
    });
  }

  await new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error("child spawn timeout")), 15000);
    child.once("spawn", () => {
      clearTimeout(t);
      resolve();
    });
    child.once("error", reject);
    child.once("exit", (code) => {
      reject(new Error(`child exited early code=${code} stderr=${childErr}`));
    });
  });

  const { port1, port2 } = new MessageChannelMain();
  const ready = new Promise((resolve, reject) => {
    const t = setTimeout(
      () =>
        reject(
          new Error(
            `ready timeout childOut=${childOut.slice(0, 200)} childErr=${childErr.slice(0, 400)}`
          )
        ),
      10000
    );
    port2.once("message", (ev) => {
      if (ev.data && ev.data.type === "ready") {
        clearTimeout(t);
        resolve();
      }
    });
    port2.start();
  });

  child.postMessage({ type: "port" }, [port1]);
  await ready;

  const t0 = performance.now();
  let got = 0;
  await new Promise((resolve, reject) => {
    const t = setTimeout(
      () => reject(new Error(`timeout after ${got}/${ROUNDS}`)),
      30000
    );
    port2.on("message", (ev) => {
      if (ev.data && ev.data.type === "pong") {
        got += 1;
        if (got >= ROUNDS) {
          clearTimeout(t);
          resolve();
        }
      }
    });
    for (let i = 0; i < ROUNDS; i += 1) {
      port2.postMessage({ type: "ping", i });
    }
  });
  const ms = performance.now() - t0;
  const rps = (ROUNDS / ms) * 1000;
  try {
    child.kill();
  } catch {
    /* ignore */
  }
  port2.close();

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
  try {
    finish(await measure());
  } catch (err) {
    finish({
      id: "Q3",
      os: process.platform,
      status: "fail",
      detail: String(err && err.message ? err.message : err),
      electron: process.versions.electron,
    });
  }
});
