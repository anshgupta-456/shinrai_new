/**
 * workspace-runtime.smoke.mjs — WR-1 HTTP integration + flag-off regression.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr1-http-"));
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;
delete process.env.SHINRAI_WORKSPACE_RUNTIME;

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

console.log("workspace-runtime.smoke — flag OFF");

{
    const { buildApp } = await import("../src/app.ts");
    const app = buildApp();
    const server = app.listen(0, "127.0.0.1");
    await new Promise((r) => server.on("listening", r));
    const port = server.address().port;
    const base = `http://127.0.0.1:${port}`;
    const token = mint({ sub: "tenant-corp", scope: "shinrai:ops:corporate" });

    await check("flag off: POST /agent/workspace → 404", async () => {
        const { status } = await req(base, "POST", "/agent/workspace", token, "corporate", {
            title: "x",
        });
        assert.equal(status, 404);
    });

    await check("flag off: health still 200", async () => {
        const res = await fetch(`${base}/health`);
        assert.equal(res.status, 200);
    });

    server.close();
}

console.log("workspace-runtime.smoke — flag ON");

process.env.SHINRAI_WORKSPACE_RUNTIME = "1";
// Fresh module graph so buildApp sees the flag.
const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
// Dynamic re-import won't re-eval if cached — rebuild via cache-bust query.
const { buildApp } = await import(`${appUrl}?wr=${Date.now()}`);
const { _resetWorkspaceRuntimeForTests } = await import("../src/lib/workspace/index.ts");
_resetWorkspaceRuntimeForTests();

{
    const app = buildApp();
    const server = app.listen(0, "127.0.0.1");
    await new Promise((r) => server.on("listening", r));
    const port = server.address().port;
    const base = `http://127.0.0.1:${port}`;
    const corp = mint({ sub: "tenant-corp", scope: "shinrai:ops:corporate" });
    const foreign = mint({ sub: "tenant-other", scope: "shinrai:ops:corporate" });

    let wsId = "";

    await check("create → open → suspend → restore → close → destroy", async () => {
        const created = await req(base, "POST", "/agent/workspace", corp, "corporate", {
            title: "WR1",
            labels: ["demo"],
        });
        assert.equal(created.status, 201);
        assert.equal(created.body.workspace.state, "open");
        wsId = created.body.workspace.workspace_id;

        const opened = await req(base, "POST", `/agent/workspace/${wsId}/open`, corp, "corporate");
        assert.equal(opened.status, 200);
        assert.ok(opened.body.session_id);
        assert.equal(opened.body.workspace.state, "running");

        const paused = await req(
            base,
            "POST",
            `/agent/workspace/${wsId}/suspend`,
            corp,
            "corporate",
        );
        assert.equal(paused.status, 200);
        assert.equal(paused.body.workspace.state, "suspended");

        const resumed = await req(
            base,
            "POST",
            `/agent/workspace/${wsId}/restore`,
            corp,
            "corporate",
        );
        assert.equal(resumed.status, 200);
        assert.ok(["open", "running"].includes(resumed.body.workspace.state));

        const closed = await req(base, "POST", `/agent/workspace/${wsId}/close`, corp, "corporate");
        assert.equal(closed.status, 200);
        assert.equal(closed.body.workspace.state, "closed");

        const destroyed = await req(base, "DELETE", `/agent/workspace/${wsId}`, corp, "corporate");
        assert.equal(destroyed.status, 200);
        assert.equal(destroyed.body.workspace.state, "destroyed");
    });

    await check("foreign tenant get → 404", async () => {
        const created = await req(base, "POST", "/agent/workspace", corp, "corporate", {
            title: "secret",
        });
        assert.equal(created.status, 201);
        const id = created.body.workspace.workspace_id;
        const got = await req(base, "GET", `/agent/workspace/${id}`, foreign, "corporate");
        assert.equal(got.status, 404);
    });

    await check("education product path works", async () => {
        const edu = mint({ sub: "tenant-corp", scope: "shinrai:ops:education" });
        const created = await req(base, "POST", "/agent/workspace", edu, "education", {
            title: "Edu WS",
        });
        assert.equal(created.status, 201);
        assert.equal(created.body.workspace.product, "education");
    });

    await check("unauthenticated → 401", async () => {
        const res = await fetch(`${base}/agent/workspace`, {
            headers: { "x-shinrai-product": "corporate" },
        });
        assert.equal(res.status, 401);
    });

    server.close();
}

console.log("workspace-runtime.smoke — architecture fence");

await check("WR module must not import spark/hermes/factory/meetings", async () => {
    const { readFileSync, readdirSync } = await import("node:fs");
    const { join: j } = await import("node:path");
    const root = j(process.cwd(), "src/lib/workspace");
    const files = readdirSync(root).filter((f) => f.endsWith(".ts"));
    // Scan import/require lines only — deny-list string literals (e.g. checkpoint
    // sanitizer keys) must not trip the fence.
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
        const text = readFileSync(j(root, f), "utf8");
        const importish = text
            .split(/\r?\n/)
            .filter((line) => /^\s*import\b|^\s*export\s+.+\bfrom\b|\brequire\s*\(/.test(line))
            .join("\n");
        for (const re of banned) {
            assert.equal(re.test(importish), false, `${f} matches ${re}`);
        }
    }
});

try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* ignore */
}

if (failed > 0) {
    console.error(`workspace-runtime.smoke FAILED (${failed})`);
    process.exit(1);
}
console.log("workspace-runtime.smoke OK");
