/**
 * Phase 6 Wave 4 — HTTP smoke for Developer Intelligence.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-p6w4-http-"));

process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
process.env.SHINRAI_WORKSPACE_RUNTIME = "1";
process.env.SHINRAI_DEV_RUNTIME = "1";
process.env.SHINRAI_DEV_INTELLIGENCE = "1";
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

console.log("dev-intelligence-wave4.smoke");

const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
const { buildApp } = await import(`${appUrl}?p6w4=${Date.now()}`);
const { _resetWorkspaceRuntimeForTests } = await import("../src/lib/workspace/index.ts");
_resetWorkspaceRuntimeForTests();

const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const port = server.address().port;
const base = `http://127.0.0.1:${port}`;
const corp = mint({ sub: "tenant-corp", scope: "shinrai:ops:corporate" });

await check("GET /dev/intents", async () => {
    const res = await req(base, "GET", "/agent/dev/intents", corp, "corporate");
    assert.equal(res.status, 200);
    assert.ok(Array.isArray(res.body.intents));
    assert.ok(res.body.intents.some((i) => i.intent_id === "intent.dev.git_status"));
});

await check("GET /dev/capabilities", async () => {
    const res = await req(base, "GET", "/agent/dev/capabilities", corp, "corporate");
    assert.equal(res.status, 200);
    assert.equal(res.body.wave, "p6-w4");
    assert.ok(res.body.tools.includes("dev.search"));
});

await check("POST /dev/resolve → metadata only", async () => {
    const res = await req(base, "POST", "/agent/dev/resolve", corp, "corporate", {
        utterance: "git status",
        project_id: "p-fake",
        workspace_root: "/tmp/repo",
        workspace_id: "ws-fake",
    });
    assert.equal(res.status, 200);
    assert.equal(res.body.ok, true);
    assert.equal(res.body.recipe_id, "code.git_status_v1");
    assert.equal(res.body.execution.tool_ref, "dev.git_status");
    assert.match(String(res.body.note), /does not execute/i);
});

await check("POST /dev/suggest", async () => {
    const res = await req(base, "POST", "/agent/dev/suggest", corp, "corporate", {
        recent: [{ intent_id: "intent.dev.build", label: "build" }],
    });
    assert.equal(res.status, 200);
    assert.ok(res.body.suggestions.some((s) => s.intent_id === "intent.dev.build"));
});

await check("unknown utterance → 409 recovery", async () => {
    const res = await req(base, "POST", "/agent/dev/resolve", corp, "corporate", {
        utterance: "xyzzy completely unknown nonsense zzquux",
    });
    assert.equal(res.status, 409);
    assert.equal(res.body.ok, false);
    assert.ok(res.body.recovery);
});

await check("flag off → 404", async () => {
    process.env.SHINRAI_DEV_INTELLIGENCE = "0";
    const res = await req(base, "GET", "/agent/dev/intents", corp, "corporate");
    assert.equal(res.status, 404);
    process.env.SHINRAI_DEV_INTELLIGENCE = "1";
});

server.close();
_resetWorkspaceRuntimeForTests();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* Windows EBUSY on SQLite — ignore */
}

if (failed) {
    console.error(`dev-intelligence-wave4.smoke FAILED (${failed})`);
    process.exit(1);
}
console.log("dev-intelligence-wave4.smoke OK");
