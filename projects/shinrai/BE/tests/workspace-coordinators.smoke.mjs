/**
 * workspace-coordinators.smoke.mjs — WR-8 HTTP + fence + flag-off.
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

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr8-http-"));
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

console.log("workspace-coordinators.smoke");

const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
const { buildApp } = await import(`${appUrl}?wr8=${Date.now()}`);
const { _resetWorkspaceRuntimeForTests } = await import("../src/lib/workspace/index.ts");
_resetWorkspaceRuntimeForTests();

const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const port = server.address().port;
const base = `http://127.0.0.1:${port}`;
const corp = mint({ sub: "tenant-corp", scope: "shinrai:ops:corporate" });

let workspaceId = "";
let projectId = "";
let agentId = "";
let coordinatorId = "";

await check("seed workspace + project + agent", async () => {
    const ws = await req(base, "POST", "/agent/workspace", corp, "corporate", {
        title: "WR8 HTTP",
    });
    assert.equal(ws.status, 201);
    workspaceId = ws.body.workspace.workspace_id;
    await req(base, "POST", `/agent/workspace/${workspaceId}/open`, corp, "corporate");
    const proj = await req(base, "POST", `/agent/workspace/${workspaceId}/project`, corp, "corporate", {
        name: "Coord",
    });
    assert.equal(proj.status, 201);
    projectId = proj.body.project.project_id;
    const ag = await req(base, "POST", `/agent/project/${projectId}/agent`, corp, "corporate", {
        display_name: "Worker",
    });
    assert.equal(ag.status, 201);
    agentId = ag.body.agent.agent_id;
});

await check("POST /agent/coordinator creates idle coordinator", async () => {
    const res = await req(base, "POST", "/agent/coordinator", corp, "corporate", {
        workspace_id: workspaceId,
        display_name: "Lead",
    });
    assert.equal(res.status, 201);
    assert.equal(res.body.coordinator.state, "idle");
    coordinatorId = res.body.coordinator.coordinator_id;
});

await check("POST start → coordinating + session", async () => {
    const res = await req(
        base,
        "POST",
        `/agent/coordinator/${coordinatorId}/start`,
        corp,
        "corporate",
    );
    assert.equal(res.status, 200);
    assert.equal(res.body.coordinator.state, "coordinating");
    assert.ok(res.body.session.session_id);
});

await check("POST assign worker + GET workers/progress", async () => {
    const assign = await req(
        base,
        "POST",
        `/agent/coordinator/${coordinatorId}/assign`,
        corp,
        "corporate",
        { agent_id: agentId, kind: "worker" },
    );
    assert.equal(assign.status, 201);
    assert.ok(assign.body.member.member_id);

    const workers = await req(
        base,
        "GET",
        `/agent/coordinator/${coordinatorId}/workers`,
        corp,
        "corporate",
    );
    assert.equal(workers.status, 200);
    assert.equal(workers.body.workers.length, 1);

    const progress = await req(
        base,
        "GET",
        `/agent/coordinator/${coordinatorId}/progress`,
        corp,
        "corporate",
    );
    assert.equal(progress.status, 200);
    assert.ok(progress.body.progress.workers);
});

await check("POST cancel → cancelled", async () => {
    const res = await req(
        base,
        "POST",
        `/agent/coordinator/${coordinatorId}/cancel`,
        corp,
        "corporate",
    );
    assert.equal(res.status, 200);
    assert.equal(res.body.coordinator.state, "cancelled");
});

await check("GET audit is append-only non-empty", async () => {
    const res = await req(
        base,
        "GET",
        `/agent/coordinator/${coordinatorId}/audit`,
        corp,
        "corporate",
    );
    assert.equal(res.status, 200);
    assert.ok(res.body.audits.length >= 3);
});

await check("architecture fence: workspace/ must not import silClient", async () => {
    const root = join(process.cwd(), "src/lib/workspace");
    const files = readdirSync(root).filter((f) => f.endsWith(".ts"));
    for (const f of files) {
        const src = readFileSync(join(root, f), "utf8");
        const importLines = src
            .split("\n")
            .filter((l) => /^\s*import\s/.test(l) || /^\s*from\s+['"]/.test(l));
        for (const line of importLines) {
            assert.doesNotMatch(line, /silClient/);
            assert.doesNotMatch(line, /from\s+['"].*spark/);
            assert.doesNotMatch(line, /from\s+['"].*hermes/);
        }
    }
});

await check("feature flag OFF removes coordinator routes", async () => {
    process.env.SHINRAI_WORKSPACE_RUNTIME = "0";
    const { buildApp: buildOff } = await import(`${appUrl}?wr8off=${Date.now()}`);
    const offApp = buildOff();
    const offServer = offApp.listen(0, "127.0.0.1");
    await new Promise((r) => offServer.on("listening", r));
    const offPort = offServer.address().port;
    const offBase = `http://127.0.0.1:${offPort}`;
    const res = await req(offBase, "POST", "/agent/coordinator", corp, "corporate", {
        workspace_id: "x",
        display_name: "nope",
    });
    assert.ok(res.status === 404 || res.status === 405);
    await new Promise((r) => offServer.close(r));
    process.env.SHINRAI_WORKSPACE_RUNTIME = "1";
});

await new Promise((r) => server.close(r));
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* ignore */
}

if (failed > 0) {
    console.error(`workspace-coordinators.smoke — ${failed} failed`);
    process.exit(1);
}
console.log("workspace-coordinators.smoke — ok");
