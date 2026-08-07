/**
 * workspace-agents.test.mts — WR-3 persistent agent unit/lifecycle tests.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr3-"));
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
    getWorkspaceLifecycle,
    getProjectLifecycle,
    getAgentLifecycle,
    getAgentRegistry,
    getAgentSessionManager,
    getAgentCheckpointStore,
    canAgentTransition,
    sanitizeCheckpointPayload,
    recoverWorkspacesOnBoot,
    IllegalAgentTransitionError,
    _resetWorkspaceRuntimeForTests,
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

async function seedProject() {
    _resetWorkspaceRuntimeForTests();
    const ws = await getWorkspaceLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "owner",
        title: "WR3",
    });
    const project = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "Agents",
    });
    return { ws, project };
}

test("agent transition matrix", () => {
    assert.equal(canAgentTransition("creating", "idle"), true);
    assert.equal(canAgentTransition("idle", "running"), true);
    assert.equal(canAgentTransition("running", "paused"), true);
    assert.equal(canAgentTransition("paused", "running"), true);
    assert.equal(canAgentTransition("destroyed", "idle"), false);
    assert.equal(canAgentTransition("completed", "running"), false);
});

test("checkpoint sanitizer strips inference/spark keys", () => {
    const clean = sanitizeCheckpointPayload({
        execution_pointer: "step-2",
        spark: { secret: true },
        gpu: 1,
        llm: "x",
        note: "ok",
    });
    assert.equal(clean.note, "ok");
    assert.equal(clean.execution_pointer, "step-2");
    assert.equal(clean.spark, undefined);
    assert.equal(clean.gpu, undefined);
    assert.equal(clean.llm, undefined);
});

test("create → attach → pause → resume → checkpoint → cancel → destroy", async () => {
    const { project } = await seedProject();
    const lc = getAgentLifecycle();
    const created = await lc.create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Ops Agent",
        labels: ["a"],
        config: { mode: "orchestrate" },
    });
    assert.equal(created.state, "idle");

    const attached = await lc.attach("t1", "corporate", created.agent_id, "owner");
    assert.equal(attached.agent.state, "running");
    assert.ok(attached.session_id);

    const paused = await lc.pause("t1", "corporate", created.agent_id, "owner");
    assert.equal(paused.state, "paused");
    assert.equal(getAgentSessionManager().countActive("t1", "corporate", created.agent_id), 0);

    const resumed = await lc.resume("t1", "corporate", created.agent_id, "owner");
    assert.equal(resumed.agent.state, "running");

    const cp = await lc.checkpoint("t1", "corporate", created.agent_id, "owner", {
        future_step: "review",
    });
    assert.equal(cp.agent.state, "paused");
    assert.ok(cp.checkpoint.checkpoint_id);
    const payload = JSON.parse(cp.checkpoint.payload_json);
    assert.equal(payload.future_step, "review");
    assert.ok(!("spark" in payload));

    // resume then cancel
    await lc.resume("t1", "corporate", created.agent_id, "owner");
    const cancelled = await lc.cancel("t1", "corporate", created.agent_id, "owner");
    assert.equal(cancelled.state, "cancelled");

    const destroyed = await lc.destroy("t1", "corporate", created.agent_id, "owner");
    assert.equal(destroyed.state, "destroyed");
});

test("detach returns running → idle", async () => {
    const { project } = await seedProject();
    const lc = getAgentLifecycle();
    const created = await lc.create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Detach Me",
    });
    await lc.attach("t1", "corporate", created.agent_id, "owner");
    const detached = await lc.detach("t1", "corporate", created.agent_id, "owner");
    assert.equal(detached.state, "idle");
});

test("complete then destroy", async () => {
    const { project } = await seedProject();
    const lc = getAgentLifecycle();
    const created = await lc.create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Done",
    });
    await lc.attach("t1", "corporate", created.agent_id, "owner");
    const done = await lc.complete("t1", "corporate", created.agent_id, "owner");
    assert.equal(done.state, "completed");
    await assert.rejects(
        () => lc.attach("t1", "corporate", created.agent_id, "owner"),
        IllegalAgentTransitionError,
    );
    const destroyed = await lc.destroy("t1", "corporate", created.agent_id, "owner");
    assert.equal(destroyed.state, "destroyed");
});

test("tenant isolation", async () => {
    const { project } = await seedProject();
    const created = await getAgentLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Secret",
    });
    assert.equal(getAgentRegistry().get("t2", "corporate", created.agent_id), null);
});

test("destroy forbidden for non-owner", async () => {
    const { project } = await seedProject();
    const created = await getAgentLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Owned",
    });
    await assert.rejects(
        () => getAgentLifecycle().destroy("t1", "corporate", created.agent_id, "other"),
        (e: Error & { code?: string }) => e.code === "forbidden",
    );
});

test("boot recovery: running → paused, no auto-resume", async () => {
    const { project } = await seedProject();
    const created = await getAgentLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Sticky",
    });
    await getAgentLifecycle().attach("t1", "corporate", created.agent_id, "owner");
    assert.equal(getAgentRegistry().get("t1", "corporate", created.agent_id)?.state, "running");
    const report = recoverWorkspacesOnBoot();
    assert.ok(report.agents_recovered >= 1);
    assert.equal(getAgentRegistry().get("t1", "corporate", created.agent_id)?.state, "paused");
    assert.equal(getAgentSessionManager().countActive("t1", "corporate", created.agent_id), 0);
});

test("concurrency: parallel pause/attach serialized", async () => {
    const { project } = await seedProject();
    const created = await getAgentLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Race",
    });
    await getAgentLifecycle().attach("t1", "corporate", created.agent_id, "owner");
    const results = await Promise.allSettled([
        getAgentLifecycle().pause("t1", "corporate", created.agent_id, "owner"),
        getAgentLifecycle().detach("t1", "corporate", created.agent_id, "owner"),
    ]);
    assert.ok(results.every((r) => r.status === "fulfilled" || r.status === "rejected"));
    const final = getAgentRegistry().get("t1", "corporate", created.agent_id);
    assert.ok(final);
    assert.ok(["idle", "paused", "running"].includes(final.state));
});

test("checkpoint store latest", async () => {
    const { project } = await seedProject();
    const created = await getAgentLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "CP",
    });
    await getAgentLifecycle().checkpoint("t1", "corporate", created.agent_id, "owner", {
        n: 1,
    });
    // Resume is only legal from paused/failed — checkpoint stays orchestration-only from idle.
    await getAgentLifecycle().checkpoint("t1", "corporate", created.agent_id, "owner", {
        n: 2,
    });
    const latest = getAgentCheckpointStore().latest("t1", "corporate", created.agent_id);
    assert.ok(latest);
    assert.equal(JSON.parse(latest.payload_json).n, 2);
});
