/**
 * workspace-coordinators.test.mts — WR-8 Multi-Agent Coordination tests.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr8-"));
const prevEnv = {
    SHINRAI_DB_PATH: process.env.SHINRAI_DB_PATH,
    SHINRAI_FACTORY_DB_PATH: process.env.SHINRAI_FACTORY_DB_PATH,
    SHINRAI_WORKSPACE_RUNTIME: process.env.SHINRAI_WORKSPACE_RUNTIME,
    SUPABASE_JWT_SECRET: process.env.SUPABASE_JWT_SECRET,
    SHINRAI_MOAT_SECRET: process.env.SHINRAI_MOAT_SECRET,
    SIL_BASE_URL: process.env.SIL_BASE_URL,
    SIL_INTEL_TOKEN: process.env.SIL_INTEL_TOKEN,
};
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SHINRAI_WORKSPACE_RUNTIME = "1";
process.env.SUPABASE_JWT_SECRET = process.env.SUPABASE_JWT_SECRET || "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = process.env.SHINRAI_MOAT_SECRET || "b".repeat(48);
delete process.env.SIL_BASE_URL;
delete process.env.SIL_INTEL_TOKEN;

const {
    getWorkspaceLifecycle,
    getProjectLifecycle,
    getAgentLifecycle,
    getCoordinatorRuntime,
    getCoordinatorStore,
    canCoordinatorTransition,
    recoverCoordinatorsOnBoot,
    getTaskRegistry,
    WorkspaceError,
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

async function seedCoord() {
    _resetWorkspaceRuntimeForTests();
    const ws = await getWorkspaceLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "owner",
        title: "WR8",
    });
    const project = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "CoordProj",
    });
    const agentA = await getAgentLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Worker A",
    });
    const agentB = await getAgentLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: "Worker B",
    });
    const coordinator = await getCoordinatorRuntime().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        displayName: "Lead",
    });
    return { ws, project, agentA, agentB, coordinator };
}

function silFetch(): typeof fetch {
    return (async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/intel/v1/runs")) {
            return new Response(
                JSON.stringify({
                    ok: true,
                    run_id: "sil-coord-1",
                    status: "completed",
                    recipe_id: "chat.simple",
                }),
                { status: 200, headers: { "Content-Type": "application/json" } },
            );
        }
        if (url.includes("/events")) {
            return new Response(
                JSON.stringify({ events: [{ type: "token", text: "coord-ok" }] }),
                { status: 200, headers: { "Content-Type": "application/json" } },
            );
        }
        return new Response(JSON.stringify({ ok: false }), { status: 404 });
    }) as typeof fetch;
}

test("coordinator transition matrix", () => {
    assert.equal(canCoordinatorTransition("creating", "idle"), true);
    assert.equal(canCoordinatorTransition("idle", "coordinating"), true);
    assert.equal(canCoordinatorTransition("coordinating", "paused"), true);
    assert.equal(canCoordinatorTransition("paused", "coordinating"), true);
    assert.equal(canCoordinatorTransition("coordinating", "completed"), true);
    assert.equal(canCoordinatorTransition("coordinating", "cancelled"), true);
    assert.equal(canCoordinatorTransition("idle", "paused"), false);
    assert.equal(canCoordinatorTransition("completed", "coordinating"), false);
});

test("lifecycle: create → start → complete → destroy", async () => {
    const { coordinator } = await seedCoord();
    assert.equal(coordinator.state, "idle");

    const started = await getCoordinatorRuntime().start(
        "t1",
        "corporate",
        coordinator.coordinator_id,
        "owner",
    );
    assert.equal(started.coordinator.state, "coordinating");
    assert.ok(started.session.session_id);

    const completed = await getCoordinatorRuntime().complete(
        "t1",
        "corporate",
        coordinator.coordinator_id,
        "owner",
    );
    assert.equal(completed.state, "completed");

    const destroyed = await getCoordinatorRuntime().destroy(
        "t1",
        "corporate",
        coordinator.coordinator_id,
        "owner",
    );
    assert.equal(destroyed.state, "destroyed");
});

test("assignment: worker membership + project assignment (no dispatch)", async () => {
    const { coordinator, agentA, project } = await seedCoord();
    await getCoordinatorRuntime().start("t1", "corporate", coordinator.coordinator_id, "owner");

    const workerOnly = await getCoordinatorRuntime().assign({
        tenantId: "t1",
        product: "corporate",
        coordinatorId: coordinator.coordinator_id,
        principalId: "owner",
        agentId: agentA.agent_id,
        kind: "worker",
    });
    assert.ok(workerOnly.member.member_id);
    assert.equal(workerOnly.assignment, null);

    const projAsn = await getCoordinatorRuntime().assign({
        tenantId: "t1",
        product: "corporate",
        coordinatorId: coordinator.coordinator_id,
        principalId: "owner",
        agentId: agentA.agent_id,
        kind: "project",
        projectId: project.project_id,
    });
    assert.equal(projAsn.assignment?.kind, "project");
    assert.equal(projAsn.assignment?.state, "pending");
    assert.equal(projAsn.pipeline, null);

    const workers = getCoordinatorRuntime().listWorkers(
        "t1",
        "corporate",
        coordinator.coordinator_id,
    );
    assert.equal(workers.length, 1);
    assert.equal(workers[0].member.agent_id, agentA.agent_id);
});

test("dispatch: Coordinator → Scheduler → Pipeline → Worker", async () => {
    const { coordinator, agentA, project } = await seedCoord();
    await getCoordinatorRuntime().start("t1", "corporate", coordinator.coordinator_id, "owner");

    const out = await getCoordinatorRuntime().assign({
        tenantId: "t1",
        product: "corporate",
        coordinatorId: coordinator.coordinator_id,
        principalId: "owner",
        agentId: agentA.agent_id,
        kind: "recipe",
        projectId: project.project_id,
        recipeRef: "chat.simple",
        displayName: "Coord recipe",
        message: "hello",
        env: { SIL_BASE_URL: "http://sil.test", SIL_INTEL_TOKEN: "tok" },
        fetchImpl: silFetch(),
    });

    assert.equal(out.assignment?.state, "completed");
    assert.ok(out.assignment?.task_id);
    assert.ok(out.assignment?.pipeline_id);
    assert.equal(out.pipeline?.state, "completed");

    const task = getTaskRegistry().get("t1", "corporate", out.assignment!.task_id!);
    assert.equal(task?.state, "completed");
    assert.equal(task?.agent_id, agentA.agent_id);

    const resultRef = JSON.parse(out.assignment!.result_ref_json);
    assert.equal(resultRef.sil_run_id, "sil-coord-1");
    assert.ok(resultRef.pipeline_id);
    // Refs only — no duplicated inference payload.
    assert.equal(resultRef.events, undefined);
    assert.equal(resultRef.tokens, undefined);
});

test("progress aggregation across workers", async () => {
    const { coordinator, agentA, agentB, project } = await seedCoord();
    await getCoordinatorRuntime().start("t1", "corporate", coordinator.coordinator_id, "owner");

    await getCoordinatorRuntime().assign({
        tenantId: "t1",
        product: "corporate",
        coordinatorId: coordinator.coordinator_id,
        principalId: "owner",
        agentId: agentA.agent_id,
        kind: "recipe",
        projectId: project.project_id,
        recipeRef: "chat.simple",
        env: { SIL_BASE_URL: "http://sil.test", SIL_INTEL_TOKEN: "tok" },
        fetchImpl: silFetch(),
    });
    await getCoordinatorRuntime().assign({
        tenantId: "t1",
        product: "corporate",
        coordinatorId: coordinator.coordinator_id,
        principalId: "owner",
        agentId: agentB.agent_id,
        kind: "worker",
    });

    const progress = getCoordinatorRuntime().progress(
        "t1",
        "corporate",
        coordinator.coordinator_id,
    );
    assert.ok(progress.tasks.completed >= 1);
    assert.equal(progress.assignments.completed, 1);
    assert.equal(progress.workers.length, 2);
    assert.equal(progress.results.length, 1);
    assert.ok(progress.results[0].result_ref.pipeline_id);
});

test("cancellation propagates to assignments", async () => {
    const { coordinator, agentA, project } = await seedCoord();
    await getCoordinatorRuntime().start("t1", "corporate", coordinator.coordinator_id, "owner");

    await getCoordinatorRuntime().assign({
        tenantId: "t1",
        product: "corporate",
        coordinatorId: coordinator.coordinator_id,
        principalId: "owner",
        agentId: agentA.agent_id,
        kind: "project",
        projectId: project.project_id,
    });

    const cancelled = await getCoordinatorRuntime().cancel(
        "t1",
        "corporate",
        coordinator.coordinator_id,
        "owner",
    );
    assert.equal(cancelled.state, "cancelled");

    const asns = getCoordinatorRuntime().listAssignments(
        "t1",
        "corporate",
        coordinator.coordinator_id,
    );
    assert.ok(asns.every((a) => a.state === "cancelled"));

    const workers = getCoordinatorRuntime().listWorkers(
        "t1",
        "corporate",
        coordinator.coordinator_id,
    );
    assert.equal(workers.length, 0);
});

test("unassign emits membership removal", async () => {
    const { coordinator, agentA } = await seedCoord();
    await getCoordinatorRuntime().start("t1", "corporate", coordinator.coordinator_id, "owner");
    await getCoordinatorRuntime().assign({
        tenantId: "t1",
        product: "corporate",
        coordinatorId: coordinator.coordinator_id,
        principalId: "owner",
        agentId: agentA.agent_id,
        kind: "worker",
    });
    const out = await getCoordinatorRuntime().unassign({
        tenantId: "t1",
        product: "corporate",
        coordinatorId: coordinator.coordinator_id,
        principalId: "owner",
        agentId: agentA.agent_id,
    });
    assert.ok(out.member.unassigned_at);
    assert.equal(
        getCoordinatorRuntime().listWorkers("t1", "corporate", coordinator.coordinator_id).length,
        0,
    );
});

test("recovery: coordinating → paused; sticky assignment → failed; no auto-resume", async () => {
    const { coordinator, agentA, project } = await seedCoord();
    await getCoordinatorRuntime().start("t1", "corporate", coordinator.coordinator_id, "owner");

    // Simulate sticky assignment mid-flight.
    const store = getCoordinatorStore();
    const sessionId = store.get("t1", "corporate", coordinator.coordinator_id)!.active_session_id!;
    store.insertAssignment({
        assignment_id: "asn_sticky_test_000000000001",
        coordinator_id: coordinator.coordinator_id,
        session_id: sessionId,
        agent_id: agentA.agent_id,
        workspace_id: coordinator.workspace_id,
        project_id: project.project_id,
        tenant_id: "t1",
        product: "corporate",
        kind: "task",
        task_id: null,
        recipe_ref: "chat.simple",
        tool_ref: null,
        pipeline_id: null,
        state: "running",
        result_ref_json: "{}",
        metadata_json: "{}",
        fail_reason: null,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        completed_at: null,
    });

    const n = recoverCoordinatorsOnBoot();
    assert.ok(n >= 2);

    const recovered = getCoordinatorRuntime().get(
        "t1",
        "corporate",
        coordinator.coordinator_id,
    );
    assert.equal(recovered?.state, "paused");

    const asn = store.getAssignment("t1", "corporate", "asn_sticky_test_000000000001");
    assert.equal(asn?.state, "failed");
    assert.equal(asn?.fail_reason, "boot_recovery_no_auto_resume");
});

test("concurrency: parallel assign under lock stays consistent", async () => {
    const { coordinator, agentA, agentB, project } = await seedCoord();
    await getCoordinatorRuntime().start("t1", "corporate", coordinator.coordinator_id, "owner");

    const env = { SIL_BASE_URL: "http://sil.test", SIL_INTEL_TOKEN: "tok" };
    const [a, b] = await Promise.all([
        getCoordinatorRuntime().assign({
            tenantId: "t1",
            product: "corporate",
            coordinatorId: coordinator.coordinator_id,
            principalId: "owner",
            agentId: agentA.agent_id,
            kind: "recipe",
            projectId: project.project_id,
            recipeRef: "chat.simple",
            displayName: "A",
            env,
            fetchImpl: silFetch(),
        }),
        getCoordinatorRuntime().assign({
            tenantId: "t1",
            product: "corporate",
            coordinatorId: coordinator.coordinator_id,
            principalId: "owner",
            agentId: agentB.agent_id,
            kind: "recipe",
            projectId: project.project_id,
            recipeRef: "chat.simple",
            displayName: "B",
            env,
            fetchImpl: silFetch(),
        }),
    ]);

    assert.equal(a.assignment?.state, "completed");
    assert.equal(b.assignment?.state, "completed");
    assert.notEqual(a.assignment?.assignment_id, b.assignment?.assignment_id);

    const workers = getCoordinatorRuntime().listWorkers(
        "t1",
        "corporate",
        coordinator.coordinator_id,
    );
    assert.equal(workers.length, 2);
});

test("architecture fence: no dynamic agent spawn on assign", async () => {
    const { coordinator, project } = await seedCoord();
    await getCoordinatorRuntime().start("t1", "corporate", coordinator.coordinator_id, "owner");

    await assert.rejects(
        () =>
            getCoordinatorRuntime().assign({
                tenantId: "t1",
                product: "corporate",
                coordinatorId: coordinator.coordinator_id,
                principalId: "owner",
                agentId: "agt_does_not_exist_xxxxxxxxxxxx",
                kind: "worker",
            }),
        (err: unknown) => err instanceof WorkspaceError && err.code === "not_found",
    );

    // Foreign-project agent rejected for work assign.
    const otherProj = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: coordinator.workspace_id,
        ownerPrincipalId: "owner",
        name: "Other",
    });
    const foreign = await getAgentLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        projectId: otherProj.project_id,
        ownerPrincipalId: "owner",
        displayName: "Foreign",
    });
    await assert.rejects(
        () =>
            getCoordinatorRuntime().assign({
                tenantId: "t1",
                product: "corporate",
                coordinatorId: coordinator.coordinator_id,
                principalId: "owner",
                agentId: foreign.agent_id,
                kind: "recipe",
                projectId: project.project_id,
                recipeRef: "chat.simple",
                env: { SIL_BASE_URL: "http://sil.test", SIL_INTEL_TOKEN: "tok" },
                fetchImpl: silFetch(),
            }),
        (err: unknown) => err instanceof WorkspaceError && err.code === "invalid_agent",
    );
});

test("audit append-only trail", async () => {
    const { coordinator, agentA } = await seedCoord();
    await getCoordinatorRuntime().start("t1", "corporate", coordinator.coordinator_id, "owner");
    await getCoordinatorRuntime().assign({
        tenantId: "t1",
        product: "corporate",
        coordinatorId: coordinator.coordinator_id,
        principalId: "owner",
        agentId: agentA.agent_id,
        kind: "worker",
    });
    await getCoordinatorRuntime().complete(
        "t1",
        "corporate",
        coordinator.coordinator_id,
        "owner",
    );

    const audits = getCoordinatorStore().listAudit(
        "t1",
        "corporate",
        coordinator.coordinator_id,
    );
    const actions = audits.map((a) => a.action);
    assert.ok(actions.includes("created"));
    assert.ok(actions.includes("started"));
    assert.ok(actions.includes("worker_assigned"));
    assert.ok(actions.includes("completed"));
});
