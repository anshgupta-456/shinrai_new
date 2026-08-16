/**
 * workspace-scheduler.test.mts — WR-4 orchestration scheduler tests.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr4-"));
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
    getWorkspaceScheduler,
    getTaskRegistry,
    canTaskTransition,
    sanitizeTaskMetadata,
    recoverWorkspacesOnBoot,
    IllegalTaskTransitionError,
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
        title: "WR4",
    });
    const project = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "Sched",
    });
    return { ws, project };
}

test("task transition matrix", () => {
    assert.equal(canTaskTransition("queued", "running"), true);
    assert.equal(canTaskTransition("queued", "waiting"), true);
    assert.equal(canTaskTransition("running", "retry_wait"), true);
    assert.equal(canTaskTransition("running", "completed"), true);
    assert.equal(canTaskTransition("paused", "queued"), true);
    assert.equal(canTaskTransition("completed", "running"), false);
    assert.equal(canTaskTransition("cancelled", "queued"), false);
    assert.equal(canTaskTransition("failed", "queued"), true);
});

test("sanitizeTaskMetadata strips inference keys", () => {
    const out = sanitizeTaskMetadata({
        step: "ocr",
        spark: { gpu: 1 },
        llm: "x",
        ok: true,
    });
    assert.deepEqual(out, { step: "ocr", ok: true });
});

test("create → start → complete", async () => {
    const { project } = await seedProject();
    const task = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "OCR",
        recipeRef: "ocr_v1",
        toolRef: "ocr_tool",
        priority: 10,
        background: true,
    });
    assert.equal(task.state, "queued");
    assert.equal(task.background, 1);
    const started = await getWorkspaceScheduler().start(
        "t1",
        "corporate",
        task.task_id,
        "owner",
    );
    assert.equal(started.state, "running");
    const done = await getWorkspaceScheduler().complete(
        "t1",
        "corporate",
        task.task_id,
        "owner",
    );
    assert.equal(done.state, "completed");
});

test("deterministic dependency chain OCR → Extract → Retrieve", async () => {
    const { project } = await seedProject();
    const ocr = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "OCR",
        priority: 30,
    });
    const extract = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Extract",
        priority: 20,
        dependsOn: [ocr.task_id],
    });
    const retrieve = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Retrieve",
        priority: 10,
        dependsOn: [extract.task_id],
    });
    assert.equal(extract.state, "waiting");
    assert.equal(retrieve.state, "waiting");

    await getWorkspaceScheduler().start("t1", "corporate", ocr.task_id, "owner");
    await getWorkspaceScheduler().complete("t1", "corporate", ocr.task_id, "owner");
    const extract2 = getTaskRegistry().get("t1", "corporate", extract.task_id);
    assert.equal(extract2?.state, "queued");

    await getWorkspaceScheduler().start("t1", "corporate", extract.task_id, "owner");
    await getWorkspaceScheduler().complete("t1", "corporate", extract.task_id, "owner");
    const retrieve2 = getTaskRegistry().get("t1", "corporate", retrieve.task_id);
    assert.equal(retrieve2?.state, "queued");
});

test("priority queue: higher priority dequeues first", async () => {
    const { ws, project } = await seedProject();
    const low = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "low",
        priority: 1,
    });
    const high = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "high",
        priority: 100,
    });
    void low;
    const next = await getWorkspaceScheduler().dequeueNext(
        "t1",
        "corporate",
        ws.workspace_id,
        "owner",
    );
    assert.ok(next);
    assert.equal(next.task_id, high.task_id);
    assert.equal(next.state, "running");
});

test("pause / resume", async () => {
    const { project } = await seedProject();
    const task = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "P",
    });
    await getWorkspaceScheduler().start("t1", "corporate", task.task_id, "owner");
    const paused = await getWorkspaceScheduler().pause(
        "t1",
        "corporate",
        task.task_id,
        "owner",
    );
    assert.equal(paused.state, "paused");
    const resumed = await getWorkspaceScheduler().resume(
        "t1",
        "corporate",
        task.task_id,
        "owner",
    );
    assert.equal(resumed.state, "queued");
});

test("retry → retry_wait then fail at max", async () => {
    const { project } = await seedProject();
    const task = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "R",
        maxRetries: 1,
    });
    await getWorkspaceScheduler().start("t1", "corporate", task.task_id, "owner");
    const retrying = await getWorkspaceScheduler().fail(
        "t1",
        "corporate",
        task.task_id,
        "owner",
        "timeout",
        { backoff: { delay_ms: 1000 } },
    );
    assert.equal(retrying.state, "retry_wait");
    assert.equal(retrying.retry_count, 1);
    const requeued = await getWorkspaceScheduler().requeueFromRetry(
        "t1",
        "corporate",
        task.task_id,
        "owner",
    );
    assert.equal(requeued.state, "queued");
    await getWorkspaceScheduler().start("t1", "corporate", task.task_id, "owner");
    const failed = await getWorkspaceScheduler().fail(
        "t1",
        "corporate",
        task.task_id,
        "owner",
        "timeout again",
    );
    assert.equal(failed.state, "failed");
    assert.equal(failed.retry_count, 2);
});

test("cancel from queued", async () => {
    const { project } = await seedProject();
    const task = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "C",
    });
    const cancelled = await getWorkspaceScheduler().cancel(
        "t1",
        "corporate",
        task.task_id,
        "owner",
    );
    assert.equal(cancelled.state, "cancelled");
    await assert.rejects(
        () => getWorkspaceScheduler().start("t1", "corporate", task.task_id, "owner"),
        (err: unknown) => err instanceof IllegalTaskTransitionError,
    );
});

test("boot recovery: running → paused, queued preserved", async () => {
    const { project } = await seedProject();
    const queued = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Q",
    });
    const running = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Run",
        priority: 5,
    });
    await getWorkspaceScheduler().start("t1", "corporate", running.task_id, "owner");
    // Simulate sticky DB state across process by resetting singletons then recovering.
    _resetWorkspaceRuntimeForTests();
    const report = recoverWorkspacesOnBoot();
    assert.ok(report.tasks_recovered >= 1);
    const q = getTaskRegistry().get("t1", "corporate", queued.task_id);
    const r = getTaskRegistry().get("t1", "corporate", running.task_id);
    assert.equal(q?.state, "queued");
    assert.equal(r?.state, "paused");
});

test("concurrency: parallel pause/start serialized", async () => {
    const { project } = await seedProject();
    const task = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Race",
    });
    await getWorkspaceScheduler().start("t1", "corporate", task.task_id, "owner");
    const results = await Promise.allSettled([
        getWorkspaceScheduler().pause("t1", "corporate", task.task_id, "owner"),
        getWorkspaceScheduler().complete("t1", "corporate", task.task_id, "owner"),
    ]);
    assert.ok(results.every((r) => r.status === "fulfilled" || r.status === "rejected"));
    const final = getTaskRegistry().get("t1", "corporate", task.task_id);
    assert.ok(final);
    assert.ok(["paused", "completed", "running"].includes(final.state));
});

test("agent binding on task", async () => {
    const { project } = await seedProject();
    const agent = await getAgentLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "AgentA",
    });
    const task = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Bound",
        agentId: agent.agent_id,
        recipeRef: "recipe_x",
    });
    assert.equal(task.agent_id, agent.agent_id);
    assert.equal(task.recipe_ref, "recipe_x");
});

test("dead task detection", async () => {
    const { ws, project } = await seedProject();
    const task = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Dead",
    });
    await getWorkspaceScheduler().start("t1", "corporate", task.task_id, "owner");
    getTaskRegistry().setState("t1", "corporate", task.task_id, "running", {
        last_activity_at: new Date(Date.now() - 60 * 60 * 1000).toISOString(),
    });
    const dead = getWorkspaceScheduler().detectDeadTasks(
        "t1",
        "corporate",
        ws.workspace_id,
        1000,
    );
    assert.equal(dead.length, 1);
    assert.equal(dead[0].task_id, task.task_id);
});
