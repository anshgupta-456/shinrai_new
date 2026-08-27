/**
 * M2 Factory CAD compose + bring-up script shape gate.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Run: node --test ops/tests/laptop-factory-cad.test.mjs
 */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const compose = join(repo, "deploy/product/docker-compose.factory-cad.yml");
const upScript = join(repo, "ops/laptop-factory-cutover-up.sh");
const proveTs = join(repo, "ops/laptop-factory-cutover-prove.ts");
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

function activeLines(text) {
  return text
    .split(/\r?\n/)
    .filter((line) => {
      const t = line.trim();
      return t && !t.startsWith("#");
    })
    .join("\n");
}

test("factory-cad compose exists and binds 8420/8421/8422", () => {
  const yml = readFileSync(compose, "utf8");
  assert.match(yml, /8420:8420/);
  assert.match(yml, /8421:8421/);
  assert.match(yml, /8422:8422/);
  assert.match(yml, /container_name: shinrai-factory$/m);
  assert.match(yml, /container_name: shinrai-factory-render$/m);
  assert.match(yml, /container_name: shinrai-factory-compile$/m);
  assert.match(yml, /FACTORY_VISION_BACKEND:.*qwen9b/);
  const active = activeLines(yml);
  assert.doesNotMatch(active, /llm-qwen9b/);
  assert.doesNotMatch(active, /llm-qwopus/);
  assert.doesNotMatch(active, /llm-genius/);
  assert.match(active, /8083/);
});

test("factory-cad compose is standalone (no product secret required vars)", () => {
  const yml = readFileSync(compose, "utf8");
  assert.doesNotMatch(yml, /SUPABASE_JWT_SECRET:\?/);
  assert.doesNotMatch(yml, /CLOUDFLARED_CREDENTIALS_FILE:\?/);
  assert.doesNotMatch(yml, /RUNTIME_KEY_CORPORATE:\?/);
});

test("bring-up script and prove script exist", () => {
  assert.ok(existsSync(upScript));
  assert.ok(existsSync(proveTs));
  const sh = readFileSync(upScript, "utf8");
  assert.match(sh, /docker-compose\.factory-cad\.yml/);
  assert.match(sh, /LAPTOP_FACTORY_CAD_UP_OK/);
  assert.match(sh, /LAPTOP_FACTORY_CAD_DOWN_OK/);
});

test("cutover env exports SHINRAI_FACTORY_URL for Core", () => {
  const r = spawnSync(findBash(), [cutoverEnv], {
    encoding: "utf8",
    cwd: repo,
    env: { ...process.env, SHINRAI_SPARK_TOKEN: process.env.SHINRAI_SPARK_TOKEN || "hygiene-test-token" },
  });
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /^SHINRAI_FACTORY_URL=http:\/\/127\.0\.0\.1:8420$/m);
});

test("bring-up rewrites loopback genius URL for Docker host gateway", () => {
  const sh = readFileSync(upScript, "utf8");
  assert.match(sh, /rewrite_docker_host/);
  assert.match(sh, /host\.docker\.internal/);
  assert.match(sh, /127\.0\.0\.1\/host\.docker\.internal/);
});

test("bring-up --help exits 0", () => {
  const r = spawnSync(findBash(), [upScript, "--help"], { encoding: "utf8", cwd: repo });
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /Factory CAD/);
});
