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
  const env = { ...process.env, ...(opts.env || {}) };
  if (!env.SHINRAI_SPARK_TOKEN) env.SHINRAI_SPARK_TOKEN = "hygiene-test-token";
  const r = spawnSync(BASH, args, {
    encoding: "utf8",
    cwd: repo,
    ...opts,
    env,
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
  assert.match(out, /^FACTORY_QWEN9B_VL_URL=http:\/\/127\.0\.0\.1:8083\/v1$/m);
  assert.match(out, /^FACTORY_QWEN9B_DOC_URL=$/m);
  assert.match(out, /^FACTORY_VISION_BACKEND=qwen9b$/m);
  assert.match(out, /^FACTORY_WORKER_DEFAULT=qwen9b$/m);
  assert.match(out, /^FACTORY_GENIUS_URL=http:\/\/127\.0\.0\.1:8083\/v1$/m);
  assert.match(out, /^SHINRAI_GENIUS_URL=http:\/\/127\.0\.0\.1:8910\/v1$/m);
  assert.match(out, /^SHINRAI_ALLOWED_PRODUCTS=/m);
  assert.doesNotMatch(active, /llm-qwen9b/);
  assert.doesNotMatch(active, /:8004\//);
  assert.doesNotMatch(active, /:8009\//);
  assert.doesNotMatch(out, /^SHINRAI_FASTLANE_URL=.+/m);
  assert.doesNotMatch(out, /^SHINRAI_QWEN9B_DOC_URL=.+/m);
});

test("cutover override defaults Factory vision to Qwen :8083", () => {
  const yml = readFileSync(override, "utf8");
  const active = activeLines(yml);
  assert.match(yml, /SHINRAI_FASTLANE_URL:/);
  assert.match(yml, /SHINRAI_QWEN9B_DOC_URL:/);
  assert.match(yml, /FACTORY_QWEN9B_VL_URL:/);
  assert.match(yml, /FACTORY_QWEN9B_DOC_URL:/);
  assert.match(yml, /FACTORY_VISION_BACKEND:.*qwen9b/);
  assert.match(active, /8083/);
  assert.doesNotMatch(active, /llm-qwen9b/);
  assert.doesNotMatch(active, /llm-qwopus/);
  assert.doesNotMatch(active, /llm-genius/);
});

test("sketch VL lane is Spark-plane :8083 everywhere — never the :8009 sidecar", () => {
  // Two planes serve the SAME model (qwen35-9b-vision) on different ports:
  //   :8083 Spark-managed resident (alias factory-vlm)
  //   :8009 WS-standalone llama-server (ops/ws-qwen9b-vision.sh, QWEN9B_PORT)
  // ws-product-spark-cutover.sh draws the line: it BLANKS the two DOC lanes
  // behind SHINRAI_CUTOVER_ENABLE_QWEN but PINS FACTORY_QWEN9B_VL_URL to :8083
  // unconditionally, alongside GENIUS/QA/DESIGNER/CONDUCTOR. .env.example used
  // to list the VL lane under the :8009 sidecar block, so an operator following
  // it split one role across two servers. Pin the rule, not the prose.
  const cutover = readFileSync(cutoverScript, "utf8");
  assert.match(
    cutover,
    /export FACTORY_QWEN9B_VL_URL="\$\{FACTORY_QWEN9B_VL_URL:-http:\/\/host\.docker\.internal:8083\/v1\}"/,
    "cutover must pin the VL lane to :8083",
  );

  // Every FACTORY_QWEN9B_VL_URL default/example in the tree is :8083.
  for (const rel of [
    "deploy/product/.env.example",
    "deploy/product/docker-compose.yml",
    "deploy/product/docker-compose.spark-cutover.yml",
    "deploy/product/docker-compose.factory-cad.yml",
  ]) {
    const text = readFileSync(join(repo, rel), "utf8");
    for (const line of text.split(/\r?\n/)) {
      if (!line.includes("FACTORY_QWEN9B_VL_URL")) continue;
      if (!/\d{4}/.test(line)) continue; // a bare passthrough carries no port
      assert.ok(
        line.includes("8083"),
        `${rel}: FACTORY_QWEN9B_VL_URL must name :8083, got ${line.trim()}`,
      );
      assert.ok(
        !line.includes("8009"),
        `${rel}: FACTORY_QWEN9B_VL_URL must not name the :8009 sidecar, got ${line.trim()}`,
      );
    }
  }
});

test("core-be vision URLs use host.docker.internal, never container loopback", () => {
  // core-be is containerised: 127.0.0.1 there is the CONTAINER's loopback, not
  // the host's engine. This is the documented fast-lane gotcha, and an example
  // that carries it will be copied.
  const envEx = readFileSync(join(repo, "deploy/product/.env.example"), "utf8");
  for (const line of envEx.split(/\r?\n/)) {
    if (!/_(VISION|VL|DOC)_URL=/.test(line)) continue;
    assert.ok(
      !line.includes("127.0.0.1"),
      `core-be reads this — use host.docker.internal: ${line.trim()}`,
    );
  }
});

test("env a BE module reads actually reaches the core-be container", () => {
    // core-be gets an ENUMERATED environment (the auth-boundary allowlist), so a
    // variable documented in .env.example but absent from compose is set by the
    // operator and never seen by the code. That failure is SILENT: the feature
    // simply stays off. Caught exactly this way on the §3.2 vision lane, whose
    // cohort gate would then have measured the baseline twice while appearing to
    // test the reader.
    const compose = readFileSync(join(repo, 'deploy/product/docker-compose.yml'), 'utf8');
    const modules = [
        'projects/shinrai/BE/src/lib/educationVision.ts',
        'projects/shinrai/BE/src/lib/qwen9bDoc.ts',
        'projects/shinrai/BE/src/lib/pixelragDoc.ts',
    ];
    for (const rel of modules) {
        const src = readFileSync(join(repo, rel), 'utf8');
        const names = new Set();
        const re = /process\.env\.([A-Z0-9_]+)/g;
        let m;
        while ((m = re.exec(src)) !== null) names.add(m[1]);
        for (const name of names) {
            // Spark/genius credentials are supplied by other blocks; only the
            // module's OWN feature switches are this test's business.
            if (!name.startsWith('SHINRAI_EDUCATION_VISION') && !name.startsWith('SHINRAI_QWEN9B')) continue;
            assert.ok(
                compose.includes(`${name}:`),
                `${rel} reads ${name}, but compose never passes it to core-be — the setting would be silently ignored`,
            );
        }
    }
});

test("ws-product-spark-cutover validate passes M1 shape", () => {
  const r = bash([cutoverScript]);
  assert.equal(r.status, 0, r.stderr + r.stdout);
  assert.match(r.stdout, /WS_SPARK_CUTOVER_VALIDATE_OK/);
  assert.match(r.stdout, /Factory Qwen :8083/);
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
  assert.match(body, /^FACTORY_VISION_BACKEND=qwen9b$/m);
  assert.match(body, /^SHINRAI_LOCAL_FIRST=1$/m);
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

test("cutover fragment emits SHINRAI_ALLOWED_PRODUCTS from pack overlay.env", () => {
  const dir = mkdtempSync(join(tmpdir(), "sku-overlay-"));
  tmpDirs.push(dir);
  const overlay = join(dir, "overlay.env");
  writeFileSync(overlay, "SHINRAI_ALLOWED_PRODUCTS=education\n");
  const r = bash([envScript], {
    env: { ...process.env, SHINRAI_PACK_OVERLAY: overlay },
  });
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /^SHINRAI_ALLOWED_PRODUCTS=education$/m);
});

test("cutover overlay.env with a second key is refused", () => {
  const dir = mkdtempSync(join(tmpdir(), "sku-overlay-bad-"));
  tmpDirs.push(dir);
  const overlay = join(dir, "overlay.env");
  writeFileSync(overlay, "SHINRAI_ALLOWED_PRODUCTS=corporate\nSHINRAI_MOAT_SECRET=nope\n");
  const r = bash([envScript], {
    env: { ...process.env, SHINRAI_PACK_OVERLAY: overlay },
  });
  assert.notEqual(r.status, 0);
  assert.match(r.stderr, /extra key/);
});

test("--apply upserts pack overlay into spark-cutover.env", () => {
  const dir = mkdtempSync(join(tmpdir(), "sku-apply-"));
  tmpDirs.push(dir);
  const overlay = join(dir, "overlay.env");
  const envFile = join(dir, "spark-cutover.env");
  writeFileSync(overlay, "SHINRAI_ALLOWED_PRODUCTS=corporate\n");
  writeFileSync(envFile, "SHINRAI_SPARK_URL=http://127.0.0.1:8900\n");
  const r = bash([envScript, "--apply"], {
    env: {
      ...process.env,
      SHINRAI_PACK_OVERLAY: overlay,
      SHINRAI_SPARK_CUTOVER_ENV_FILE: envFile,
      HOME: dir,
    },
  });
  assert.equal(r.status, 0, r.stderr);
  const body = readFileSync(envFile, "utf8");
  assert.match(body, /^SHINRAI_ALLOWED_PRODUCTS=corporate$/m);
  assert.match(body, /^SHINRAI_SPARK_URL=/m);
});

test("spark-cutover override passes SHINRAI_ALLOWED_PRODUCTS into core-be", () => {
  const yml = readFileSync(override, "utf8");
  assert.match(yml, /SHINRAI_ALLOWED_PRODUCTS:/);
});

test("base product compose defaults to Spark/H200 not Product WS GPU", () => {
  const yml = readFileSync(join(repo, "deploy/product/docker-compose.yml"), "utf8");
  const active = activeLines(yml);
  assert.match(active, /host\.docker\.internal:8910/);
  assert.match(active, /host\.docker\.internal:8900/);
  assert.match(active, /SHINRAI_EMBED_BACKEND: spark/);
  assert.doesNotMatch(active, /:8003\b/);
  assert.doesNotMatch(active, /:8004\b/);
  assert.doesNotMatch(active, /llm-genius/);
  assert.doesNotMatch(active, /llm-qwopus/);
  assert.doesNotMatch(active, /llm-embed/);
  assert.doesNotMatch(active, /llm-qwen9b/);
});

test("product .env.example live values are Spark :8910 not WS :8003", () => {
  const envEx = readFileSync(join(repo, "deploy/product/.env.example"), "utf8");
  const active = activeLines(envEx);
  assert.match(active, /host\.docker\.internal:8910/);
  assert.doesNotMatch(active, /:8003\b/);
  assert.doesNotMatch(active, /:8004\b/);
  assert.doesNotMatch(active, /llm-genius/);
});

test("cutover --down stops Spark-cutover stack and does not recreate llm-stack", () => {
  const sh = readFileSync(cutoverScript, "utf8");
  assert.match(sh, /SPARK_CUTOVER_STOPPED/);
  assert.doesNotMatch(sh, /WS_SPARK_CUTOVER_ROLLBACK/);
  assert.doesNotMatch(sh, /rollback to llm-stack/);
  assert.doesNotMatch(sh, /recreate without override/);
});

test("laptop hermes can start the education runtime on :8802", () => {
  const sh = readFileSync(join(repo, "ops/laptop-hermes-cutover-up.sh"), "utf8");
  assert.match(sh, /--product=education/);
  assert.match(sh, /RUNTIME_PORT_EDUCATION:-8802/);
  assert.match(sh, /bash "\$MK" "\$HOME_ABS" "\$PRODUCT"/);
  assert.match(sh, /5<<<"\$\{EXISTING_SERVICE\}"/);
  assert.doesNotMatch(sh, /bash "\$MK" "\$HOME_ABS" corporate /);
  assert.doesNotMatch(sh, /4<<<"" 5<<<""/);
});

test("laptop cutover starts Hermes via laptop-hermes and applies spark-cutover.env", () => {
  const sh = readFileSync(join(repo, "ops/h200-laptop-cutover-up.sh"), "utf8");
  assert.match(sh, /laptop-hermes-cutover-up\.sh/);
  assert.match(sh, /h200-spark-product-cutover-env\.sh["']? --apply/);
  assert.match(sh, /SHINRAI_LOCAL_FIRST=1/);
  assert.doesNotMatch(sh, /bash ops\/ws-runtime-resync\.sh/);
});

test("cutover fragment enables laptop local-first storage", () => {
  const r = bash([envScript]);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /^SHINRAI_LOCAL_FIRST=1$/m);
  assert.match(r.stdout, /^SHINRAI_DATA_ROOT=.+\/\.shinrai\/workspaces$/m);
});
