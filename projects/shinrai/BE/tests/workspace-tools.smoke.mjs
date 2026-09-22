/**
 * workspace-tools.smoke.mjs — WR-6 HTTP + fence + flag-off.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, readFileSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr6-http-"));
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
process.env.SHINRAI_WORKSPACE_RUNTIME = "1";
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

console.log("workspace-tools.smoke");

const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
const { buildApp } = await import(`${appUrl}?wr6=${Date.now()}`);
const { _resetWorkspaceRuntimeForTests } = await import("../src/lib/workspace/index.ts");
_resetWorkspaceRuntimeForTests();

const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const port = server.address().port;
const base = `http://127.0.0.1:${port}`;
const corp = mint({ sub: "tenant-corp", scope: "shinrai:ops:corporate" });

let projectId = "";

await check("seed workspace + project", async () => {
    const ws = await req(base, "POST", "/agent/workspace", corp, "corporate", {
        title: "WR6 HTTP",
    });
    assert.equal(ws.status, 201);
    await req(
        base,
        "POST",
        `/agent/workspace/${ws.body.workspace.workspace_id}/open`,
        corp,
        "corporate",
    );
    const proj = await req(
        base,
        "POST",
        `/agent/workspace/${ws.body.workspace.workspace_id}/project`,
        corp,
        "corporate",
        { name: "Tools" },
    );
    assert.equal(proj.status, 201);
    projectId = proj.body.project.project_id;
});

await check("GET /tool lists product tools", async () => {
    const res = await req(base, "GET", "/agent/tool", corp, "corporate");
    assert.equal(res.status, 200);
    assert.ok(res.body.tools.some((t) => t.tool_ref === "shinrai_files_read"));
    assert.equal(
        res.body.tools.some((t) => t.tool_ref === "shinrai_grading_draft"),
        false,
    );
});

await check("GET /tool/:ref resolves", async () => {
    const res = await req(base, "GET", "/agent/tool/ocr", corp, "corporate");
    assert.equal(res.status, 200);
    assert.equal(res.body.tool.tool_ref, "ocr");
});

await check("GET /tool/invocation/:id not captured by /tool/:ref", async () => {
    const res = await req(base, "GET", "/agent/tool/invocation/missing", corp, "corporate");
    assert.equal(res.status, 404);
    assert.equal(res.body.error, "not_found");
});

await check("invoke without SIL → 503", async () => {
    const res = await req(base, "POST", "/agent/tool/invoke", corp, "corporate", {
        project_id: projectId,
        tool_ref: "shinrai_files_read",
        message: "read",
    });
    assert.equal(res.status, 503);
    assert.equal(res.body.error, "sil_unavailable");
});

await check("forbidden land tool → 403", async () => {
    const res = await req(base, "GET", "/agent/tool/shinrai_approve", corp, "corporate");
    assert.equal(res.status, 403);
});

await check("architecture fence: workspace/ must not import silClient", async () => {
    const root = join(process.cwd(), "src/lib/workspace");
    const files = readdirSync(root).filter((f) => f.endsWith(".ts"));
    const banned = [
        /sparkClient/,
        /sparkIdentity/,
        /hermes/,
        /factoryCases/,
        /factoryCaseSchema/,
        /meetingCatalog/,
        /meetingTranscript/,
        /meetingMinutes/,
        /silClient/,
        /silStrangler/,
    ];
    for (const f of files) {
        const text = readFileSync(join(root, f), "utf8");
        const importish = text
            .split(/\r?\n/)
            .filter((line) => /^\s*import\b|^\s*export\s+.+\bfrom\b|\brequire\s*\(/.test(line))
            .join("\n");
        for (const re of banned) {
            assert.equal(re.test(importish), false, `${f} matches ${re}`);
        }
    }
});

server.close();

delete process.env.SHINRAI_WORKSPACE_RUNTIME;
const { buildApp: buildOff } = await import(`${appUrl}?wr6off=${Date.now()}`);
const offApp = buildOff();
const offServer = offApp.listen(0, "127.0.0.1");
await new Promise((r) => offServer.on("listening", r));
const offBase = `http://127.0.0.1:${offServer.address().port}`;

await check("flag off: tool routes absent (404)", async () => {
    const res = await req(offBase, "GET", "/agent/tool", corp, "corporate");
    assert.equal(res.status, 404);
});

offServer.close();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* ignore */
}

if (failed > 0) {
    console.error(`workspace-tools.smoke FAILED (${failed})`);
    process.exit(1);
}
console.log("workspace-tools.smoke OK");
