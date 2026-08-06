/**
 * M1 cutover env hygiene — FastLane/Qwen optional-off must not leak Era A DNS.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Run: node --test ops/tests/spark-cutover-env-hygiene.test.mjs
 */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const envScript = join(repo, "ops/h200-spark-product-cutover-env.sh");
const cutoverScript = join(repo, "ops/ws-product-spark-cutover.sh");
const override = join(repo, "deploy/product/docker-compose.spark-cutover.yml");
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
  const candidates = [
    "D:\\Program Files\\Git\\bin\\bash.exe",
    "C:\\Program Files\\Git\\bin\\bash.exe",
    "C:\\Program Files (x86)\\Git\\bin\\bash.exe",
    "/bin/bash",
    "/usr/bin/bash",
  ];
  for (const c of candidates) {
    if (existsSync(c)) return c;
  }
  return "bash";
}

const BASH = findBash();

function bash(args, opts = {}) {
  const r = spawnSync(BASH, args, {
    encoding: "utf8",
    cwd: repo,
    ...opts,
  });
  if (r.error) throw r.error;
  return r;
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

test("cutover env fragment blanks FastLane and Qwen (no llm-qwen9b / :8004)", () => {
  const r = bash([envScript]);
  assert.equal(r.status, 0, r.stderr);
  const out = r.stdout;
  const active = activeLines(out);
  assert.match(out, /^SHINRAI_FASTLANE_URL=$/m);
  assert.match(out, /^SHINRAI_BE_FASTLANE_URL=$/m);
  assert.match(out, /^SHINRAI_QWEN9B_DOC_URL=$/m);
  assert.match(out, /^FACTORY_QWEN9B_VL_URL=$/m);
  assert.match(out, /^FACTORY_QWEN9B_DOC_URL=$/m);
  assert.match(out, /^FACTORY_VISION_BACKEND=gemma$/m);
  assert.match(out, /^FACTORY_WORKER_DEFAULT=gemma$/m);
  assert.doesNotMatch(active, /llm-qwen9b/);
  assert.doesNotMatch(active, /:8004\//);
  assert.doesNotMatch(active, /:8009\//);
  assert.doesNotMatch(out, /^SHINRAI_FASTLANE_URL=.+/m);
  assert.doesNotMatch(out, /^SHINRAI_QWEN9B_DOC_URL=.+/m);
});

test("cutover override blanks optional URLs and defaults vision to gemma", () => {
  const yml = readFileSync(override, "utf8");
  const active = activeLines(yml);
  assert.match(yml, /SHINRAI_FASTLANE_URL:/);
  assert.match(yml, /SHINRAI_QWEN9B_DOC_URL:/);
  assert.match(yml, /FACTORY_QWEN9B_VL_URL:/);
  assert.match(yml, /FACTORY_QWEN9B_DOC_URL:/);
  assert.match(yml, /FACTORY_VISION_BACKEND:.*gemma/);
  assert.doesNotMatch(active, /llm-qwen9b/);
  assert.doesNotMatch(active, /llm-qwopus/);
  assert.doesNotMatch(active, /llm-genius/);
});

test("ws-product-spark-cutover validate passes M1 shape", () => {
  const r = bash([cutoverScript]);
  assert.equal(r.status, 0, r.stderr + r.stdout);
  assert.match(r.stdout, /WS_SPARK_CUTOVER_VALIDATE_OK/);
  assert.match(r.stdout, /M1 Qwen\/FastLane blank/);
});

test("--scrub removes stale FastLane/Qwen keys from env file", () => {
  const dir = mkdtempSync(join(tmpdir(), "m1-cutover-"));
  tmpDirs.push(dir);
  const f = join(dir, "spark-cutover.env");
  writeFileSync(
    f,
    [
      "SHINRAI_SPARK_URL=http://127.0.0.1:8900",
      "SHINRAI_FASTLANE_URL=http://127.0.0.1:8004/v1",
      "SHINRAI_QWEN9B_DOC_URL=http://llm-qwen9b:8080/v1",
      "FACTORY_QWEN9B_VL_URL=http://llm-qwen9b:8080/v1",
      "SHINRAI_GENIUS_URL=http://127.0.0.1:8910/v1",
      "",
    ].join("\n"),
  );
  const r = bash([envScript, "--scrub", f]);
  assert.equal(r.status, 0, r.stderr);
  const body = readFileSync(f, "utf8");
  assert.match(body, /SHINRAI_SPARK_URL=/);
  assert.match(body, /SHINRAI_GENIUS_URL=/);
  assert.doesNotMatch(body, /SHINRAI_FASTLANE_URL=/);
  assert.doesNotMatch(body, /SHINRAI_QWEN9B_DOC_URL=/);
  assert.doesNotMatch(body, /FACTORY_QWEN9B_VL_URL=/);
  assert.doesNotMatch(activeLines(body), /llm-qwen9b/);
  assert.doesNotMatch(activeLines(body), /:8004\//);
});

test("--apply merges hygiene empties into existing env file", () => {
  const dir = mkdtempSync(join(tmpdir(), "m1-apply-"));
  tmpDirs.push(dir);
  const f = join(dir, "spark-cutover.env");
  writeFileSync(f, "SHINRAI_SPARK_URL=http://127.0.0.1:8900\nSHINRAI_FASTLANE_URL=http://host.docker.internal:8004/v1\n");
  const r = bash([envScript, "--apply"], {
    env: { ...process.env, SHINRAI_SPARK_CUTOVER_ENV_FILE: f, HOME: dir },
  });
  assert.equal(r.status, 0, r.stderr);
  const body = readFileSync(f, "utf8");
  assert.doesNotMatch(activeLines(body), /:8004\//);
  assert.match(body, /^SHINRAI_FASTLANE_URL=$/m);
  assert.match(body, /^SHINRAI_QWEN9B_DOC_URL=$/m);
  assert.match(body, /^FACTORY_VISION_BACKEND=gemma$/m);
});

test("BE qwen9bDoc and llm.ts treat empty optional URLs as disabled", () => {
  const qwen = readFileSync(join(repo, "projects/shinrai/BE/src/lib/qwen9bDoc.ts"), "utf8");
  assert.match(qwen, /return u \|\| null/);
  const llm = readFileSync(join(repo, "projects/shinrai/BE/src/lib/llm.ts"), "utf8");
  assert.match(llm, /fastlaneUrl/);
  assert.match(llm, /u && u\.trim\(\) \? trimSlash\(u\) : null/);
});

test("Factory doc_vision_markdown has no hard-coded llm-qwen9b default", () => {
  const py = readFileSync(
    join(repo, "projects/shinrai/factory/vision/doc_vision_markdown.py"),
    "utf8",
  );
  assert.doesNotMatch(activeLines(py), /llm-qwen9b/);
  assert.match(py, /os\.environ\.get\("SHINRAI_QWEN9B_DOC_URL", ""\)/);
});

test("Factory extract_sketch_qwen9b fails soft when URL unset", () => {
  const py = readFileSync(
    join(repo, "projects/shinrai/factory/vision/extract_sketch_qwen9b.py"),
    "utf8",
  );
  assert.match(py, /qwen9b_vision_unavailable/);
  assert.doesNotMatch(activeLines(py), /http:\/\/llm-qwen9b:8080/);
});

test("M6 cutover fragment wires SIL_SPARK_* and keeps strangler opt-in", () => {
  const r = bash([envScript]);
  assert.equal(r.status, 0, r.stderr);
  const out = r.stdout;
  const active = activeLines(out);
  assert.match(out, /^SIL_SPARK_BASE_URL=http:\/\/127\.0\.0\.1:8900$/m);
  assert.match(out, /^SIL_SPARK_TOKEN=.+$/m);
  assert.match(out, /^SIL_PRODUCT_OCR_URL=.+\/v1\/parse$/m);
  assert.doesNotMatch(active, /^SIL_ORCHESTRATOR=1$/m);
  assert.doesNotMatch(active, /:8003\b/);
  assert.doesNotMatch(active, /llm-genius/);
});
