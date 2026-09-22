/**
 * workspace-agents.smoke.mjs — WR-3 HTTP integration + fence + flag-off sanity.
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

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr3-http-"));
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
process.env.SHINRAI_WORKSPACE_RUNTIME = "1";
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;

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

console.log("workspace-agents.smoke");

const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
const { buildApp } = await import(`${appUrl}?wr3=${Date.now()}`);
const { _resetWorkspaceRuntimeForTests } = await import("../src/lib/workspace/index.ts");
_resetWorkspaceRuntimeForTests();

const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const port = server.address().port;
const base = `http://127.0.0.1:${port}`;
const corp = mint({ sub: "tenant-corp", scope: "shinrai:ops:corporate" });
const foreign = mint({ sub: "tenant-other", scope: "shinrai:ops:corporate" });

let projectId = "";
let agentId = "";

await check("seed workspace + project", async () => {
    const ws = await req(base, "POST", "/agent/workspace", corp, "corporate", { title: "A" });
    assert.equal(ws.status, 201);
    const proj = await req(
        base,
        "POST",
        `/agent/workspace/${ws.body.workspace.workspace_id}/project`,
        corp,
        "corporate",
        { name: "P" },
    );
    assert.equal(proj.status, 201);
    projectId = proj.body.project.project_id;
});

await check("agent lifecycle HTTP path", async () => {
    const created = await req(base, "POST", `/agent/project/${projectId}/agent`, corp, "corporate", {
        display_name: "HTTP Agent",
        description: "orch only",
    });
    assert.equal(created.status, 201);
    assert.equal(created.body.agent.state, "idle");
    agentId = created.body.agent.agent_id;

    const listed = await req(base, "GET", `/agent/project/${projectId}/agent`, corp, "corporate");
    assert.equal(listed.status, 200);
    assert.ok(listed.body.agents.some((a) => a.agent_id === agentId));

    const attached = await req(base, "POST", `/agent/agent/${agentId}/attach`, corp, "corporate");
    assert.equal(attached.status, 200);
    assert.equal(attached.body.agent.state, "running");

    const paused = await req(base, "POST", `/agent/agent/${agentId}/pause`, corp, "corporate");
    assert.equal(paused.status, 200);
    assert.equal(paused.body.agent.state, "paused");

    const resumed = await req(base, "POST", `/agent/agent/${agentId}/resume`, corp, "corporate");
    assert.equal(resumed.status, 200);
    assert.equal(resumed.body.agent.state, "running");

    const cp = await req(base, "POST", `/agent/agent/${agentId}/checkpoint`, corp, "corporate", {
        payload: { step: "x" },
    });
    assert.equal(cp.status, 200);
    assert.equal(cp.body.agent.state, "paused");
    assert.equal(cp.body.checkpoint.payload.step, "x");

    await req(base, "POST", `/agent/agent/${agentId}/resume`, corp, "corporate");
    const cancelled = await req(base, "POST", `/agent/agent/${agentId}/cancel`, corp, "corporate");
    assert.equal(cancelled.status, 200);
    assert.equal(cancelled.body.agent.state, "cancelled");

    const destroyed = await req(base, "DELETE", `/agent/agent/${agentId}`, corp, "corporate");
    assert.equal(destroyed.status, 200);
    assert.equal(destroyed.body.agent.state, "destroyed");
});

await check("foreign tenant cannot read agent", async () => {
    const created = await req(base, "POST", `/agent/project/${projectId}/agent`, corp, "corporate", {
        display_name: "Private",
    });
    const got = await req(
        base,
        "GET",
        `/agent/agent/${created.body.agent.agent_id}`,
        foreign,
        "corporate",
    );
    assert.equal(got.status, 404);
});

await check("architecture fence still holds", async () => {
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

// Flag-off: rebuild without WR routes
delete process.env.SHINRAI_WORKSPACE_RUNTIME;
const { buildApp: buildOff } = await import(`${appUrl}?wr3off=${Date.now()}`);
const offApp = buildOff();
const offServer = offApp.listen(0, "127.0.0.1");
await new Promise((r) => offServer.on("listening", r));
const offBase = `http://127.0.0.1:${offServer.address().port}`;

await check("flag off: agent routes absent (404)", async () => {
    const res = await req(offBase, "POST", `/agent/project/${projectId}/agent`, corp, "corporate", {
        display_name: "Nope",
    });
    assert.equal(res.status, 404);
});

offServer.close();

try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* ignore */
}

if (failed > 0) {
    console.error(`workspace-agents.smoke FAILED (${failed})`);
    process.exit(1);
}
console.log("workspace-agents.smoke OK");
