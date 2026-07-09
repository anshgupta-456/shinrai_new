#!/usr/bin/env node
/**
 * Browser verify — 10 PDFs × each AIテスト tier on live Factory /sketch.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Usage:
 *   node ops/browser-factory-tier-verify.mjs
 *   node ops/browser-factory-tier-verify.mjs --tier easy --limit 3
 *   HEADLESS=0 node ops/browser-factory-tier-verify.mjs --tier complex
 */
import { chromium } from "playwright";
import { mkdir, writeFile, readFile } from "node:fs/promises";
import path from "node:path";

const BASE = process.env.SHINRAI_BASE_URL || "https://shinrai.shristyverse.com";
const EMAIL = process.env.SHINRAI_DEMO_EMAIL || "user@shinrai.shristyverse.com";
const PASSWORD = process.env.SHINRAI_DEMO_PASSWORD || "password123";
const DATA_ROOT =
    process.env.SHINRAI_AI_TEST_DATA ||
    "/Users/shivashish/Documents/shristyverse/projects/Shinrai-Factory/AIテストデータ";
const JOB_TIMEOUT_MS = Number(process.env.FACTORY_BROWSER_JOB_TIMEOUT_MS || "1860000");
const OUT_DIR =
    process.env.FACTORY_BROWSER_REPORT_DIR ||
    path.join(process.cwd(), "salvage", `factory-browser-tier-${new Date().toISOString().slice(0, 10)}`);

const TIERS = [
    { ja: "簡単", en: "easy" },
    { ja: "普通", en: "standard" },
    { ja: "複雑", en: "complex" },
];

function parseArgs() {
    const args = process.argv.slice(2);
    let tierFilter = "";
    let limit = 10;
    for (let i = 0; i < args.length; i += 1) {
        if (args[i] === "--tier" && args[i + 1]) tierFilter = args[++i];
        if (args[i] === "--limit" && args[i + 1]) limit = Number(args[++i]);
    }
    return { tierFilter, limit };
}

async function listPdfs(tierJa, limit) {
    const { readdir } = await import("node:fs/promises");
    const dir = path.join(DATA_ROOT, tierJa);
    const files = (await readdir(dir)).filter((f) => f.toLowerCase().endsWith(".pdf")).sort();
    return files.slice(0, limit).map((f) => ({ name: f, abs: path.join(dir, f) }));
}

async function loginFactory(page) {
    await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
    await page.getByRole("textbox", { name: /email|メール/i }).fill(EMAIL);
    await page.getByRole("textbox", { name: /password|パスワード/i }).fill(PASSWORD);
    await page.getByRole("button", { name: /factory|ファクトリー|工場/i }).click();
    await page.getByRole("button", { name: /sign in|ログイン|サインイン/i }).click();
    await page.waitForURL(/\/factory\//, { timeout: 60_000 });
    await page.goto(`${BASE}/factory/sketch`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector('input[type="file"]', { state: "attached", timeout: 30_000 });
}

function mapPipelineStatus(status) {
    if (status === "ready") return "ready";
    if (status === "needs_clarify") return "needs_clarify";
    if (status === "failed") return "failed";
    return status || "unknown";
}

async function waitPipelineStart(page) {
    await page.waitForFunction(
        () => {
            const busy = document.querySelector(".factory-status-pill-busy");
            const dock = document.querySelector(".sketch-pipeline-dock");
            const name = document.querySelector(".factory-sketch-bar-meta-name");
            return Boolean(busy || dock || name);
        },
        { timeout: 120_000 },
    );
}

/** Wait for sketch pipeline end event or terminal status pill (pill lags busy=false). */
async function waitTerminal(page) {
    const statusFromEvent = page.evaluate(
        (timeoutMs) =>
            new Promise((resolve, reject) => {
                const finish = (value) => {
                    clearTimeout(timer);
                    clearInterval(poll);
                    window.removeEventListener("shinrai:sketch-pipeline-end", onEnd);
                    resolve(value);
                };
                const onEnd = (event) => {
                    const snap = event?.detail;
                    if (!snap || snap.active) return;
                    finish(mapStatus(snap.status));
                };
                const mapStatus = (status) => {
                    if (status === "ready") return "ready";
                    if (status === "needs_clarify") return "needs_clarify";
                    if (status === "failed") return "failed";
                    return status || "unknown";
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
            }),
        JOB_TIMEOUT_MS,
    );
    return mapPipelineStatus(await statusFromEvent);
}

async function runOne(page, pdf, tierEn, shotDir) {
    const t0 = Date.now();
    const fileInput = page.locator('input[type="file"]').first();
    await fileInput.setInputFiles(pdf.abs);
    let status = "timeout";
    let error = "";
    try {
        await waitPipelineStart(page);
        status = await waitTerminal(page);
        await page.waitForFunction(
            () => !document.querySelector(".factory-status-pill-busy"),
            { timeout: 30_000 },
        );
    } catch (err) {
        error = err instanceof Error ? err.message : String(err);
        status = "timeout";
    }
    const elapsed_s = Math.round((Date.now() - t0) / 1000);
    const safe = pdf.name.replace(/[^\w.-]+/g, "_").slice(0, 80);
    const shotPath = path.join(shotDir, `${tierEn}-${safe}-${status}.png`);
    await page.screenshot({ path: shotPath, fullPage: true });
    const dockText = await page.locator(".sketch-pipeline-dock-subtitle").textContent().catch(() => "");
    const docLane = await page.locator(".sketch-pipeline-dock-doclane").textContent().catch(() => "");
    const readinessText = await page
        .locator(".factory-status-pill-ready, .factory-status-pill-clarify, .factory-status-pill-failed")
        .first()
        .textContent()
        .catch(() => "");
    const pillClass = await page
        .locator(".factory-status-pill-ready, .factory-status-pill-clarify, .factory-status-pill-failed")
        .first()
        .getAttribute("class")
        .catch(() => "");
    if (pillClass?.includes("clarify")) status = "needs_clarify";
    else if (pillClass?.includes("ready")) status = "ready";
    else if (pillClass?.includes("failed")) status = "failed";
    const has3d = await page.locator(".factory-cad-canvas-host").count().then((n) => n > 0).catch(() => false);
    const isDraftPreview = await page.locator(".factory-cad-badge").count().then((n) => n > 0).catch(() => false);
    const warnings = await page
        .locator(".factory-clarify-notes li, .factory-sketch-bar-clarify li")
        .allTextContents()
        .catch(() => []);
    const partSelection = await page
        .locator('[aria-label="Part selection"], [aria-label="部品選択"]')
        .count()
        .then((n) => n > 0)
        .catch(() => false);
    const exportLabels = await page
        .locator(".factory-viewport-export-actions button")
        .allTextContents()
        .catch(() => []);
    const hasStep = exportLabels.some((label) => /step/i.test(label));
    const hasDxf = exportLabels.some((label) => /dxf/i.test(label));
    const uiTruthOk =
        status === "ready"
            ? has3d && !isDraftPreview && hasStep && hasDxf
            : exportLabels.length === 0 && (!partSelection || status === "needs_clarify");
    return {
        tier: tierEn,
        filename: pdf.name,
        status,
        elapsed_s,
        dockText: (dockText || "").trim(),
        docLane: (docLane || "").trim(),
        has3d,
        isDraftPreview,
        readinessText: (readinessText || "").trim(),
        warnings,
        partSelection,
        exports: exportLabels.map((label) => label.trim()),
        uiTruthOk,
        screenshot: shotPath,
        error: error || undefined,
    };
}

async function main() {
    const { tierFilter, limit } = parseArgs();
    await mkdir(OUT_DIR, { recursive: true });
    const headless = process.env.HEADLESS !== "0";
    const browser = await chromium.launch({ headless });
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const results = [];

    const reportPath = path.join(OUT_DIR, "browser_tier_report.json");
    try {
        const prior = JSON.parse(await readFile(reportPath, "utf8"));
        if (Array.isArray(prior.results)) {
            const seen = new Set();
            for (const row of prior.results) {
                const key = `${row.tier}::${row.filename}`;
                if (!seen.has(key)) {
                    seen.add(key);
                    results.push(row);
                }
            }
        }
    } catch {
        /* fresh report */
    }
    const writeReport = async () => {
        const summary = {};
        for (const tier of ["easy", "standard", "complex"]) {
            const rows = results.filter((r) => r.tier === tier);
            if (!rows.length) continue;
            summary[tier] = {
                total: rows.length,
                ready: rows.filter((r) => r.status === "ready").length,
                needs_clarify: rows.filter((r) => r.status === "needs_clarify").length,
                failed: rows.filter((r) => r.status === "failed").length,
                timeout: rows.filter((r) => r.status === "timeout").length,
                ui_truth_failures: rows.filter((r) => !r.uiTruthOk).length,
            };
        }
        const report = {
            base: BASE,
            at: new Date().toISOString(),
            data_root: DATA_ROOT,
            job_timeout_ms: JOB_TIMEOUT_MS,
            summary,
            results,
        };
        await writeFile(reportPath, JSON.stringify(report, null, 2));
        return { summary, reportPath };
    };

    console.log(`[browser-tier] login → ${BASE}/factory/sketch`);
    await loginFactory(page);

    for (const { ja, en } of TIERS) {
        if (tierFilter && tierFilter !== en) continue;
        const pdfs = await listPdfs(ja, limit);
        const shotDir = path.join(OUT_DIR, en);
        await mkdir(shotDir, { recursive: true });
        console.log(`\n[browser-tier] === ${ja} (${en}) — ${pdfs.length} docs ===`);
        for (let i = 0; i < pdfs.length; i += 1) {
            const pdf = pdfs[i];
            if (results.some((r) => r.tier === en && r.filename === pdf.name)) {
                console.log(`[browser-tier] (${i + 1}/${pdfs.length}) ${pdf.name} — skip (already done)`);
                continue;
            }
            console.log(`[browser-tier] (${i + 1}/${pdfs.length}) ${pdf.name} …`);
            let row;
            try {
                row = await runOne(page, pdf, en, shotDir);
            } catch (err) {
                row = {
                    tier: en,
                    filename: pdf.name,
                    status: "error",
                    elapsed_s: 0,
                    dockText: "",
                    docLane: "",
                    has3d: false,
                    screenshot: "",
                    error: err instanceof Error ? err.message : String(err),
                };
            }
            results.push(row);
            console.log(`  → ${row.status} ${row.elapsed_s}s 3d=${row.has3d} ${row.docLane || ""}`);
            if (row.error) console.log(`  ! ${row.error}`);
            await writeReport();
            await page.goto(`${BASE}/factory/sketch`, { waitUntil: "domcontentloaded" });
            await page.waitForSelector('input[type="file"]', { state: "attached", timeout: 30_000 });
        }
    }

    const { summary, reportPath: finalPath } = await writeReport();
    console.log("\n[browser-tier] SUMMARY");
    for (const [tier, s] of Object.entries(summary)) {
        console.log(
            `  ${tier}: ready ${s.ready}/${s.total} clarify ${s.needs_clarify} fail ${s.failed} timeout ${s.timeout}`,
        );
    }
    console.log(`[browser-tier] report: ${finalPath}`);
    if (results.some((row) => !row.uiTruthOk)) {
        throw new Error("Factory browser truth gate failed");
    }
    await browser.close();
}

main().catch((err) => {
    console.error(err);
    process.exit(1);
});
