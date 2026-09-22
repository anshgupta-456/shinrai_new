/**
 * workspace-projects.smoke.mjs — WR-2 HTTP integration + graph + fence.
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

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr2-http-"));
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

console.log("workspace-projects.smoke");

const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
const { buildApp } = await import(`${appUrl}?wr2=${Date.now()}`);
const { _resetWorkspaceRuntimeForTests } = await import("../src/lib/workspace/index.ts");
_resetWorkspaceRuntimeForTests();

const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const port = server.address().port;
const base = `http://127.0.0.1:${port}`;
const corp = mint({ sub: "tenant-corp", scope: "shinrai:ops:corporate" });
const foreign = mint({ sub: "tenant-other", scope: "shinrai:ops:corporate" });

let wsId = "";
let projectId = "";

await check("workspace create + list projects", async () => {
    const created = await req(base, "POST", "/agent/workspace", corp, "corporate", {
        title: "Graph",
    });
    assert.equal(created.status, 201);
    wsId = created.body.workspace.workspace_id;
    const listed = await req(base, "GET", `/agent/workspace/${wsId}/project`, corp, "corporate");
    assert.equal(listed.status, 200);
    assert.ok(listed.body.projects.length >= 1);
});

await check("create project → artifact → graph → archive → restore → delete", async () => {
    const created = await req(base, "POST", `/agent/workspace/${wsId}/project`, corp, "corporate", {
        name: "CAD Lane",
        labels: ["factory"],
    });
    assert.equal(created.status, 201);
    projectId = created.body.project.project_id;
    assert.equal(created.body.project.state, "active");

    const art = await req(base, "POST", `/agent/project/${projectId}/artifact`, corp, "corporate", {
        kind: "cad",
        external_id: "job_99",
        label: "STEP",
    });
    assert.equal(art.status, 201);
    assert.equal(art.body.artifact.kind, "cad");

    const rel = await req(
        base,
        "POST",
        `/agent/project/${projectId}/relationship`,
        corp,
        "corporate",
        {
            rel_type: "factory_output",
            from_kind: "project",
            from_id: projectId,
            to_kind: "artifact",
            to_id: art.body.artifact.artifact_ref_id,
        },
    );
    assert.equal(rel.status, 201);

    const graph = await req(base, "GET", `/agent/project/${projectId}/graph`, corp, "corporate");
    assert.equal(graph.status, 200);
    assert.equal(graph.body.artifacts.length, 1);
    assert.ok(graph.body.relationships.length >= 2);

    const archived = await req(
        base,
        "POST",
        `/agent/project/${projectId}/archive`,
        corp,
        "corporate",
    );
    assert.equal(archived.status, 200);
    assert.equal(archived.body.project.state, "archived");

    const restored = await req(
        base,
        "POST",
        `/agent/project/${projectId}/restore`,
        corp,
        "corporate",
    );
    assert.equal(restored.status, 200);
    assert.equal(restored.body.project.state, "active");

    const patched = await req(base, "PATCH", `/agent/project/${projectId}`, corp, "corporate", {
        name: "CAD Lane v2",
    });
    assert.equal(patched.status, 200);
    assert.equal(patched.body.project.name, "CAD Lane v2");

    const deleted = await req(base, "DELETE", `/agent/project/${projectId}`, corp, "corporate");
    assert.equal(deleted.status, 200);
    assert.equal(deleted.body.project.state, "destroyed");
});

await check("foreign tenant cannot read project", async () => {
    const created = await req(base, "POST", `/agent/workspace/${wsId}/project`, corp, "corporate", {
        name: "Private",
    });
    assert.equal(created.status, 201);
    const got = await req(
        base,
        "GET",
        `/agent/project/${created.body.project.project_id}`,
        foreign,
        "corporate",
    );
    assert.equal(got.status, 404);
});

await check("reject arbitrary relationship type", async () => {
    const created = await req(base, "POST", `/agent/workspace/${wsId}/project`, corp, "corporate", {
        name: "Edges",
    });
    const bad = await req(
        base,
        "POST",
        `/agent/project/${created.body.project.project_id}/relationship`,
        corp,
        "corporate",
        {
            rel_type: "friends_with",
            from_kind: "project",
            from_id: created.body.project.project_id,
            to_kind: "project",
            to_id: created.body.project.project_id,
        },
    );
    assert.equal(bad.status, 400);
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
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* ignore */
}

if (failed > 0) {
    console.error(`workspace-projects.smoke FAILED (${failed})`);
    process.exit(1);
}
console.log("workspace-projects.smoke OK");
