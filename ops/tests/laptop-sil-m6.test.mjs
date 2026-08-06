/**
 * Shape gate for M6 SIL cutover wiring.
 * Run: node --test ops/tests/laptop-sil-m6.test.mjs
 */
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");

test("laptop-sil-m6-prove emits LAPTOP_SIL_M6_PROVE_OK and Spark-native doctrine", () => {
  const prove = readFileSync(join(repo, "ops/laptop-sil-m6-prove.ts"), "utf8");
  assert.match(prove, /LAPTOP_SIL_M6_PROVE_OK/);
  assert.match(prove, /SIL_SPARK_BASE_URL/);
  assert.match(prove, /tool-loop-matrix-sil/);
  assert.match(prove, /sil-orchestrator-default-off/);
  assert.match(prove, /no-era-a-genius-port/);
});

test("cutover env fragment wires SIL_SPARK_* to :8900 (opt-in strangler)", () => {
  const sh = readFileSync(join(repo, "ops/h200-spark-product-cutover-env.sh"), "utf8");
  assert.match(sh, /SIL_SPARK_BASE_URL=\$\{GATEWAY\}/);
  assert.match(sh, /SIL_SPARK_TOKEN=\$\{CUTOVER_TOKEN\}/);
  assert.match(sh, /SIL_PRODUCT_OCR_URL=/);
  assert.match(sh, /Do NOT default SIL_ORCHESTRATOR=1/);
  assert.doesNotMatch(sh, /^SIL_ORCHESTRATOR=1$/m);
});

test("ws-sil-ga-env documents Phase 6 tool-loop → SIL", () => {
  const sh = readFileSync(join(repo, "ops/ws-sil-ga-env.sh"), "utf8");
  assert.match(sh, /agent\.tool_loop_v1 → SIL/);
  assert.doesNotMatch(sh, /remains Hermes until Phase 6/);
  assert.match(sh, /SIL_SPARK_BASE_URL/);
  assert.match(sh, /laptop-sil-m6-prove/);
});

test("BE strangler matrix routes tool-loop to sil", () => {
  const src = readFileSync(join(repo, "projects/shinrai/BE/src/lib/silStrangler.ts"), "utf8");
  assert.match(src, /"agent\.tool_loop_v1":\s*"sil"/);
});

test("SIL recipe catalog has no host:port literals", () => {
  const dir = join(repo, "projects/shinrai/intelligence/sil/recipes/catalog");
  for (const name of readdirSync(dir).filter((f) => f.endsWith(".yaml"))) {
    const body = readFileSync(join(dir, name), "utf8");
    assert.doesNotMatch(body, /https?:\/\//, name);
    assert.doesNotMatch(body, /:\d{4,5}\b/, name);
  }
});

test("sessiondb retirement path notes tool-loop cutover landed", () => {
  const md = readFileSync(join(repo, "docs/implementation/sil-sessiondb-retirement-path.md"), "utf8");
  assert.match(md, /Phase 6|tool-loop.*SIL|cutover landed/i);
});
