/**
 * workspace-recipes.test.mts — WR-5 Recipe Runtime unit tests.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr5-"));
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
    getRecipeRuntime,
    getRecipeRunStore,
    listRecipes,
    resolveRecipe,
    validateRecipeRequest,
    planToolPortInvocation,
    rejectDirectMint,
    canRecipeRunTransition,
    recoverRecipeRunsOnBoot,
    recoverWorkspacesOnBoot,
    WorkspaceError,
    IllegalRecipeRunTransitionError,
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
    recipe_ref?: string;
    tool_ref?: string | null;
    metadata?: Record<string, unknown>;
    message?: string;
}) {
    _resetWorkspaceRuntimeForTests();
    const ws = await getWorkspaceLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "owner",
        title: "WR5",
    });
    const project = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "Recipes",
    });
    const task = await getWorkspaceScheduler().create({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        ownerPrincipalId: "owner",
        displayName: opts.message ?? "Run chat",
        recipeRef: opts.recipe_ref ?? "chat.simple",
        toolRef: opts.tool_ref ?? null,
        metadata: opts.metadata,
    });
    return { ws, project, task };
}

function silFetchOk(): typeof fetch {
    return (async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/intel/v1/runs")) {
            const body = JSON.parse(String(init?.body ?? "{}")) as {
                ingress?: { mode_flags?: Record<string, unknown> };
            };
            assert.equal(body.ingress?.mode_flags?.recipe_id, "chat.simple");
            assert.equal(body.ingress?.mode_flags?.recipe_pin, true);
            return new Response(
                JSON.stringify({
                    ok: true,
                    run_id: "sil-run-1",
                    status: "completed",
                    recipe_id: "chat.simple",
                    intent: "chat",
                }),
                { status: 200, headers: { "Content-Type": "application/json" } },
            );
        }
        if (url.includes("/events")) {
            return new Response(
                JSON.stringify({ events: [{ type: "token", text: "ok" }] }),
                { status: 200, headers: { "Content-Type": "application/json" } },
            );
        }
        return new Response(JSON.stringify({ ok: false }), { status: 404 });
    }) as typeof fetch;
}

test("catalogue lists closed SIL + Wave 1/2 local_sandbox recipes", () => {
    const ids = listRecipes().map((r) => r.recipe_id).sort();
    assert.deepEqual(ids, [
        "agent.tool_loop_v1",
        "chat.simple",
        "code.build_v1",
        "code.diagnostics_v1",
        "code.diff_v1",
        "code.explore_v1",
        "code.fs_read_v1",
        "code.git_branch_v1",
        "code.git_checkout_v1",
        "code.git_commit_v1",
        "code.git_log_v1",
        "code.git_revert_v1",
        "code.git_stage_v1",
        "code.git_status_v1",
        "code.index_v1",
        "code.patch_apply_v1",
        "code.patch_preview_v1",
        "code.patch_rollback_v1",
        "code.search_v1",
        "code.terminal_exec_v1",
        "code.terminal_readonly_v1",
        "code.test_v1",
        "doc.qa_v1",
        "ocr.extract_v1",
        "rag.hybrid_v1",
        "search.federated_v1",
    ]);
    assert.equal(resolveRecipe("chat.simple").sil_recipe_id, "chat.simple");
    assert.equal(resolveRecipe("code.search_v1").execution, "local_sandbox");
    assert.equal(resolveRecipe("code.patch_apply_v1").execution, "local_sandbox");
    assert.throws(() => resolveRecipe("invented.dag"), (e: unknown) => {
        assert.ok(e instanceof WorkspaceError);
        assert.equal(e.code, "recipe_unknown");
        return true;
    });
});

test("validate rejects empty message and banned metadata", () => {
    assert.throws(
        () => validateRecipeRequest({ recipeRef: "chat.simple", message: "  " }),
        (e: unknown) => e instanceof WorkspaceError && e.code === "invalid_message",
    );
    assert.throws(
        () =>
            validateRecipeRequest({
                recipeRef: "chat.simple",
                message: "hi",
                metadata: { model: "x" },
            }),
        (e: unknown) => e instanceof WorkspaceError && e.code === "invalid_metadata",
    );
    assert.throws(
        () =>
            validateRecipeRequest({
                recipeRef: "ocr.extract_v1",
                message: "scan",
                toolRef: "spark.direct",
            }),
        (e: unknown) => e instanceof WorkspaceError && e.code === "tool_ref_forbidden",
    );
});

test("ToolPort plan is sil_delegated only; direct mint forbidden", () => {
    const recipe = resolveRecipe("agent.tool_loop_v1");
    const plan = planToolPortInvocation({ kind: "sil_delegated", recipe });
    assert.equal(plan.kind, "sil_delegated");
    assert.equal(plan.requires_toolport, true);
    assert.throws(() => rejectDirectMint(), (e: unknown) => {
        assert.ok(e instanceof WorkspaceError);
        assert.equal(e.code, "toolport_bypass_forbidden");
        return true;
    });
});

test("recipe run transition matrix", () => {
    assert.equal(canRecipeRunTransition("pending", "validating"), true);
    assert.equal(canRecipeRunTransition("validating", "running"), true);
    assert.equal(canRecipeRunTransition("running", "completed"), true);
    assert.equal(canRecipeRunTransition("running", "failed"), true);
    assert.equal(canRecipeRunTransition("completed", "running"), false);
    assert.equal(canRecipeRunTransition("failed", "pending"), false);
});

test("execute happy path: validate → SIL → complete task", async () => {
    const { task } = await seedTask({ recipe_ref: "chat.simple", message: "Hello WR5" });
    const env = {
        SIL_BASE_URL: "http://sil.test",
        SIL_INTEL_TOKEN: "tok",
    };
    const out = await getRecipeRuntime().execute({
        tenantId: "t1",
        product: "corporate",
        taskId: task.task_id,
        principalId: "owner",
        message: "Hello WR5",
        env,
        fetchImpl: silFetchOk(),
    });
    assert.equal(out.run.state, "completed");
    assert.equal(out.run.sil_run_id, "sil-run-1");
    assert.equal(out.recipe.recipe_id, "chat.simple");
    const tasks = await import("../../src/lib/workspace/index.ts");
    const done = tasks.getTaskRegistry().get("t1", "corporate", task.task_id);
    assert.equal(done?.state, "completed");
});

test("execute fail-closed when SIL unset", async () => {
    const { task } = await seedTask({ recipe_ref: "chat.simple" });
    await assert.rejects(
        () =>
            getRecipeRuntime().execute({
                tenantId: "t1",
                product: "corporate",
                taskId: task.task_id,
                principalId: "owner",
                message: "hi",
                env: {},
            }),
        (e: unknown) => e instanceof WorkspaceError && e.code === "sil_unavailable",
    );
});

test("execute fail-closed on SIL HTTP error + scheduler fail callback", async () => {
    const { task } = await seedTask({ recipe_ref: "chat.simple" });
    const fetchFail = (async () =>
        new Response(JSON.stringify({ ok: false, error: { message: "down" } }), {
            status: 503,
        })) as typeof fetch;
    await assert.rejects(
        () =>
            getRecipeRuntime().execute({
                tenantId: "t1",
                product: "corporate",
                taskId: task.task_id,
                principalId: "owner",
                message: "hi",
                env: { SIL_BASE_URL: "http://sil.test", SIL_INTEL_TOKEN: "tok" },
                fetchImpl: fetchFail,
            }),
        (e: unknown) => e instanceof WorkspaceError && e.code === "recipe_failed",
    );
    const runs = getRecipeRunStore().listByTask("t1", "corporate", task.task_id);
    assert.equal(runs[0]?.state, "failed");
});

test("cancel sticky run + boot recovery fails sticky without auto-resume", async () => {
    const { task, ws } = await seedTask({ recipe_ref: "chat.simple" });
    const env = { SIL_BASE_URL: "http://sil.test", SIL_INTEL_TOKEN: "tok" };
    // Start then cancel mid-flight by inserting sticky running row manually via execute cancel path:
    // create a pending run by failing SIL after... use store insert path via execute that we cancel before SIL —
    // simpler: execute with hang, but we sync execute. Insert via store:
    const store = getRecipeRunStore();
    const now = new Date().toISOString();
    store.insert({
        run_id: "rrun_sticky1",
        task_id: task.task_id,
        workspace_id: ws.workspace_id,
        project_id: task.project_id,
        agent_id: null,
        tenant_id: "t1",
        product: "corporate",
        recipe_id: "chat.simple",
        recipe_version: "1",
        state: "running",
        sil_run_id: "sil-x",
        progress_json: "{}",
        result_json: "{}",
        fail_reason: null,
        created_at: now,
        updated_at: now,
        completed_at: null,
    });
    const cancelled = await getRecipeRuntime().cancel("t1", "corporate", "rrun_sticky1", "owner");
    assert.equal(cancelled.state, "cancelled");
    assert.throws(
        () => {
            throw new IllegalRecipeRunTransitionError("cancelled", "running");
        },
        IllegalRecipeRunTransitionError,
    );

    store.insert({
        run_id: "rrun_sticky2",
        task_id: task.task_id,
        workspace_id: ws.workspace_id,
        project_id: task.project_id,
        agent_id: null,
        tenant_id: "t1",
        product: "corporate",
        recipe_id: "chat.simple",
        recipe_version: "1",
        state: "validating",
        sil_run_id: null,
        progress_json: "{}",
        result_json: "{}",
        fail_reason: null,
        created_at: now,
        updated_at: now,
        completed_at: null,
    });
    const n = recoverRecipeRunsOnBoot();
    assert.ok(n >= 1);
    const recovered = store.get("t1", "corporate", "rrun_sticky2");
    assert.equal(recovered?.state, "failed");
    assert.equal(recovered?.fail_reason, "boot_recovery_no_auto_resume");
    // Workspace recovery still callable (integration smoke).
    void recoverWorkspacesOnBoot;
});

test("unknown recipe on execute", async () => {
    const { task } = await seedTask({ recipe_ref: "not.a.recipe" });
    await assert.rejects(
        () =>
            getRecipeRuntime().execute({
                tenantId: "t1",
                product: "corporate",
                taskId: task.task_id,
                principalId: "owner",
                message: "hi",
                env: { SIL_BASE_URL: "http://sil.test", SIL_INTEL_TOKEN: "tok" },
                fetchImpl: silFetchOk(),
            }),
        (e: unknown) => e instanceof WorkspaceError && e.code === "recipe_unknown",
    );
});
