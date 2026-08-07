/**
 * workspace-tools.test.mts — WR-6 Tool Runtime unit tests.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-wr6-"));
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
    getToolRuntime,
    getToolInvocationStore,
    listTools,
    listToolsForProduct,
    resolveToolCapability,
    authorizeToolInvocation,
    sanitizeToolArgs,
    canToolInvocationTransition,
    recoverToolInvocationsOnBoot,
    rejectDirectMint,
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

async function seedProject() {
    _resetWorkspaceRuntimeForTests();
    const ws = await getWorkspaceLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        ownerPrincipalId: "owner",
        title: "WR6",
    });
    const project = await getProjectLifecycle().create({
        tenantId: "t1",
        product: "corporate",
        workspaceId: ws.workspace_id,
        ownerPrincipalId: "owner",
        name: "Tools",
    });
    return { ws, project };
}

function silFetchOk(expectedTool?: string): typeof fetch {
    return (async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/intel/v1/runs")) {
            const body = JSON.parse(String(init?.body ?? "{}")) as {
                ingress?: { mode_flags?: Record<string, unknown> };
            };
            if (expectedTool) {
                assert.equal(body.ingress?.mode_flags?.tool_ref, expectedTool);
                assert.equal(body.ingress?.mode_flags?.toolport, true);
            }
            return new Response(
                JSON.stringify({
                    ok: true,
                    run_id: "sil-tool-1",
                    status: "completed",
                    recipe_id: "agent.tool_loop_v1",
                }),
                { status: 200, headers: { "Content-Type": "application/json" } },
            );
        }
        if (url.includes("/events")) {
            return new Response(JSON.stringify({ events: [{ type: "token", text: "ok" }] }), {
                status: 200,
                headers: { "Content-Type": "application/json" },
            });
        }
        return new Response(JSON.stringify({ ok: false }), { status: 404 });
    }) as typeof fetch;
}

test("catalogue is closed and product-walled", () => {
    assert.ok(listTools().length >= 10);
    assert.ok(listToolsForProduct("education").some((t) => t.tool_ref === "shinrai_grading_draft"));
    assert.equal(
        listToolsForProduct("education").some((t) => t.tool_ref === "shinrai_send_email"),
        false,
    );
    assert.throws(() => resolveToolCapability("shinrai_approve"), (e: unknown) => {
        assert.ok(e instanceof WorkspaceError);
        assert.equal(e.code, "tool_forbidden");
        return true;
    });
    assert.throws(() => resolveToolCapability("invented.plugin"), (e: unknown) => {
        assert.ok(e instanceof WorkspaceError);
        assert.equal(e.code, "tool_unknown");
        return true;
    });
});

test("authorize rejects foreign product and banned args", () => {
    assert.throws(
        () =>
            authorizeToolInvocation({
                product: "education",
                toolRef: "shinrai_send_email",
            }),
        (e: unknown) => e instanceof WorkspaceError && e.code === "tool_product_forbidden",
    );
    assert.throws(
        () =>
            authorizeToolInvocation({
                product: "corporate",
                toolRef: "shinrai_files_read",
                args: { token: "secret" },
            }),
        (e: unknown) => e instanceof WorkspaceError && e.code === "tool_args_forbidden",
    );
    const ok = authorizeToolInvocation({
        product: "corporate",
        toolRef: "ocr",
        args: { message: "scan" },
    });
    assert.equal(ok.capability.tool_ref, "ocr");
    assert.equal(ok.recipe.sil_recipe_id, "ocr.extract_v1");
});

test("sanitizeToolArgs strips secrets; rejectDirectMint forbids land", () => {
    assert.deepEqual(sanitizeToolArgs({ message: "hi", token: "x", spark: 1 }), {
        message: "hi",
    });
    assert.throws(() => rejectDirectMint(), (e: unknown) => {
        assert.ok(e instanceof WorkspaceError);
        assert.equal(e.code, "toolport_bypass_forbidden");
        return true;
    });
});

test("tool invocation transition matrix", () => {
    assert.equal(canToolInvocationTransition("pending", "authorizing"), true);
    assert.equal(canToolInvocationTransition("authorizing", "running"), true);
    assert.equal(canToolInvocationTransition("running", "completed"), true);
    assert.equal(canToolInvocationTransition("completed", "running"), false);
});

test("invoke happy path via ToolPort SIL seam + audit trail", async () => {
    const { project } = await seedProject();
    const out = await getToolRuntime().invoke({
        tenantId: "t1",
        product: "corporate",
        projectId: project.project_id,
        principalId: "owner",
        toolRef: "shinrai_files_read",
        message: "read notes",
        env: { SIL_BASE_URL: "http://sil.test", SIL_INTEL_TOKEN: "tok" },
        fetchImpl: silFetchOk("shinrai_files_read"),
    });
    assert.equal(out.invocation.state, "completed");
    assert.equal(out.invocation.sil_run_id, "sil-tool-1");
    assert.equal(out.capability.tool_class, "read");
    const audits = getToolRuntime().listAudit("t1", "corporate", out.invocation.invocation_id);
    assert.ok(audits.some((a) => a.action === "authorize"));
    assert.ok(audits.some((a) => a.action === "complete"));
});

test("invoke fail-closed when SIL unset", async () => {
    const { project } = await seedProject();
    await assert.rejects(
        () =>
            getToolRuntime().invoke({
                tenantId: "t1",
                product: "corporate",
                projectId: project.project_id,
                principalId: "owner",
                toolRef: "search",
                message: "q",
                env: {},
            }),
        (e: unknown) => e instanceof WorkspaceError && e.code === "sil_unavailable",
    );
});

test("cancel sticky + boot recovery fails without auto-resume", async () => {
    const { project, ws } = await seedProject();
    const store = getToolInvocationStore();
    const now = new Date().toISOString();
    store.insert({
        invocation_id: "tinv_sticky1",
        workspace_id: ws.workspace_id,
        project_id: project.project_id,
        tenant_id: "t1",
        product: "corporate",
        tool_ref: "ocr",
        tool_class: "read",
        recipe_run_id: null,
        task_id: null,
        agent_id: null,
        state: "running",
        sil_run_id: "sil-x",
        sil_recipe_id: "ocr.extract_v1",
        args_json: "{}",
        progress_json: "{}",
        result_json: "{}",
        fail_reason: null,
        requested_by: "owner",
        created_at: now,
        updated_at: now,
        completed_at: null,
    });
    const cancelled = await getToolRuntime().cancel("t1", "corporate", "tinv_sticky1", "owner");
    assert.equal(cancelled.state, "cancelled");

    store.insert({
        invocation_id: "tinv_sticky2",
        workspace_id: ws.workspace_id,
        project_id: project.project_id,
        tenant_id: "t1",
        product: "corporate",
        tool_ref: "ocr",
        tool_class: "read",
        recipe_run_id: null,
        task_id: null,
        agent_id: null,
        state: "authorizing",
        sil_run_id: null,
        sil_recipe_id: "ocr.extract_v1",
        args_json: "{}",
        progress_json: "{}",
        result_json: "{}",
        fail_reason: null,
        requested_by: "owner",
        created_at: now,
        updated_at: now,
        completed_at: null,
    });
    const n = recoverToolInvocationsOnBoot();
    assert.ok(n >= 1);
    const recovered = store.get("t1", "corporate", "tinv_sticky2");
    assert.equal(recovered?.state, "failed");
    assert.equal(recovered?.fail_reason, "boot_recovery_no_auto_resume");
});
