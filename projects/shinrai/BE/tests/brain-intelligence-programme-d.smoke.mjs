/**
 * Programme D — Brain Intelligence HTTP smoke.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-bi-http-"));
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
process.env.SHINRAI_BRAIN_INTELLIGENCE = "1";
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = join(dir, "data");
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;
delete process.env.SIL_BASE_URL;
delete process.env.SIL_INTEL_TOKEN;
delete process.env.SHINRAI_BRAIN_URL;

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

console.log("brain-intelligence-programme-d.smoke");

const { localIngest } = await import("../src/lib/localFirst/index.ts");
const {
    registerKnowledgeRef,
    _resetBrainRuntimeForTests,
} = await import("../src/lib/brainIntelligence/index.ts");

_resetBrainRuntimeForTests();
const tenant = "tenant-corp";
const product = "corporate";
await localIngest({
    tenant,
    product,
    bytes: Buffer.from("Brain Intelligence HTTP smoke document about trust citations.\n", "utf8"),
    filename: "bi-smoke.txt",
    forceStub: true,
});
const kn = registerKnowledgeRef({
    kind: "document",
    title: "HTTP Smoke Doc",
    folder: "documents",
    status: "indexed",
    document_id: "doc-smoke",
    source_ref: "doc:smoke",
    product,
    project_id: null,
    snippet: "trust citations",
});

const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
const { buildApp } = await import(`${appUrl}?bid=${Date.now()}`);
const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const port = server.address().port;
const base = `http://127.0.0.1:${port}`;
const corp = mint({ sub: tenant, scope: "shinrai:ops:corporate" });

await check("GET recipes", async () => {
    const res = await req(base, "GET", "/agent/brain-intel/recipes", corp, "corporate");
    assert.equal(res.status, 200);
    assert.ok(res.body.recipes.some((r) => r.recipe_id === "brain.search_v1"));
});

await check("GET workspace", async () => {
    const res = await req(base, "GET", "/agent/brain-intel/workspace", corp, "corporate");
    assert.equal(res.status, 200);
    assert.ok(Array.isArray(res.body.items));
});

await check("GET knowledge", async () => {
    const res = await req(base, "GET", "/agent/brain-intel/knowledge", corp, "corporate");
    assert.equal(res.status, 200);
    assert.ok(res.body.items.some((i) => i.knowledge_id === kn.knowledge_id));
});

await check("GET search", async () => {
    const res = await req(
        base,
        "GET",
        "/agent/brain-intel/search?q=trust",
        corp,
        "corporate",
    );
    assert.equal(res.status, 200);
    assert.ok(Array.isArray(res.body.hits));
});

await check("GET graph", async () => {
    const res = await req(
        base,
        "GET",
        `/agent/brain-intel/graph?knowledge_id=${kn.knowledge_id}`,
        corp,
        "corporate",
    );
    assert.equal(res.status, 200);
    assert.ok(res.body.graph.nodes);
});

await check("POST run search", async () => {
    const res = await req(base, "POST", "/agent/brain-intel/run", corp, "corporate", {
        recipe_id: "brain.search_v1",
        query: "citations",
    });
    assert.equal(res.status, 200);
    assert.equal(res.body.ok, true);
});

await check("flag off → 404", async () => {
    process.env.SHINRAI_BRAIN_INTELLIGENCE = "0";
    const res = await req(base, "GET", "/agent/brain-intel/recipes", corp, "corporate");
    assert.equal(res.status, 404);
    process.env.SHINRAI_BRAIN_INTELLIGENCE = "1";
});

server.close();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* */
}

if (failed) {
    console.error(`brain-intelligence-programme-d.smoke FAILED (${failed})`);
    process.exit(1);
}
console.log("brain-intelligence-programme-d.smoke OK");
