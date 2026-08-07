/**
 * Phase 6 Wave 1 — Developer Runtime façade over frozen Workspace Runtime.
 * Creates Scheduler tasks and runs Execution Pipeline — never a second engine.
 */
import type { Product } from "../product.ts";
import {
    getWorkspaceScheduler,
    getExecutionPipeline,
    getToolRuntime,
    isRegisteredRecipeId,
    isRegisteredToolRef,
    resolveToolCapability,
    WorkspaceError,
} from "../workspace/index.ts";
import { isDevRuntimeEnabled } from "./flag.ts";
import { isDevLocalToolRef } from "./executor.ts";
import { DevSandboxError } from "./sandbox.ts";

export type DevRunViaPipelineInput = {
    tenantId: string;
    product: Product;
    projectId: string;
    principalId: string;
    recipeRef: string;
    toolRef: string;
    workspaceRoot: string;
    message?: string;
    args?: Record<string, unknown>;
    locale?: string;
    env?: NodeJS.ProcessEnv;
};

export type DevRunViaToolInput = {
    tenantId: string;
    product: Product;
    projectId: string;
    principalId: string;
    toolRef: string;
    workspaceRoot: string;
    message?: string;
    args?: Record<string, unknown>;
    locale?: string;
    env?: NodeJS.ProcessEnv;
};

function assertDevEnabled(env: NodeJS.ProcessEnv): void {
    if (!isDevRuntimeEnabled(env)) {
        throw new WorkspaceError(
            "dev_runtime_disabled",
            "SHINRAI_DEV_RUNTIME=1 required",
            503,
        );
    }
}

function mergeArgs(
    workspaceRoot: string,
    args?: Record<string, unknown>,
): Record<string, unknown> {
    return {
        ...(args ?? {}),
        workspace_root: workspaceRoot,
    };
}

/** Preferred Wave 1 path: Scheduler task → Execution Pipeline → Tool Runtime → local sandbox. */
export async function runDevViaPipeline(input: DevRunViaPipelineInput) {
    const env = input.env ?? process.env;
    assertDevEnabled(env);
    if (!isRegisteredRecipeId(input.recipeRef)) {
        throw new WorkspaceError("recipe_unknown", `unknown recipe: ${input.recipeRef}`, 404);
    }
    if (!isRegisteredToolRef(input.toolRef) || !isDevLocalToolRef(input.toolRef)) {
        throw new WorkspaceError("tool_unknown", `unknown or non-local tool: ${input.toolRef}`, 404);
    }
    const cap = resolveToolCapability(input.toolRef);
    if (cap.execution !== "local_sandbox") {
        throw new WorkspaceError(
            "tool_not_local",
            "dev façade only runs local_sandbox tools",
            400,
        );
    }

    const sched = getWorkspaceScheduler();
    const task = await sched.create({
        tenantId: input.tenantId,
        product: input.product,
        projectId: input.projectId,
        ownerPrincipalId: input.principalId,
        displayName: `dev:${input.toolRef}`,
        recipeRef: input.recipeRef,
        toolRef: input.toolRef,
        metadata: {
            wave: "p6-w2",
            execution: "local_sandbox",
            workspace_root: input.workspaceRoot,
            // Pipeline merges tool_args into Tool Runtime invoke (WR-7 additive hook).
            tool_args: mergeArgs(input.workspaceRoot, input.args),
        },
    });

    return getExecutionPipeline().run({
        tenantId: input.tenantId,
        product: input.product,
        taskId: task.task_id,
        principalId: input.principalId,
        message:
            (input.message ?? "").trim() ||
            `dev local sandbox: ${input.toolRef}`,
        locale: input.locale,
        env,
    });
}

/** Direct Tool Runtime invoke (still WR Tool Runtime — used by thin HTTP helpers / tests). */
export async function runDevViaToolInvoke(input: DevRunViaToolInput) {
    const env = input.env ?? process.env;
    assertDevEnabled(env);
    if (!isRegisteredToolRef(input.toolRef) || !isDevLocalToolRef(input.toolRef)) {
        throw new WorkspaceError("tool_unknown", `unknown or non-local tool: ${input.toolRef}`, 404);
    }
    return getToolRuntime().invoke({
        tenantId: input.tenantId,
        product: input.product,
        projectId: input.projectId,
        principalId: input.principalId,
        toolRef: input.toolRef,
        message: (input.message ?? "").trim() || `dev:${input.toolRef}`,
        args: mergeArgs(input.workspaceRoot, input.args),
        locale: input.locale,
        env,
    });
}

export function mapDevError(err: unknown): { status: number; body: Record<string, unknown> } {
    if (err instanceof DevSandboxError) {
        return { status: err.httpStatus, body: { error: err.code, message: err.message } };
    }
    if (err instanceof WorkspaceError) {
        return { status: err.httpStatus, body: { error: err.code, message: err.message } };
    }
    return {
        status: 500,
        body: { error: "internal_error", message: err instanceof Error ? err.message : "error" },
    };
}
