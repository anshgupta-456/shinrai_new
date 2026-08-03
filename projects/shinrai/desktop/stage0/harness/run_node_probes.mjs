/**
 * Aggregate Node/Electron Stage 0 probes into one results file.
 */
import { spawnSync } from "node:child_process";
import { writeFileSync, mkdirSync, readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const outDir = join(root, "results");
mkdirSync(outDir, { recursive: true });

function run(cmd, args, env = {}) {
  const r = spawnSync(cmd, args, {
    cwd: root,
    encoding: "utf8",
    env: { ...process.env, ...env },
    shell: process.platform === "win32",
  });
  return {
    status: r.status,
    stdout: r.stdout || "",
    stderr: r.stderr || "",
  };
}

const q1 = run("node", ["harness/sqlcipher_wal_mmap.mjs"]);
const q3node = run("node", ["harness/utility_process_probe.mjs"]);
const q3el = run("npx", ["electron", "harness/utility_process_electron.cjs"]);

function lastJson(prefix) {
  const files = readdirSync(outDir)
    .filter((f) => f.startsWith(prefix) && f.endsWith(".json"))
    .sort();
  if (!files.length) return null;
  return JSON.parse(readFileSync(join(outDir, files[files.length - 1]), "utf8"));
}

const report = {
  programme: "phase6-stage0-node",
  generated_at: new Date().toISOString(),
  q1: lastJson("q1-node-") || { status: "fail", detail: q1.stderr || q1.stdout },
  q3_node_stub: lastJson("q3-") || { status: "blocked" },
  q3_electron: lastJson("q3-electron-") || {
    status: "fail",
    detail: (q3el.stderr || q3el.stdout).slice(0, 2000),
  },
  raw: {
    q1_exit: q1.status,
    q3_electron_exit: q3el.status,
  },
};

const out = join(outDir, `stage0-node-${Date.now()}.json`);
writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
console.log(JSON.stringify(report, null, 2));
console.log("wrote", out);
process.exit(
  report.q1?.status === "pass" && report.q3_electron?.status === "pass" ? 0 : 1
);
