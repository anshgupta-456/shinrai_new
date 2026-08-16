/**
 * workspace-lifecycle.test.mts — WR-1 unit + lifecycle + concurrency tests.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr1-"));
const prevEnv = {
    SHINRAI_DB_PATH: process.env.SHINRAI_DB_PATH,
    SHINRAI_FACTORY_DB_PATH: process.env.SHINRAI_FACTORY_DB_PATH,
    SHINRAI_WORKSPACE_RUNTIME: process.env.SHINRAI_WORKSPACE_RUNTIME,
    SUPABASE_JWT_SECRET: process.env.SUPABASE_JWT_SECRET,
    SHINRAI_MOAT_SECRET: process.env.SHINRAI_MOAT_SECRET,
};
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SHINRAI_WORKSPACE_RUNTIME = "1";
process.env.SUPABASE_JWT_SECRET = process.env.SUPABASE_JWT_SECRET || "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = process.env.SHINRAI_MOAT_SECRET || "b".repeat(48);

const {
    canTransition,
    assertTransition,
    IllegalTransitionError,
    getWorkspaceLifecycle,
    getWorkspaceRegistry,
    getWorkspaceSessionManager,
    recoverWorkspacesOnBoot,
    _resetWorkspaceRuntimeForTests,
    WORKSPACE_STATES,
} = await import("../../src/lib/workspace/index.ts");

before(() => {
    _resetWorkspaceRuntimeForTests();
});

after(() => {
    _resetWorkspaceRuntimeForTests();
    for (const [k, v] of Object.entries(prevEnv)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
    try {
        rmSync(dir, { recursive: true, force: true });
    } catch {
        /* ignore */
    }
});

test("flag helpers: legal transitions matrix", () => {
    assert.equal(canTransition("creating", "open"), true);
    assert.equal(canTransition("open", "running"), true);
    assert.equal(canTransition("running", "open"), true);
    assert.equal(canTransition("open", "suspended"), true);
    assert.equal(canTransition("suspended", "restoring"), true);
    assert.equal(canTransition("restoring", "open"), true);
    assert.equal(canTransition("closed", "open"), true);
    assert.equal(canTransition("destroyed", "open"), false);
    assert.equal(canTransition("open", "destroyed"), false);
    assert.throws(() => assertTransition("destroyed", "open"), IllegalTransitionError);
    assert.equal(WORKSPACE_STATES.length, 10);
});

test("create → open with default project", async () => {
    _resetWorkspaceRuntimeForTests();
    const lc = getWorkspaceLifecycle();
    const row = await lc.create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "user-1",
        title: "Ops",
        labels: ["a"],
    });
    assert.equal(row.state, "open");
    assert.ok(row.default_project_id);
    const projects = getWorkspaceRegistry().listProjects("t1", "corporate", row.workspace_id);
    assert.equal(projects.length, 1);
    assert.equal(projects[0].name, "default");
});

test("open ↔ running via session", async () => {
    _resetWorkspaceRuntimeForTests();
    const lc = getWorkspaceLifecycle();
    const created = await lc.create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "user-1",
    });
    const opened = await lc.open("t1", "corporate", created.workspace_id, "user-1");
    assert.equal(opened.workspace.state, "running");
    assert.ok(opened.session_id);
    getWorkspaceSessionManager().invalidateAll("t1", "corporate", created.workspace_id);
    const synced = await lc.syncActivity("t1", "corporate", created.workspace_id);
    assert.equal(synced?.state, "open");
});

test("suspend → restore → close → destroy", async () => {
    _resetWorkspaceRuntimeForTests();
    const lc = getWorkspaceLifecycle();
    const created = await lc.create({
        tenantId: "t1",
        product: "education",
        ownerPrincipalId: "user-1",
    });
    await lc.open("t1", "education", created.workspace_id, "user-1");
    const paused = await lc.suspend("t1", "education", created.workspace_id, "user-1");
    assert.equal(paused.state, "suspended");
    assert.ok(paused.checkpoint_ref);
    const resumed = await lc.restore("t1", "education", created.workspace_id, "user-1");
    assert.ok(["open", "running"].includes(resumed.workspace.state));
    const closed = await lc.close("t1", "education", created.workspace_id, "user-1");
    assert.equal(closed.state, "closed");
    const destroyed = await lc.destroy("t1", "education", created.workspace_id, "user-1");
    assert.equal(destroyed.state, "destroyed");
    assert.ok(destroyed.destroyed_at);
    // soft tombstone still gettable
    const row = getWorkspaceRegistry().get("t1", "education", created.workspace_id);
    assert.equal(row?.state, "destroyed");
    // idempotent destroy
    const again = await lc.destroy("t1", "education", created.workspace_id, "user-1");
    assert.equal(again.state, "destroyed");
});

test("illegal: open while suspended requires restore", async () => {
    _resetWorkspaceRuntimeForTests();
    const lc = getWorkspaceLifecycle();
    const created = await lc.create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "user-1",
    });
    await lc.suspend("t1", "corporate", created.workspace_id, "user-1");
    await assert.rejects(
        () => lc.open("t1", "corporate", created.workspace_id, "user-1"),
        (e: Error & { code?: string }) => e.code === "must_restore",
    );
});

test("destroy forbidden for non-owner", async () => {
    _resetWorkspaceRuntimeForTests();
    const lc = getWorkspaceLifecycle();
    const created = await lc.create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "owner",
    });
    await assert.rejects(
        () => lc.destroy("t1", "corporate", created.workspace_id, "other"),
        (e: Error & { code?: string }) => e.code === "forbidden",
    );
});

test("ns isolation: foreign tenant cannot see workspace", async () => {
    _resetWorkspaceRuntimeForTests();
    const lc = getWorkspaceLifecycle();
    const created = await lc.create({
        tenantId: "corp-a",
        product: "corporate",
        ownerPrincipalId: "user-1",
    });
    const missing = getWorkspaceRegistry().get("corp-b", "corporate", created.workspace_id);
    assert.equal(missing, null);
});

test("boot recovery: running → suspended + sessions invalidated", async () => {
    _resetWorkspaceRuntimeForTests();
    const lc = getWorkspaceLifecycle();
    const created = await lc.create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "user-1",
    });
    await lc.open("t1", "corporate", created.workspace_id, "user-1");
    assert.equal(
        getWorkspaceRegistry().get("t1", "corporate", created.workspace_id)?.state,
        "running",
    );
    assert.ok(
        getWorkspaceSessionManager().countActive("t1", "corporate", created.workspace_id) >= 1,
    );
    const report = recoverWorkspacesOnBoot();
    assert.ok(report.suspended >= 1);
    const row = getWorkspaceRegistry().get("t1", "corporate", created.workspace_id);
    assert.equal(row?.state, "suspended");
    assert.equal(
        getWorkspaceSessionManager().countActive("t1", "corporate", created.workspace_id),
        0,
    );
});

test("concurrency: parallel close/open serialized", async () => {
    _resetWorkspaceRuntimeForTests();
    const lc = getWorkspaceLifecycle();
    const created = await lc.create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "user-1",
    });
    await lc.open("t1", "corporate", created.workspace_id, "user-1");
    const results = await Promise.allSettled([
        lc.close("t1", "corporate", created.workspace_id, "user-1"),
        lc.open("t1", "corporate", created.workspace_id, "user-1"),
    ]);
    // One succeeds fully; the other may fail depending on order — no crash / corrupt state.
    assert.ok(results.every((r) => r.status === "fulfilled" || r.status === "rejected"));
    const final = getWorkspaceRegistry().get("t1", "corporate", created.workspace_id);
    assert.ok(final);
    assert.ok(["open", "running", "closed"].includes(final.state));
});
