/**
 * M6 SIL cutover wiring prove — Era B laptop SIL topology honesty.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Programme M6: env + matrix + recipes (no new DAGs, no Spark redesign).
 * SIL generate stays Spark-native :8900 — never Genius OpenAI :8910 / :8003.
 *
 *   npx --yes tsx ops/laptop-sil-m6-prove.ts
 */
import { spawnSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const BE = join(ROOT, "projects", "shinrai", "BE");
const RECIPE_DIR = join(ROOT, "projects", "shinrai", "intelligence", "sil", "recipes", "catalog");
const ENV_SCRIPT = join(ROOT, "ops", "h200-spark-product-cutover-env.sh");
const STRANGLER = join(BE, "src", "lib", "silStrangler.ts");

type Probe = { name: string; ok: boolean; required: boolean; detail: string };

function findBash(): string {
  if (process.env.BASH_PATH && existsSync(process.env.BASH_PATH)) return process.env.BASH_PATH;
  for (const c of [
    "D:\\Program Files\\Git\\bin\\bash.exe",
    "C:\\Program Files\\Git\\bin\\bash.exe",
    "/bin/bash",
    "/usr/bin/bash",
  ]) {
    if (existsSync(c)) return c;
  }
  return "bash";
}

async function probeUrl(url: string): Promise<{ ok: boolean; detail: string }> {
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(4000) });
    return { ok: r.ok || r.status === 404 || r.status === 401, detail: `${url} → ${r.status}` };
  } catch (err) {
    return { ok: false, detail: `${url} → ${String(err).slice(0, 120)}` };
  }
}

function activeLines(text: string): string {
  return text
    .split(/\r?\n/)
    .filter((line) => {
      const t = line.trim();
      return t && !t.startsWith("#");
    })
    .join("\n");
}

function runBeUnit(rel: string): { ok: boolean; detail: string } {
  const r = spawnSync(
    process.execPath,
    ["--experimental-strip-types", "--test", rel],
    { cwd: BE, encoding: "utf8", env: { ...process.env } },
  );
  const out = `${r.stdout || ""}${r.stderr || ""}`;
  const last = out.trim().split("\n").filter(Boolean).slice(-2).join(" | ");
  return { ok: r.status === 0, detail: last.slice(0, 180) || `exit=${r.status}` };
}

async function main() {
  const probes: Probe[] = [];
  let hardFail = 0;
  const push = (name: string, ok: boolean, required: boolean, detail: string) => {
    probes.push({ name, ok, required, detail });
    console.log(`${ok ? "OK" : required ? "FAIL" : "DEGRADED"} ${name} — ${detail}`);
    if (!ok && required) hardFail += 1;
  };

  // ── Cutover fragment (required) ─────────────────────────────────────
  const bash = findBash();
  const frag = spawnSync(bash, [ENV_SCRIPT], { encoding: "utf8", cwd: ROOT });
  push("cutover-env-exit", frag.status === 0, true, frag.status === 0 ? "fragment ok" : (frag.stderr || "").slice(0, 120));
  const out = frag.stdout || "";
  const active = activeLines(out);

  push(
    "sil-spark-base-url",
    /^SIL_SPARK_BASE_URL=http:\/\/127\.0\.0\.1:8900$/m.test(out) ||
      /^SIL_SPARK_BASE_URL=http:\/\/[^/\s]+:8900$/m.test(out),
    true,
    (out.match(/^SIL_SPARK_BASE_URL=.*$/m) || ["missing"])[0],
  );
  push("sil-spark-token-present", /^SIL_SPARK_TOKEN=.+$/m.test(out), true, "SIL_SPARK_TOKEN mirrors cutover token");
  push("sil-product-ocr", /^SIL_PRODUCT_OCR_URL=.+\/v1\/parse$/m.test(out), true, "product OCR path (≠ Spark /v1/ocr)");
  push(
    "sil-orchestrator-default-off",
    !/^SIL_ORCHESTRATOR=1$/m.test(active),
    true,
    "SIL_ORCHESTRATOR must stay opt-in (not default=1)",
  );
  push("no-era-a-genius-port", !/:8003\b/.test(active), true, "no active :8003 in cutover fragment");
  push("no-llm-genius-dns", !/llm-genius/.test(active), true, "no llm-genius DNS in active fragment");

  // ── Matrix honesty ──────────────────────────────────────────────────
  const strangler = readFileSync(STRANGLER, "utf8");
  push(
    "tool-loop-matrix-sil",
    /"agent\.tool_loop_v1":\s*"sil"/.test(strangler),
    true,
    'SIL_CUTOVER_MATRIX["agent.tool_loop_v1"] === "sil"',
  );

  // ── Recipes: aliases only (no host:port) ────────────────────────────
  let recipeHostLeak = false;
  for (const name of readdirSync(RECIPE_DIR).filter((f) => f.endsWith(".yaml"))) {
    const body = readFileSync(join(RECIPE_DIR, name), "utf8");
    if (/https?:\/\/|:\d{4,5}\b/.test(body)) {
      recipeHostLeak = true;
      push(`recipe-no-host:${name}`, false, true, "host:port found in recipe YAML");
    }
  }
  if (!recipeHostLeak) {
    push("recipes-alias-only", true, true, `${RECIPE_DIR} — no http(s) / :port literals`);
  }

  // ── Hermetic BE units ───────────────────────────────────────────────
  for (const unit of ["tests/unit/silStrangler.test.mts", "tests/unit/silClient.test.mts"]) {
    const r = runBeUnit(unit);
    push(unit.replace("tests/unit/", ""), r.ok, true, r.detail);
  }

  // ── Soft live probes ────────────────────────────────────────────────
  const silBase = (process.env.SIL_BASE_URL || "http://127.0.0.1:8700").replace(/\/+$/, "");
  const spark = (process.env.SIL_SPARK_BASE_URL || process.env.SHINRAI_SPARK_URL || "http://127.0.0.1:8900").replace(
    /\/+$/,
    "",
  );
  const ocr = (process.env.SIL_PRODUCT_OCR_URL || "http://127.0.0.1:9010/v1/parse").replace(/\/v1\/parse\/?$/, "");
  for (const [name, url] of [
    ["sil-health", `${silBase}/health`],
    ["spark-health", `${spark}/health`],
    ["ocr-health", `${ocr}/health`],
  ] as const) {
    const p = await probeUrl(url);
    push(name, p.ok, false, p.detail);
  }

  console.log("");
  if (hardFail) {
    console.error(`LAPTOP_SIL_M6_PROVE_FAIL hard=${hardFail}`);
    process.exit(1);
  }
  console.log("LAPTOP_SIL_M6_PROVE_OK");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
