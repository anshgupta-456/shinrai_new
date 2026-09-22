/**
 * Programme C — Factory Intelligence HTTP smoke.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-fi-http-"));
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
process.env.SHINRAI_FACTORY_INTELLIGENCE = "1";
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = join(dir, "data");
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;
delete process.env.SIL_BASE_URL;
delete process.env.SIL_INTEL_TOKEN;

let failed = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failed += 1;
        console.error(`  ✗ ${name}`);
        console.error(err);
    }
}

// Mint PRODUCT-SCOPED OPS tokens only: `{ sub: <tenant>, scope: "shinrai:ops:<product>" }`.
// requireAuth (middleware/auth.ts) accepts exactly two shapes — a version-bound
// password token checked against a real user row + membership, or this one. The
// historical `{ sub, tid, prd }` shape is DENIED, and mintAuthToken refuses to
// issue it. With an ops token the ns tenant is the `sub`, so `sub` is the tenant.
function mint(claims) {
    return jwt.sign(claims, process.env.SUPABASE_JWT_SECRET, {
        algorithm: "HS256",
        expiresIn: "1h",
    });
}

async function req(base, method, path, token, product, body) {
    const res = await fetch(`${base}${path}`, {
        method,
        headers: {
            Authorization: `Bearer ${token}`,
            "x-shinrai-product": product,
            Accept: "application/json",
            ...(body ? { "Content-Type": "application/json" } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
    });
    const text = await res.text();
    let json = null;
    try {
        json = text ? JSON.parse(text) : null;
    } catch {
        json = { raw: text };
    }
    return { status: res.status, body: json };
}

console.log("factory-intelligence-programme-c.smoke");

const { createFactoryCase, patchFactoryCase } = await import("../src/lib/factoryCases.ts");
const { upsertJobSnapshot, _resetFactoryRuntimeBridgeForTests } = await import(
    "../src/lib/factoryIntelligence/index.ts"
);

_resetFactoryRuntimeBridgeForTests();
const tenant = "tenant-corp";
const product = "factory";
const jobId = "job_fi_http";
const created = createFactoryCase(tenant, product, {
    customer_en: "HTTP Corp",
    customer_ja: "HTTP",
    title_en: "Bracket plate",
    title_ja: "ブラケット",
});
const caseId = created.case_id;
patchFactoryCase(tenant, product, caseId, { job_id: jobId });
upsertJobSnapshot({
    job_id: jobId,
    status: "ready",
    readiness: "review_required",
    quote_ready: false,
    verify_report: { ok: true, problems: [] },
    clarify: [],
    errors: [],
    ir_summary: {
        entity_count: 2,
        feature_count: 1,
        hole_count: 2,
        revision: "A",
        title: "Bracket plate",
    },
    artifact_state: null,
    pipeline_history: [],
    revisions: [{ revision: "A", at: "2026-08-02T09:00:00Z" }],
    annotations: [],
    updated_at: new Date().toISOString(),
});

const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
const { buildApp } = await import(`${appUrl}?fic=${Date.now()}`);
const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const port = server.address().port;
const base = `http://127.0.0.1:${port}`;
const corp = mint({ sub: tenant, scope: "shinrai:ops:factory" });

await check("GET recipes", async () => {
    const res = await req(base, "GET", "/agent/factory-intel/recipes", corp, "factory");
    assert.equal(res.status, 200);
    assert.ok(res.body.recipes.some((r) => r.recipe_id === "factory.qa_v1"));
});

await check("GET workspace", async () => {
    const res = await req(base, "GET", "/agent/factory-intel/workspace", corp, "factory");
    assert.equal(res.status, 200);
    assert.ok(res.body.items.some((m) => m.case_id === caseId));
});

await check("POST run QA", async () => {
    const res = await req(base, "POST", "/agent/factory-intel/run", corp, "factory", {
        recipe_id: "factory.qa_v1",
        job_id: jobId,
        case_id: caseId,
    });
    assert.equal(res.status, 200);
    assert.equal(res.body.ok, true);
    assert.ok(Array.isArray(res.body.result.findings));
});

await check("POST run review", async () => {
    const res = await req(base, "POST", "/agent/factory-intel/run", corp, "factory", {
        recipe_id: "factory.review_v1",
        job_id: jobId,
    });
    assert.equal(res.status, 200);
    assert.ok(res.body.result.drawing);
});

await check("GET search", async () => {
    const res = await req(
        base,
        "GET",
        `/agent/factory-intel/search?q=Bracket&case_id=${encodeURIComponent(caseId)}`,
        corp,
        "factory",
    );
    assert.equal(res.status, 200);
    assert.ok(Array.isArray(res.body.hits));
});

await check("GET drawing", async () => {
    const res = await req(
        base,
        "GET",
        `/agent/factory-intel/jobs/${jobId}/drawing`,
        corp,
        "factory",
    );
    assert.equal(res.status, 200);
    assert.equal(res.body.ok, true);
});

await check("flag off → 404", async () => {
    process.env.SHINRAI_FACTORY_INTELLIGENCE = "0";
    const res = await req(base, "GET", "/agent/factory-intel/recipes", corp, "factory");
    assert.equal(res.status, 404);
    process.env.SHINRAI_FACTORY_INTELLIGENCE = "1";
});

server.close();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* */
}

if (failed) {
    console.error(`factory-intelligence-programme-c.smoke FAILED (${failed})`);
    process.exit(1);
}
console.log("factory-intelligence-programme-c.smoke OK");
