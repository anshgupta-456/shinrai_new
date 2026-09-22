/**
 * Phase 7 — Extension SDK HTTP smoke (read-only manifest).
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-p7-http-"));
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
process.env.SHINRAI_EXTENSION_SDK = "1";
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;
delete process.env.SHINRAI_PLUGIN_RUNTIME;
delete process.env.SHINRAI_MARKETPLACE;
delete process.env.SIL_BASE_URL;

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

async function req(base, method, path, token, product) {
    const res = await fetch(`${base}${path}`, {
        method,
        headers: {
            Authorization: `Bearer ${token}`,
            "x-shinrai-product": product,
            Accept: "application/json",
        },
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

console.log("extension-sdk-phase7.smoke");

const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
const { buildApp } = await import(`${appUrl}?p7=${Date.now()}`);
const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const port = server.address().port;
const base = `http://127.0.0.1:${port}`;
const corp = mint({ sub: "tenant-corp", scope: "shinrai:ops:corporate" });

await check("GET /health phase 7 + flag", async () => {
    const res = await fetch(`${base}/health`);
    const body = await res.json();
    assert.equal(body.phase, "7");
    assert.equal(body.flags.SHINRAI_EXTENSION_SDK, true);
});

await check("GET sdk status", async () => {
    const res = await req(base, "GET", "/agent/sdk/v1/status", corp, "corporate");
    assert.equal(res.status, 200);
    assert.equal(res.body.phase, "7");
    assert.equal(res.body.plugin_runtime, false);
    assert.equal(res.body.extension_execution, false);
});

await check("GET sdk manifest", async () => {
    const res = await req(base, "GET", "/agent/sdk/v1/manifest", corp, "corporate");
    assert.equal(res.status, 200);
    assert.equal(res.body.phase, "7");
    assert.equal(res.body.plugin_runtime, false);
    assert.ok(Array.isArray(res.body.capabilities));
    assert.ok(Array.isArray(res.body.public_apis));
    assert.ok(Array.isArray(res.body.internal_apis));
    assert.equal(res.body.integrity.no_internal_leak, true);
    assert.equal(res.body.integrity.no_extension_execution, true);
});

await check("GET capabilities", async () => {
    const res = await req(base, "GET", "/agent/sdk/v1/capabilities", corp, "corporate");
    assert.equal(res.status, 200);
    assert.equal(res.body.executable_by_extension, false);
});

await check("GET capability by id", async () => {
    const res = await req(base, "GET", "/agent/sdk/v1/capabilities/brain.search", corp, "corporate");
    assert.equal(res.status, 200);
    assert.equal(res.body.capability_id, "brain.search");
});

await check("flag off → 404", async () => {
    process.env.SHINRAI_EXTENSION_SDK = "0";
    const res = await req(base, "GET", "/agent/sdk/v1/status", corp, "corporate");
    assert.equal(res.status, 404);
    process.env.SHINRAI_EXTENSION_SDK = "1";
});

server.close();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* */
}

if (failed) {
    console.error(`extension-sdk-phase7.smoke FAILED (${failed})`);
    process.exit(1);
}
console.log("extension-sdk-phase7.smoke OK");
