/**
 * workspace-scheduler.smoke.mjs — WR-4 HTTP + fence + flag-off.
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

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr4-http-"));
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

console.log("workspace-scheduler.smoke");

const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
const { buildApp } = await import(`${appUrl}?wr4=${Date.now()}`);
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
let workspaceId = "";

await check("seed workspace + project", async () => {
    const ws = await req(base, "POST", "/agent/workspace", corp, "corporate", {
        title: "WR4 HTTP",
    });
    assert.equal(ws.status, 201);
    workspaceId = ws.body.workspace.workspace_id;
    const open = await req(base, "POST", `/agent/workspace/${workspaceId}/open`, corp, "corporate");
    assert.equal(open.status, 200);
    const proj = await req(base, "POST", `/agent/workspace/${workspaceId}/project`, corp, "corporate", {
        name: "Tasks",
    });
    assert.equal(proj.status, 201);
    projectId = proj.body.project.project_id;
});

await check("task lifecycle HTTP path", async () => {
    const created = await req(base, "POST", "/agent/task", corp, "corporate", {
        project_id: projectId,
        display_name: "Index",
        priority: 5,
        background: true,
        max_retries: 1,
        recipe_ref: "index_v1",
    });
    assert.equal(created.status, 201, JSON.stringify(created.body));
    const taskId = created.body.task.task_id;
    assert.equal(created.body.task.state, "queued");

    const listed = await req(base, "GET", `/agent/project/${projectId}/tasks`, corp, "corporate");
    assert.equal(listed.status, 200);
    assert.ok(listed.body.tasks.some((t) => t.task_id === taskId));

    const started = await req(base, "POST", `/agent/task/${taskId}/start`, corp, "corporate");
    assert.equal(started.status, 200);
    assert.equal(started.body.task.state, "running");

    const paused = await req(base, "POST", `/agent/task/${taskId}/pause`, corp, "corporate");
    assert.equal(paused.status, 200);
    assert.equal(paused.body.task.state, "paused");

    const resumed = await req(base, "POST", `/agent/task/${taskId}/resume`, corp, "corporate");
    assert.equal(resumed.status, 200);
    assert.equal(resumed.body.task.state, "queued");

    const started2 = await req(base, "POST", `/agent/task/${taskId}/start`, corp, "corporate");
    assert.equal(started2.status, 200);
    const done = await req(base, "POST", `/agent/task/${taskId}/complete`, corp, "corporate");
    assert.equal(done.status, 200);
    assert.equal(done.body.task.state, "completed");
});

await check("dependency chain via API", async () => {
    const a = await req(base, "POST", "/agent/task", corp, "corporate", {
        project_id: projectId,
        display_name: "A",
        priority: 2,
    });
    const b = await req(base, "POST", "/agent/task", corp, "corporate", {
        project_id: projectId,
        display_name: "B",
        priority: 1,
        depends_on: [a.body.task.task_id],
    });
    assert.equal(b.status, 201);
    assert.equal(b.body.task.state, "waiting");
    await req(base, "POST", `/agent/task/${a.body.task.task_id}/start`, corp, "corporate");
    await req(base, "POST", `/agent/task/${a.body.task.task_id}/complete`, corp, "corporate");
    const got = await req(base, "GET", `/agent/task/${b.body.task.task_id}`, corp, "corporate");
    assert.equal(got.body.task.state, "queued");
});

await check("foreign tenant cannot read task", async () => {
    const created = await req(base, "POST", "/agent/task", corp, "corporate", {
        project_id: projectId,
        display_name: "Secret",
    });
    const foreignGet = await req(
        base,
        "GET",
        `/agent/task/${created.body.task.task_id}`,
        foreign,
        "corporate",
    );
    assert.equal(foreignGet.status, 404);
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

delete process.env.SHINRAI_WORKSPACE_RUNTIME;
const { buildApp: buildOff } = await import(`${appUrl}?wr4off=${Date.now()}`);
const offApp = buildOff();
const offServer = offApp.listen(0, "127.0.0.1");
await new Promise((r) => offServer.on("listening", r));
const offBase = `http://127.0.0.1:${offServer.address().port}`;

await check("flag off: task routes absent (404)", async () => {
    const res = await req(offBase, "POST", "/agent/task", corp, "corporate", {
        project_id: "x",
        display_name: "nope",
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
    console.error(`workspace-scheduler.smoke FAILED (${failed})`);
    process.exit(1);
}
console.log("workspace-scheduler.smoke OK");
