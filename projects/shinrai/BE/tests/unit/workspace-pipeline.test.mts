/**
 * workspace-pipeline.test.mts — WR-7 Execution Pipeline e2e chain tests.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Proves: Task → Recipe → Tool Runtime → ToolPort → SIL → Scheduler complete.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr7-"));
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
    getWorkspaceScheduler,
    getTaskRegistry,
    getRecipeRunStore,
    getToolInvocationStore,
    getExecutionPipeline,
    getPipelineStore,
    canPipelineTransition,
    recoverPipelinesOnBoot,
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

async function seedTask(opts: {
    recipeRef: string;
    toolRef?: string | null;
    displayName?: string;
}) {
    _resetWorkspaceRuntimeForTests();
    const ws = await getWorkspaceLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "owner",
        title: "WR7",
    });
    const project = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "Pipeline",
    });
    const task = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: opts.displayName ?? "Pipeline task",
        recipeRef: opts.recipeRef,
        toolRef: opts.toolRef ?? null,
    });
    return { ws, project, task };
}

function silFetch(opts?: { expectTool?: string; expectRecipe?: string }): typeof fetch {
    return (async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/intel/v1/runs")) {
            const body = JSON.parse(String(init?.body ?? "{}")) as {
                ingress?: { mode_flags?: Record<string, unknown> };
            };
            if (opts?.expectTool) {
                assert.equal(body.ingress?.mode_flags?.tool_ref, opts.expectTool);
                assert.equal(body.ingress?.mode_flags?.toolport, true);
            }
            if (opts?.expectRecipe) {
                assert.equal(body.ingress?.mode_flags?.recipe_id, opts.expectRecipe);
            }
            return new Response(
                JSON.stringify({
                    ok: true,
                    run_id: "sil-pipe-1",
                    status: "completed",
                    recipe_id: opts?.expectRecipe ?? "chat.simple",
                }),
                { status: 200, headers: { "Content-Type": "application/json" } },
            );
        }
        if (url.includes("/events")) {
            return new Response(
                JSON.stringify({ events: [{ type: "token", text: "pipeline-ok" }] }),
                { status: 200, headers: { "Content-Type": "application/json" } },
            );
        }
        return new Response(JSON.stringify({ ok: false }), { status: 404 });
    }) as typeof fetch;
}

test("pipeline transition matrix", () => {
    assert.equal(canPipelineTransition("pending", "scheduling"), true);
    assert.equal(canPipelineTransition("scheduling", "recipe"), true);
    assert.equal(canPipelineTransition("recipe", "tools"), true);
    assert.equal(canPipelineTransition("tools", "completing"), true);
    assert.equal(canPipelineTransition("completing", "completed"), true);
    assert.equal(canPipelineTransition("completed", "failed"), false);
});

test("e2e: Task → Recipe → Tool → ToolPort → SIL → Scheduler complete", async () => {
    const { task } = await seedTask({
        recipeRef: "ocr.extract_v1",
        toolRef: "ocr",
        displayName: "OCR pipeline",
    });
    const env = { SIL_BASE_URL: "http://sil.test", SIL_INTEL_TOKEN: "tok" };
    const out = await getExecutionPipeline().run({
        tenantId: "t1",
        product: "corporate",
        taskId: task.task_id,
        principalId: "owner",
        message: "extract text",
        env,
        fetchImpl: silFetch({ expectTool: "ocr", expectRecipe: "ocr.extract_v1" }),
    });

    assert.equal(out.pipeline.state, "completed");
    assert.ok(out.recipe_run_id);
    assert.ok(out.tool_invocation_id);
    assert.equal(out.sil_run_id, "sil-pipe-1");

    const taskDone = getTaskRegistry().get("t1", "corporate", task.task_id);
    assert.equal(taskDone?.state, "completed");

    const recipe = getRecipeRunStore().get("t1", "corporate", out.recipe_run_id!);
    assert.equal(recipe?.state, "completed");
    assert.equal(recipe?.sil_run_id, "sil-pipe-1");

    const tool = getToolInvocationStore().get("t1", "corporate", out.tool_invocation_id!);
    assert.equal(tool?.state, "completed");
    assert.equal(tool?.tool_ref, "ocr");
    assert.equal(tool?.sil_run_id, "sil-pipe-1");

    const audits = getExecutionPipeline().listAudit("t1", "corporate", out.pipeline.pipeline_id);
    const actions = audits.map((a) => a.action);
    assert.ok(actions.includes("scheduling"));
    assert.ok(actions.includes("recipe_delegated"));
    assert.ok(actions.includes("tool_callback"));
    assert.ok(actions.includes("scheduler_complete"));
    assert.ok(actions.includes("completed"));

    const ctx = JSON.parse(out.pipeline.context_json);
    assert.deepEqual(ctx.chain, [
        "scheduler",
        "recipe",
        "tool_runtime",
        "toolport",
        "sil",
        "spark",
    ]);
});

test("e2e: recipe-only path (no tool_ref) still completes scheduler via SIL", async () => {
    const { task } = await seedTask({
        recipeRef: "chat.simple",
        toolRef: null,
        displayName: "Chat pipeline",
    });
    const out = await getExecutionPipeline().run({
        tenantId: "t1",
        product: "corporate",
        taskId: task.task_id,
        principalId: "owner",
        message: "hello",
        env: { SIL_BASE_URL: "http://sil.test", SIL_INTEL_TOKEN: "tok" },
        fetchImpl: silFetch({ expectRecipe: "chat.simple" }),
    });
    assert.equal(out.pipeline.state, "completed");
    assert.ok(out.recipe_run_id);
    assert.equal(out.tool_invocation_id, null);
    assert.equal(out.sil_run_id, "sil-pipe-1");
    assert.equal(getTaskRegistry().get("t1", "corporate", task.task_id)?.state, "completed");
    const ctx = JSON.parse(out.pipeline.context_json);
    assert.deepEqual(ctx.chain, ["scheduler", "recipe", "toolport", "sil", "spark"]);
});

test("pipeline fail-closed when SIL unset", async () => {
    const { task } = await seedTask({ recipeRef: "chat.simple" });
    await assert.rejects(
        () =>
            getExecutionPipeline().run({
                tenantId: "t1",
                product: "corporate",
                taskId: task.task_id,
                principalId: "owner",
                message: "x",
                env: {},
            }),
        (e: unknown) => e instanceof WorkspaceError && e.code === "sil_unavailable",
    );
});

test("unified cancel + boot recovery", async () => {
    const { task, ws, project } = await seedTask({
        recipeRef: "chat.simple",
        displayName: "Sticky",
    });
    const store = getPipelineStore();
    const now = new Date().toISOString();
    store.insert({
        pipeline_id: "pipe_sticky1",
        task_id: task.task_id,
        workspace_id: ws.workspace_id,
        project_id: project.project_id,
        tenant_id: "t1",
        product: "corporate",
        agent_id: null,
        state: "tools",
        recipe_run_id: null,
        tool_invocation_id: null,
        sil_run_id: null,
        context_json: "{}",
        progress_json: "{}",
        result_json: "{}",
        fail_reason: null,
        requested_by: "owner",
        created_at: now,
        updated_at: now,
        completed_at: null,
    });
    const cancelled = await getExecutionPipeline().cancel(
        "t1",
        "corporate",
        "pipe_sticky1",
        "owner",
    );
    assert.equal(cancelled.state, "cancelled");

    store.insert({
        pipeline_id: "pipe_sticky2",
        task_id: task.task_id,
        workspace_id: ws.workspace_id,
        project_id: project.project_id,
        tenant_id: "t1",
        product: "corporate",
        agent_id: null,
        state: "recipe",
        recipe_run_id: null,
        tool_invocation_id: null,
        sil_run_id: null,
        context_json: "{}",
        progress_json: "{}",
        result_json: "{}",
        fail_reason: null,
        requested_by: "owner",
        created_at: now,
        updated_at: now,
        completed_at: null,
    });
    const n = recoverPipelinesOnBoot();
    assert.ok(n >= 1);
    const recovered = store.get("t1", "corporate", "pipe_sticky2");
    assert.equal(recovered?.state, "failed");
    assert.equal(recovered?.fail_reason, "boot_recovery_no_auto_resume");
});
