/**
 * M3 optional Qwen9B sidecar — shape + fail-soft gate (no GPU required).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Run: node --test ops/tests/laptop-qwen9b-sidecar.test.mjs
 */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const script = join(repo, "ops/laptop-qwen9b-sidecar.sh");
const proveTs = join(repo, "ops/laptop-qwen9b-sidecar-prove.ts");
const visionTunnel = join(repo, "ops/vision-tunnel.sh");
const factoryCompose = join(repo, "deploy/product/docker-compose.factory-cad.yml");
const tmpDirs = [];

after(() => {
  for (const d of tmpDirs) {
    try {
      rmSync(d, { recursive: true, force: true });
    } catch {
      /* ignore */
    }
  }
});

function findBash() {
  if (process.env.BASH_PATH && existsSync(process.env.BASH_PATH)) return process.env.BASH_PATH;
  for (const c of [
    "D:\\Program Files\\Git\\bin\\bash.exe",
    "C:\\Program Files\\Git\\bin\\bash.exe",
    "/bin/bash",
  ]) {
    if (existsSync(c)) return c;
  }
  return "bash";
}

const BASH = findBash();

function bash(args, opts = {}) {
  const r = spawnSync(BASH, args, { encoding: "utf8", cwd: repo, ...opts });
  if (r.error) throw r.error;
  return r;
}

test("sidecar lifecycle script and prove exist", () => {
  assert.ok(existsSync(script));
  assert.ok(existsSync(proveTs));
  assert.ok(existsSync(visionTunnel));
  const sh = readFileSync(script, "utf8");
  assert.match(sh, /SHINRAI_CUTOVER_ENABLE_QWEN/);
  assert.match(sh, /--enable-env/);
  assert.match(sh, /--disable-env/);
  assert.match(sh, /--prove-failsoft/);
  assert.match(sh, /vision-tunnel/);
  assert.doesNotMatch(sh, /max_llm_residents/);
  assert.doesNotMatch(sh, /Spark.*residency/i);
});

test("--help exits 0", () => {
  const r = bash([script, "--help"]);
  assert.equal(r.status, 0, r.stderr);
});

test("--tunnel-hint prints H200 recipe", () => {
  const r = bash([script, "--tunnel-hint"]);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /vision-tunnel/);
  assert.match(r.stdout, /8009/);
  assert.match(r.stdout, /enable-env/);
});

test("--enable-env / --disable-env round-trip on temp cutover file", () => {
  const dir = mkdtempSync(join(tmpdir(), "m3-qwen-"));
  tmpDirs.push(dir);
  const envFile = join(dir, "spark-cutover.env");
  writeFileSync(envFile, "SHINRAI_SPARK_URL=http://127.0.0.1:8900\n");
  const en = bash([script, "--enable-env"], {
    env: { ...process.env, SHINRAI_SPARK_CUTOVER_ENV_FILE: envFile, HOME: dir },
  });
  assert.equal(en.status, 0, en.stderr);
  let body = readFileSync(envFile, "utf8");
  assert.match(body, /^SHINRAI_CUTOVER_ENABLE_QWEN=1$/m);
  assert.match(body, /^FACTORY_QWEN9B_VL_URL=http:\/\/127\.0\.0\.1:8009\/v1$/m);
  assert.match(body, /^FACTORY_VISION_BACKEND=qwen9b$/m);

  const dis = bash([script, "--disable-env"], {
    env: { ...process.env, SHINRAI_SPARK_CUTOVER_ENV_FILE: envFile, HOME: dir },
  });
  assert.equal(dis.status, 0, dis.stderr);
  body = readFileSync(envFile, "utf8");
  assert.match(body, /^SHINRAI_CUTOVER_ENABLE_QWEN=0$/m);
  assert.match(body, /^FACTORY_QWEN9B_VL_URL=http:\/\/127\.0\.0\.1:8083\/v1$/m);
  assert.match(body, /^FACTORY_VISION_BACKEND=qwen9b$/m);
});

test("factory-cad compose defaults Factory genius to Spark Qwen :8083", () => {
  const yml = readFileSync(factoryCompose, "utf8");
  assert.match(yml, /FACTORY_QWEN9B_VL_URL: \$\{FACTORY_QWEN9B_VL_URL:-http:\/\/host\.docker\.internal:8083\/v1\}/);
  assert.match(yml, /FACTORY_VISION_BACKEND: \$\{FACTORY_VISION_BACKEND:-qwen9b\}/);
  assert.match(yml, /FACTORY_GENIUS_URL:.*8083/);
});

test("Factory extract_sketch_qwen9b fails soft when URL unset", () => {
  const py = readFileSync(
    join(repo, "projects/shinrai/factory/vision/extract_sketch_qwen9b.py"),
    "utf8",
  );
  assert.match(py, /qwen9b_vision_unavailable/);
});

test("BE qwen9bDoc returns null when URL empty", () => {
  const ts = readFileSync(join(repo, "projects/shinrai/BE/src/lib/qwen9bDoc.ts"), "utf8");
  assert.match(ts, /return u \|\| null/);
});
