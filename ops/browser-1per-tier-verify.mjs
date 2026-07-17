import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

const BASE = process.env.SHINRAI_BASE_URL || "https://shinrai.shristyverse.com";
const EMAIL = process.env.SHINRAI_DEMO_EMAIL || "user@shinrai.shristyverse.com";
const PASSWORD = process.env.SHINRAI_DEMO_PASSWORD || "password123";
const DATA_ROOT =
  process.env.SHINRAI_AI_TEST_DATA ||
  "/Users/shivashish/Documents/shristyverse/projects/Shinrai-Factory/AIテストデータ";
const JOB_TIMEOUT_MS = Number(process.env.FACTORY_BROWSER_JOB_TIMEOUT_MS || "1860000");
const OUT_DIR = process.env.FACTORY_BROWSER_REPORT_DIR;

const DOCS = [
  { tier: "easy", ja: "簡単", file: "054-260625-7320-MH-CAD-054_株式会社エーケーアイメタル_58510001_0001.pdf" },
  { tier: "standard", ja: "普通", file: "023-260625-3835-NAM-CAD-製作依頼(注番2253-001).pdf" },
  { tier: "complex", ja: "複雑", file: "008-260702-3095-SK-MH-CAD-008_有限会社 秋山特殊鋼_66140001_0001.pdf" },
];

function mapStatus(status) {
  if (status === "ready") return "ready";
  if (status === "needs_clarify") return "needs_clarify";
  if (status === "failed") return "failed";
  return status || "unknown";
}

async function loginFactory(page) {
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.getByRole("textbox", { name: /email|メール/i }).fill(EMAIL);
  await page.getByRole("textbox", { name: /password|パスワード/i }).fill(PASSWORD);
  await page.getByRole("button", { name: /factory|ファクトリー|工場/i }).click();
  await page.getByRole("button", { name: /sign in|ログイン|サインイン|continue|続行/i }).click();
  await page.waitForURL(/\/factory\//, { timeout: 90_000 });
  await page.goto(`${BASE}/factory/sketch`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector('input[type="file"]', { state: "attached", timeout: 30_000 });
}

async function waitTerminal(page) {
  return page.evaluate((timeoutMs) => {
    return new Promise((resolve, reject) => {
      const finish = (value) => {
        clearTimeout(timer);
        clearInterval(poll);
        window.removeEventListener("shinrai:sketch-pipeline-end", onEnd);
        resolve(value);
      };
      const mapStatus = (status) => {
        if (status === "ready") return "ready";
        if (status === "needs_clarify") return "needs_clarify";
        if (status === "failed") return "failed";
        return status || "unknown";
      };
      const onEnd = (event) => {
        const snap = event?.detail;
        if (!snap || snap.active) return;
        finish(mapStatus(snap.status));
      };
      const poll = setInterval(() => {
        const pill = document.querySelector(
          ".factory-status-pill-ready, .factory-status-pill-clarify, .factory-status-pill-failed",
        );
        if (!pill) return;
        const cls = pill.className;
        if (cls.includes("ready")) finish("ready");
        else if (cls.includes("clarify")) finish("needs_clarify");
        else if (cls.includes("failed")) finish("failed");
      }, 1500);
      const timer = setTimeout(() => {
        clearInterval(poll);
        window.removeEventListener("shinrai:sketch-pipeline-end", onEnd);
        reject(new Error(`Job timeout after ${timeoutMs}ms`));
      }, timeoutMs);
      window.addEventListener("shinrai:sketch-pipeline-end", onEnd);
    });
  }, JOB_TIMEOUT_MS);
}

async function runOne(page, doc, shotDir) {
  const abs = path.join(DATA_ROOT, doc.ja, doc.file);
  const t0 = Date.now();
  const fileInput = page.locator('input[type="file"]').first();
  await fileInput.setInputFiles(abs);
  let status = "timeout";
  let error = "";
  try {
    await page.waitForFunction(
      () =>
        Boolean(
          document.querySelector(".factory-status-pill-busy") ||
            document.querySelector(".sketch-pipeline-dock") ||
            document.querySelector(".factory-sketch-bar-meta-name"),
        ),
      { timeout: 120_000 },
    );
    status = await waitTerminal(page);
    await page.waitForFunction(() => !document.querySelector(".factory-status-pill-busy"), {
      timeout: 30_000,
    }).catch(() => {});
  } catch (err) {
    error = err instanceof Error ? err.message : String(err);
    status = "timeout";
  }
  const elapsed_s = Math.round((Date.now() - t0) / 1000);
  const safe = doc.file.replace(/[^\w.-]+/g, "_").slice(0, 80);
  const shotPath = path.join(shotDir, `${doc.tier}-${safe}-${status}.png`);
  await page.screenshot({ path: shotPath, fullPage: true });
  const dockText = await page.locator(".sketch-pipeline-dock-subtitle").textContent().catch(() => "");
  const pillText = await page.locator(".factory-status-pill").first().textContent().catch(() => "");
  const has3d = (await page.locator("canvas").count().catch(() => 0)) > 0;
  const hasStep = await page.getByRole("button", { name: /STEP/i }).isVisible().catch(() => false);
  return {
    tier: doc.tier,
    filename: doc.file,
    status: mapStatus(status),
    elapsed_s,
    dockText: (dockText || "").trim(),
    pillText: (pillText || "").trim(),
    has3d,
    hasStep,
    screenshot: shotPath,
    error: error || undefined,
  };
}

async function main() {
  await mkdir(OUT_DIR, { recursive: true });
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const results = [];
  console.log(`[1per] login → ${BASE}/factory/sketch`);
  await loginFactory(page);
  for (const doc of DOCS) {
    const shotDir = path.join(OUT_DIR, doc.tier);
    await mkdir(shotDir, { recursive: true });
    console.log(`\n[1per] === ${doc.tier}: ${doc.file} ===`);
    let row;
    try {
      row = await runOne(page, doc, shotDir);
    } catch (err) {
      row = {
        tier: doc.tier,
        filename: doc.file,
        status: "error",
        elapsed_s: 0,
        dockText: "",
        pillText: "",
        has3d: false,
        hasStep: false,
        screenshot: "",
        error: err instanceof Error ? err.message : String(err),
      };
    }
    results.push(row);
    console.log(`  → ${row.status} ${row.elapsed_s}s 3d=${row.has3d} step=${row.hasStep} ${row.pillText || row.dockText}`);
    if (row.error) console.log(`  ! ${row.error}`);
    await writeFile(path.join(OUT_DIR, "report.json"), JSON.stringify({ at: new Date().toISOString(), results }, null, 2));
    await page.goto(`${BASE}/factory/sketch`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector('input[type="file"]', { state: "attached", timeout: 30_000 });
  }
  console.log("\n[1per] SUMMARY");
  for (const r of results) console.log(`  ${r.tier}: ${r.status} (${r.elapsed_s}s) 3d=${r.has3d}`);
  await browser.close();
}
main().catch((e) => {
  console.error(e);
  process.exit(1);
});
