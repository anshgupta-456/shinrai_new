/**
 * M4 Factory integration — shape gate (no live Docker required for unit checks).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Run: node --test ops/tests/laptop-factory-integration.test.mjs
 */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const proveTs = join(repo, "ops/laptop-factory-integration-prove.ts");
const upSh = join(repo, "ops/laptop-factory-integration-up.sh");
const factoryRoutes = join(repo, "projects/shinrai/BE/src/routes/factory.ts");
const factoryCompose = join(repo, "deploy/product/docker-compose.factory-cad.yml");
const cutoverEnv = join(repo, "ops/h200-spark-product-cutover-env.sh");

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

test("integration prove + up scripts exist", () => {
  assert.ok(existsSync(proveTs));
  assert.ok(existsSync(upSh));
  const ts = readFileSync(proveTs, "utf8");
  assert.match(ts, /LAPTOP_FACTORY_INTEGRATION_PROVE_OK/);
  assert.match(ts, /samples\/\$\{SAMPLE_ID\}\/job/);
  assert.match(ts, /core-factory-proxy/);
  assert.match(ts, /genius-openai-proxy/);
  assert.match(ts, /qwen9b-sidecar/);
});

test("Core factory routes proxy to SHINRAI_FACTORY_URL", () => {
  const src = readFileSync(factoryRoutes, "utf8");
  assert.match(src, /SHINRAI_FACTORY_URL/);
  assert.match(src, /127\.0\.0\.1:8420/);
  assert.match(src, /\/factory\/samples/);
  assert.match(src, /samples\/:id\/job/);
});

test("Factory CAD compose wires genius + empty Qwen + render/compile", () => {
  const yml = readFileSync(factoryCompose, "utf8");
  assert.match(yml, /FACTORY_GENIUS_URL/);
  assert.match(yml, /FACTORY_QA_URL/);
  assert.match(yml, /FACTORY_DESIGNER_URL/);
  assert.match(yml, /FACTORY_RENDER_URL: http:\/\/factory-render:8421/);
  assert.match(yml, /FACTORY_COMPILE_URL: http:\/\/factory-compile:8422/);
  assert.match(yml, /8910/);
});

test("cutover env points Factory LLM at genius and exposes FACTORY_URL", () => {
  const r = spawnSync(findBash(), [cutoverEnv], { encoding: "utf8", cwd: repo });
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /^SHINRAI_FACTORY_URL=http:\/\/127\.0\.0\.1:8420$/m);
  assert.match(r.stdout, /^FACTORY_GENIUS_URL=/m);
  assert.match(r.stdout, /^FACTORY_QA_URL=/m);
  assert.match(r.stdout, /^FACTORY_DESIGNER_URL=/m);
  assert.match(r.stdout, /^FACTORY_CONDUCTOR_URL=/m);
});

test("integration up --help exits 0", () => {
  const r = spawnSync(findBash(), [upSh, "--help"], { encoding: "utf8", cwd: repo });
  assert.equal(r.status, 0, r.stderr);
});
