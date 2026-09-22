/**
 * Phase 6.5 — Platform Integration HTTP smoke.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-p65-http-"));
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
process.env.SHINRAI_PLATFORM_INTEGRATION = "1";
process.env.SHINRAI_MEETING_INTELLIGENCE = "1";
process.env.SHINRAI_BRAIN_INTELLIGENCE = "1";
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = join(dir, "data");
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;
delete process.env.SIL_BASE_URL;
delete process.env.SHINRAI_PLUGIN_RUNTIME;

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

console.log("platform-integration-phase65.smoke");

const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
const { buildApp } = await import(`${appUrl}?p65=${Date.now()}`);
const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const port = server.address().port;
const base = `http://127.0.0.1:${port}`;
const corp = mint({ sub: "tenant-corp", scope: "shinrai:ops:corporate" });

await check("GET /health includes phase + flags", async () => {
    const res = await fetch(`${base}/health`);
    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.phase, "7");
    assert.equal(body.flags.SHINRAI_PLATFORM_INTEGRATION, true);
});

await check("GET navigation", async () => {
    const res = await req(base, "GET", "/agent/platform/navigation", corp, "corporate");
    assert.equal(res.status, 200);
    assert.ok(res.body.chain.some((n) => n.id === "brain"));
});

await check("GET flags", async () => {
    const res = await req(base, "GET", "/agent/platform/flags", corp, "corporate");
    assert.equal(res.status, 200);
    assert.ok(Array.isArray(res.body.flags));
});

await check("GET dashboard", async () => {
    const res = await req(base, "GET", "/agent/platform/dashboard", corp, "corporate");
    assert.equal(res.status, 200);
    assert.ok(res.body.cards.length >= 1);
});

await check("GET health dashboard", async () => {
    const res = await req(base, "GET", "/agent/platform/health", corp, "corporate");
    assert.equal(res.status, 200);
    assert.ok(res.body.components.some((c) => c.id === "core"));
});

await check("GET readiness", async () => {
    const res = await req(base, "GET", "/agent/platform/readiness", corp, "corporate");
    assert.equal(res.status, 200);
    assert.equal(typeof res.body.ready, "boolean");
});

await check("GET security", async () => {
    const res = await req(base, "GET", "/agent/platform/security", corp, "corporate");
    assert.equal(res.status, 200);
    assert.equal(res.body.ok, true);
});

await check("POST notification + GET activity", async () => {
    const n = await req(base, "POST", "/agent/platform/notifications", corp, "corporate", {
        module: "brain",
        title: "Indexed",
        body: "doc ready",
    });
    assert.equal(n.status, 201);
    const act = await req(base, "GET", "/agent/platform/activity", corp, "corporate");
    assert.equal(act.status, 200);
    assert.ok(Array.isArray(act.body.events));
});

await check("flag off → 404", async () => {
    process.env.SHINRAI_PLATFORM_INTEGRATION = "0";
    const res = await req(base, "GET", "/agent/platform/navigation", corp, "corporate");
    assert.equal(res.status, 404);
    process.env.SHINRAI_PLATFORM_INTEGRATION = "1";
});

server.close();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* */
}

if (failed) {
    console.error(`platform-integration-phase65.smoke FAILED (${failed})`);
    process.exit(1);
}
console.log("platform-integration-phase65.smoke OK");
