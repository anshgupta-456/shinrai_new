/**
 * Phase 6 Wave 2 — HTTP smoke for developer actions.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, mkdirSync, writeFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-p6w2-http-"));
const repo = join(dir, "repo");
mkdirSync(repo);
const runGit = (args) => {
    const r = spawnSync("git", args, { cwd: repo, encoding: "utf8", windowsHide: true });
    if (r.status !== 0) throw new Error(r.stderr || r.stdout || "git fail");
};
runGit(["init"]);
runGit(["config", "user.email", "w2@test.local"]);
runGit(["config", "user.name", "W2"]);
writeFileSync(join(repo, "x.ts"), "export const n = 1;\n");
runGit(["add", "x.ts"]);
runGit(["commit", "-m", "init"]);

process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
process.env.SHINRAI_WORKSPACE_RUNTIME = "1";
process.env.SHINRAI_DEV_RUNTIME = "1";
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

console.log("dev-runtime-wave2.smoke");

const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
const { buildApp } = await import(`${appUrl}?p6w2=${Date.now()}`);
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
        title: "P6W2 HTTP",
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
        { name: "Dev2" },
    );
    assert.equal(proj.status, 201);
    projectId = proj.body.project.project_id;
});

await check("GET /dev/tools includes Wave 2", async () => {
    const res = await req(base, "GET", "/agent/dev/tools", corp, "corporate");
    assert.equal(res.status, 200);
    assert.ok(res.body.tools.includes("dev.git_status"));
    assert.ok(res.body.tools.includes("dev.patch_apply"));
    assert.ok(res.body.waves.includes("p6-w2"));
});

await check("POST /dev/run git status via Pipeline", async () => {
    const res = await req(base, "POST", "/agent/dev/run", corp, "corporate", {
        project_id: projectId,
        tool_ref: "dev.git_status",
        workspace_root: repo,
        message: "status",
    });
    assert.equal(res.status, 200);
    assert.equal(res.body.pipeline.state, "completed");
});

await check("POST /dev/invoke patch apply + rollback", async () => {
    const apply = await req(base, "POST", "/agent/dev/invoke", corp, "corporate", {
        project_id: projectId,
        tool_ref: "dev.patch_apply",
        workspace_root: repo,
        files: [{ path: "http-new.ts", new_text: "export const h = 1;\n" }],
        message: "apply",
    });
    assert.equal(apply.status, 200);
    assert.ok(existsSync(join(repo, "http-new.ts")));
    const rollbackId = apply.body.result.result.rollback_id;
    const rb = await req(base, "POST", "/agent/dev/invoke", corp, "corporate", {
        project_id: projectId,
        tool_ref: "dev.patch_rollback",
        workspace_root: repo,
        rollback_id: rollbackId,
        message: "rollback",
    });
    assert.equal(rb.status, 200);
    assert.equal(existsSync(join(repo, "http-new.ts")), false);
});

await check("POST /dev/invoke rejects git push", async () => {
    const res = await req(base, "POST", "/agent/dev/invoke", corp, "corporate", {
        project_id: projectId,
        tool_ref: "dev.terminal_exec",
        workspace_root: repo,
        command: "git push",
        message: "push",
    });
    assert.equal(res.status, 403);
    assert.equal(res.body.error, "git_forbidden");
});

server.close();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* ignore */
}

if (failed) {
    console.error(`dev-runtime-wave2.smoke FAILED (${failed})`);
    process.exit(1);
}
console.log("dev-runtime-wave2.smoke OK");
