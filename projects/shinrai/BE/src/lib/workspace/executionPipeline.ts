/**
 * WR-7 Execution Pipeline — Scheduler → Recipe → Tool → ToolPort → SIL chain.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Owns only the orchestration chain. Never selects models, loads GPUs,
 * calls Spark internals, or bypasses ToolPort / Moat.
 */
import { randomUUID } from "node:crypto";
import type { Product } from "../product.ts";
import {
    createSilRun,
    silConfigured,
    SilUnavailable,
    type SilRunResult,
} from "../workspaceSilSeam.ts";
import { ensureWorkspaceStore } from "./registry.ts";
import { getTaskRegistry } from "./scheduler.ts";
import { getRecipeRuntime } from "./recipeRuntime.ts";
import { getToolRuntime } from "./toolRuntime.ts";
import { isRegisteredToolRef, resolveToolCapability } from "./tools.ts";
import { getWorkspaceEventBus } from "./events.ts";
import { planeDb, nowIso } from "./db.ts";
import {
    IllegalPipelineTransitionError,
    PIPELINE_STATES,
    WorkspaceError,
    type PipelineAuditRow,
    type PipelineRow,
    type PipelineState,
} from "./types.ts";

const LEGAL: ReadonlyMap<PipelineState, ReadonlySet<PipelineState>> = new Map([
    ["pending", new Set(["scheduling", "cancelled", "failed"])],
    ["scheduling", new Set(["recipe", "cancelled", "failed"])],
    ["recipe", new Set(["tools", "completing", "cancelled", "failed"])],
    ["tools", new Set(["completing", "cancelled", "failed"])],
    ["completing", new Set(["completed", "failed", "cancelled"])],
    ["completed", new Set()],
    ["failed", new Set()],
    ["cancelled", new Set()],
]);

export function canPipelineTransition(from: PipelineState, to: PipelineState): boolean {
    return LEGAL.get(from)?.has(to) === true;
}

function assertPipelineTransition(from: PipelineState, to: PipelineState): void {
    if (!canPipelineTransition(from, to)) {
        throw new IllegalPipelineTransitionError(from, to);
    }
}

function isPipelineState(v: unknown): v is PipelineState {
    return typeof v === "string" && (PIPELINE_STATES as readonly string[]).includes(v);
}

function rowFrom(raw: Record<string, unknown>): PipelineRow {
    const stateRaw = raw.state;
    if (!isPipelineState(stateRaw)) {
        throw new WorkspaceError(
            "corrupt_pipeline_state",
            `invalid pipeline state: ${String(stateRaw)}`,
            500,
        );
    }
    return {
        pipeline_id: String(raw.pipeline_id),
        task_id: String(raw.task_id),
        workspace_id: String(raw.workspace_id),
        project_id: String(raw.project_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        agent_id: raw.agent_id == null || raw.agent_id === "" ? null : String(raw.agent_id),
        state: stateRaw,
        recipe_run_id:
            raw.recipe_run_id == null || raw.recipe_run_id === ""
                ? null
                : String(raw.recipe_run_id),
        tool_invocation_id:
            raw.tool_invocation_id == null || raw.tool_invocation_id === ""
                ? null
                : String(raw.tool_invocation_id),
        sil_run_id: raw.sil_run_id == null ? null : String(raw.sil_run_id),
        context_json: String(raw.context_json ?? "{}"),
        progress_json: String(raw.progress_json ?? "{}"),
        result_json: String(raw.result_json ?? "{}"),
        fail_reason: raw.fail_reason == null ? null : String(raw.fail_reason),
        requested_by: String(raw.requested_by),
        created_at: String(raw.created_at),
        updated_at: String(raw.updated_at),
        completed_at: raw.completed_at == null ? null : String(raw.completed_at),
    };
}

export function pipelinePublicJson(row: PipelineRow): Record<string, unknown> {
    let context: Record<string, unknown> = {};
    let progress: Record<string, unknown> = {};
    let result: Record<string, unknown> = {};
    try {
        const c = JSON.parse(row.context_json);
        if (c && typeof c === "object" && !Array.isArray(c)) context = c;
    } catch {
        context = {};
    }
    try {
        const p = JSON.parse(row.progress_json);
        if (p && typeof p === "object" && !Array.isArray(p)) progress = p;
    } catch {
        progress = {};
    }
    try {
        const r = JSON.parse(row.result_json);
        if (r && typeof r === "object" && !Array.isArray(r)) result = r;
    } catch {
        result = {};
    }
    return {
        pipeline_id: row.pipeline_id,
        task_id: row.task_id,
        workspace_id: row.workspace_id,
        project_id: row.project_id,
        tenant_id: row.tenant_id,
        product: row.product,
        agent_id: row.agent_id,
        state: row.state,
        recipe_run_id: row.recipe_run_id,
        tool_invocation_id: row.tool_invocation_id,
        sil_run_id: row.sil_run_id,
        context,
        progress,
        result,
        fail_reason: row.fail_reason,
        requested_by: row.requested_by,
        created_at: row.created_at,
        updated_at: row.updated_at,
        completed_at: row.completed_at,
    };
}

function auditFrom(raw: Record<string, unknown>): PipelineAuditRow {
    return {
        audit_id: String(raw.audit_id),
        pipeline_id: String(raw.pipeline_id),
        workspace_id: String(raw.workspace_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        action: String(raw.action),
        from_state: raw.from_state == null ? null : String(raw.from_state),
        to_state: raw.to_state == null ? null : String(raw.to_state),
        principal_id: String(raw.principal_id),
        detail_json: String(raw.detail_json ?? "{}"),
        created_at: String(raw.created_at),
    };
}

export function pipelineAuditPublicJson(row: PipelineAuditRow): Record<string, unknown> {
    let detail: Record<string, unknown> = {};
    try {
        const d = JSON.parse(row.detail_json);
        if (d && typeof d === "object" && !Array.isArray(d)) detail = d;
    } catch {
        detail = {};
    }
    return {
        audit_id: row.audit_id,
        pipeline_id: row.pipeline_id,
        workspace_id: row.workspace_id,
        tenant_id: row.tenant_id,
        product: row.product,
        action: row.action,
        from_state: row.from_state,
        to_state: row.to_state,
        principal_id: row.principal_id,
        detail,
        created_at: row.created_at,
    };
}

export interface PipelineStore {
    get(tenantId: string, product: Product, pipelineId: string): PipelineRow | null;
    listByProject(tenantId: string, product: Product, projectId: string): PipelineRow[];
    insert(row: PipelineRow): PipelineRow;
    setState(
        tenantId: string,
        product: Product,
        pipelineId: string,
        state: PipelineState,
        patch?: Partial<{
            recipe_run_id: string | null;
            tool_invocation_id: string | null;
            sil_run_id: string | null;
            context_json: string;
            progress_json: string;
            result_json: string;
            fail_reason: string | null;
            completed_at: string | null;
        }>,
    ): PipelineRow;
    listRecoverableOnPlane(product: Product): PipelineRow[];
    appendAudit(row: PipelineAuditRow): void;
    listAudit(tenantId: string, product: Product, pipelineId: string): PipelineAuditRow[];
}

class SqlitePipelineStore implements PipelineStore {
    get(tenantId: string, product: Product, pipelineId: string): PipelineRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_pipeline_runs
                 WHERE tenant_id = ? AND product = ? AND pipeline_id = ?`,
            )
            .get(tenantId, product, pipelineId) as Record<string, unknown> | undefined;
        return raw ? rowFrom(raw) : null;
    }

    listByProject(tenantId: string, product: Product, projectId: string): PipelineRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_pipeline_runs
                 WHERE tenant_id = ? AND product = ? AND project_id = ?
                 ORDER BY created_at DESC`,
            )
            .all(tenantId, product, projectId) as Array<Record<string, unknown>>;
        return rows.map(rowFrom);
    }

    insert(row: PipelineRow): PipelineRow {
        ensureWorkspaceStore(row.product as Product);
        planeDb(row.product as Product)
            .prepare(
                `INSERT INTO wr_pipeline_runs (
                    pipeline_id, task_id, workspace_id, project_id, tenant_id, product,
                    agent_id, state, recipe_run_id, tool_invocation_id, sil_run_id,
                    context_json, progress_json, result_json, fail_reason, requested_by,
                    created_at, updated_at, completed_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
            )
            .run(
                row.pipeline_id,
                row.task_id,
                row.workspace_id,
                row.project_id,
                row.tenant_id,
                row.product,
                row.agent_id,
                row.state,
                row.recipe_run_id,
                row.tool_invocation_id,
                row.sil_run_id,
                row.context_json,
                row.progress_json,
                row.result_json,
                row.fail_reason,
                row.requested_by,
                row.created_at,
                row.updated_at,
                row.completed_at,
            );
        return row;
    }

    setState(
        tenantId: string,
        product: Product,
        pipelineId: string,
        state: PipelineState,
        patch: Parameters<PipelineStore["setState"]>[4] = {},
    ): PipelineRow {
        ensureWorkspaceStore(product);
        const now = nowIso();
        const sets = ["state = ?", "updated_at = ?"];
        const vals: unknown[] = [state, now];
        const map: Array<[keyof NonNullable<typeof patch>, string]> = [
            ["recipe_run_id", "recipe_run_id"],
            ["tool_invocation_id", "tool_invocation_id"],
            ["sil_run_id", "sil_run_id"],
            ["context_json", "context_json"],
            ["progress_json", "progress_json"],
            ["result_json", "result_json"],
            ["fail_reason", "fail_reason"],
            ["completed_at", "completed_at"],
        ];
        for (const [key, col] of map) {
            if (patch[key] !== undefined) {
                sets.push(`${col} = ?`);
                vals.push(patch[key]);
            }
        }
        vals.push(tenantId, product, pipelineId);
        const changes = planeDb(product)
            .prepare(
                `UPDATE wr_pipeline_runs SET ${sets.join(", ")}
                 WHERE tenant_id = ? AND product = ? AND pipeline_id = ?`,
            )
            .run(...vals).changes;
        if (changes === 0) {
            throw new WorkspaceError("not_found", "pipeline not found", 404);
        }
        const row = this.get(tenantId, product, pipelineId);
        if (!row) throw new WorkspaceError("not_found", "pipeline not found", 404);
        return row;
    }

    listRecoverableOnPlane(product: Product): PipelineRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_pipeline_runs
                 WHERE product = ? AND state IN (
                    'pending', 'scheduling', 'recipe', 'tools', 'completing'
                 )`,
            )
            .all(product) as Array<Record<string, unknown>>;
        return rows.map(rowFrom);
    }

    appendAudit(row: PipelineAuditRow): void {
        ensureWorkspaceStore(row.product as Product);
        planeDb(row.product as Product)
            .prepare(
                `INSERT INTO wr_pipeline_audit (
                    audit_id, pipeline_id, workspace_id, tenant_id, product,
                    action, from_state, to_state, principal_id, detail_json, created_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
            )
            .run(
                row.audit_id,
                row.pipeline_id,
                row.workspace_id,
                row.tenant_id,
                row.product,
                row.action,
                row.from_state,
                row.to_state,
                row.principal_id,
                row.detail_json,
                row.created_at,
            );
    }

    listAudit(tenantId: string, product: Product, pipelineId: string): PipelineAuditRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_pipeline_audit
                 WHERE tenant_id = ? AND product = ? AND pipeline_id = ?
                 ORDER BY created_at ASC`,
            )
            .all(tenantId, product, pipelineId) as Array<Record<string, unknown>>;
        return rows.map(auditFrom);
    }
}

let store: PipelineStore | null = null;

export function getPipelineStore(): PipelineStore {
    if (!store) store = new SqlitePipelineStore();
    return store;
}

export function _resetPipelineStoreForTests(): void {
    store = null;
}

function audit(
    row: PipelineRow,
    action: string,
    principalId: string,
    from: PipelineState | null,
    to: PipelineState | null,
    detail: Record<string, unknown> = {},
): void {
    getPipelineStore().appendAudit({
        audit_id: `paud_${randomUUID().replace(/-/g, "").slice(0, 24)}`,
        pipeline_id: row.pipeline_id,
        workspace_id: row.workspace_id,
        tenant_id: row.tenant_id,
        product: row.product,
        action,
        from_state: from,
        to_state: to,
        principal_id: principalId,
        detail_json: JSON.stringify(detail),
        created_at: nowIso(),
    });
}

export type PipelineRunInput = {
    tenantId: string;
    product: Product;
    taskId: string;
    principalId: string;
    message?: string;
    locale?: string;
    env?: NodeJS.ProcessEnv;
    fetchImpl?: typeof fetch;
};

export type PipelineRunResult = {
    pipeline: PipelineRow;
    recipe_run_id: string | null;
    tool_invocation_id: string | null;
    sil_run_id: string | null;
};

export interface ExecutionPipeline {
    run(input: PipelineRunInput): Promise<PipelineRunResult>;
    cancel(
        tenantId: string,
        product: Product,
        pipelineId: string,
        principalId: string,
    ): Promise<PipelineRow>;
    get(tenantId: string, product: Product, pipelineId: string): PipelineRow | null;
    listByProject(tenantId: string, product: Product, projectId: string): PipelineRow[];
    listAudit(tenantId: string, product: Product, pipelineId: string): PipelineAuditRow[];
}

class ExecutionPipelineImpl implements ExecutionPipeline {
    private readonly store: PipelineStore;
    private readonly events: ReturnType<typeof getWorkspaceEventBus>;

    constructor(
        storeInst: PipelineStore = getPipelineStore(),
        events: ReturnType<typeof getWorkspaceEventBus> = getWorkspaceEventBus(),
    ) {
        this.store = storeInst;
        this.events = events;
    }

    get(tenantId: string, product: Product, pipelineId: string): PipelineRow | null {
        return this.store.get(tenantId, product, pipelineId);
    }

    listByProject(tenantId: string, product: Product, projectId: string): PipelineRow[] {
        return this.store.listByProject(tenantId, product, projectId);
    }

    listAudit(tenantId: string, product: Product, pipelineId: string): PipelineAuditRow[] {
        return this.store.listAudit(tenantId, product, pipelineId);
    }

    private emitProgress(
        row: PipelineRow,
        stage: string,
        pct: number,
        extra: Record<string, unknown> = {},
    ): void {
        this.events.emit(row.tenant_id, row.product as Product, row.workspace_id, "pipeline_progress", {
            pipeline_id: row.pipeline_id,
            stage,
            pct,
            ...extra,
        });
        this.events.emit(row.tenant_id, row.product as Product, row.workspace_id, "pipeline_stage", {
            pipeline_id: row.pipeline_id,
            stage,
        });
    }

    async run(input: PipelineRunInput): Promise<PipelineRunResult> {
        const tasks = getTaskRegistry();
        const task = tasks.get(input.tenantId, input.product, input.taskId);
        if (!task) throw new WorkspaceError("not_found", "task not found", 404);
        if (
            task.state === "completed" ||
            task.state === "cancelled" ||
            task.state === "failed"
        ) {
            throw new WorkspaceError(
                "invalid_state",
                `cannot run pipeline for task in ${task.state}`,
                409,
            );
        }
        if (task.state === "waiting") {
            throw new WorkspaceError("waiting_deps", "task dependencies incomplete", 409);
        }

        const env = input.env ?? process.env;
        const toolRef = (task.tool_ref ?? "").trim();
        const useToolRuntime = Boolean(toolRef) && isRegisteredToolRef(toolRef);
        const isLocalSandbox =
            useToolRuntime && resolveToolCapability(toolRef).execution === "local_sandbox";
        if (!isLocalSandbox && !silConfigured(env)) {
            throw new WorkspaceError(
                "sil_unavailable",
                "SIL_BASE_URL / SIL_INTEL_TOKEN required for execution pipeline",
                503,
            );
        }

        const now = nowIso();
        const pipelineId = `pipe_${randomUUID().replace(/-/g, "").slice(0, 24)}`;
        const context = {
            pipeline_id: pipelineId,
            task_id: task.task_id,
            workspace_id: task.workspace_id,
            project_id: task.project_id,
            agent_id: task.agent_id,
            recipe_ref: task.recipe_ref,
            tool_ref: toolRef || null,
            use_tool_runtime: useToolRuntime,
            execution: isLocalSandbox ? "local_sandbox" : "sil",
            chain: isLocalSandbox
                ? [
                      "scheduler",
                      "recipe",
                      "tool_runtime",
                      "toolport_local_sandbox",
                      // Wave 1 developer tools intentionally stop at Core sandbox —
                      // SIL/Spark are not on the compute path for FS/search/diff.
                  ]
                : [
                      "scheduler",
                      "recipe",
                      ...(useToolRuntime ? ["tool_runtime", "toolport"] : ["toolport"]),
                      "sil",
                      "spark",
                  ],
        };

        let pipe = this.store.insert({
            pipeline_id: pipelineId,
            task_id: task.task_id,
            workspace_id: task.workspace_id,
            project_id: task.project_id,
            tenant_id: input.tenantId,
            product: input.product,
            agent_id: task.agent_id,
            state: "pending",
            recipe_run_id: null,
            tool_invocation_id: null,
            sil_run_id: null,
            context_json: JSON.stringify(context),
            progress_json: JSON.stringify({ phase: "pending", pct: 0 }),
            result_json: "{}",
            fail_reason: null,
            requested_by: input.principalId,
            created_at: now,
            updated_at: now,
            completed_at: null,
        });
        audit(pipe, "created", input.principalId, null, "pending", context);
        this.events.emit(input.tenantId, input.product, task.workspace_id, "pipeline_started", {
            pipeline_id: pipelineId,
            task_id: task.task_id,
        });

        // ── scheduling ────────────────────────────────────────────────────
        assertPipelineTransition("pending", "scheduling");
        pipe = this.store.setState(input.tenantId, input.product, pipelineId, "scheduling", {
            progress_json: JSON.stringify({ phase: "scheduling", pct: 10 }),
        });
        audit(pipe, "scheduling", input.principalId, "pending", "scheduling");
        this.emitProgress(pipe, "scheduling", 10);

        // ── recipe (delegated — no SIL yet) ───────────────────────────────
        assertPipelineTransition("scheduling", "recipe");
        pipe = this.store.setState(input.tenantId, input.product, pipelineId, "recipe", {
            progress_json: JSON.stringify({ phase: "recipe", pct: 25 }),
        });
        audit(pipe, "recipe_start", input.principalId, "scheduling", "recipe");
        this.emitProgress(pipe, "recipe", 25);

        const recipes = getRecipeRuntime();
        let recipeOut;
        try {
            recipeOut = await recipes.execute({
                tenantId: input.tenantId,
                product: input.product,
                taskId: input.taskId,
                principalId: input.principalId,
                message: input.message,
                locale: input.locale,
                env,
                fetchImpl: input.fetchImpl,
                pipelineDelegate: true,
            });
        } catch (err) {
            const reason = err instanceof Error ? err.message : "recipe stage failed";
            return this.failPipe(pipe, input.principalId, "recipe", reason, err);
        }

        pipe = this.store.setState(input.tenantId, input.product, pipelineId, "recipe", {
            recipe_run_id: recipeOut.run.run_id,
            progress_json: JSON.stringify({
                phase: "recipe_running",
                pct: 35,
                recipe_id: recipeOut.recipe.recipe_id,
            }),
        });
        audit(pipe, "recipe_delegated", input.principalId, "recipe", "recipe", {
            recipe_run_id: recipeOut.run.run_id,
            recipe_id: recipeOut.recipe.recipe_id,
        });
        this.emitProgress(pipe, "recipe", 35, { recipe_run_id: recipeOut.run.run_id });

        let sil: SilRunResult | undefined;
        let toolInvocationId: string | null = null;

        try {
            if (useToolRuntime) {
                // ── tools → ToolPort → SIL ────────────────────────────────
                assertPipelineTransition("recipe", "tools");
                pipe = this.store.setState(input.tenantId, input.product, pipelineId, "tools", {
                    progress_json: JSON.stringify({
                        phase: "tools",
                        pct: 50,
                        tool_ref: toolRef,
                    }),
                });
                audit(pipe, "tool_start", input.principalId, "recipe", "tools", {
                    tool_ref: toolRef,
                });
                this.emitProgress(pipe, "tools", 50, { tool_ref: toolRef });

                let toolArgs: Record<string, unknown> = {
                    pipeline_id: pipelineId,
                    message: input.message,
                };
                if (isLocalSandbox) {
                    try {
                        const meta = JSON.parse(task.metadata_json);
                        if (meta && typeof meta === "object" && !Array.isArray(meta)) {
                            const ta = (meta as Record<string, unknown>).tool_args;
                            if (ta && typeof ta === "object" && !Array.isArray(ta)) {
                                toolArgs = { ...toolArgs, ...(ta as Record<string, unknown>) };
                            }
                            if (
                                typeof (meta as Record<string, unknown>).workspace_root ===
                                "string"
                            ) {
                                toolArgs.workspace_root = (
                                    meta as Record<string, unknown>
                                ).workspace_root;
                            }
                        }
                    } catch {
                        /* ignore corrupt metadata */
                    }
                }

                const toolOut = await getToolRuntime().invoke({
                    tenantId: input.tenantId,
                    product: input.product,
                    projectId: task.project_id,
                    principalId: input.principalId,
                    toolRef,
                    message: input.message ?? recipeOut.recipe.display_name,
                    locale: input.locale,
                    recipeRunId: recipeOut.run.run_id,
                    taskId: task.task_id,
                    agentId: task.agent_id,
                    args: toolArgs,
                    env,
                    fetchImpl: input.fetchImpl,
                });
                toolInvocationId = toolOut.invocation.invocation_id;
                sil = toolOut.sil;
                pipe = this.store.setState(input.tenantId, input.product, pipelineId, "tools", {
                    tool_invocation_id: toolInvocationId,
                    sil_run_id: sil?.runId ?? null,
                    progress_json: JSON.stringify({
                        phase: "tool_completed",
                        pct: 75,
                        tool_ref: toolRef,
                        sil_run_id: sil?.runId ?? null,
                        execution: isLocalSandbox ? "local_sandbox" : "sil",
                    }),
                });
                audit(pipe, "tool_callback", input.principalId, "tools", "tools", {
                    tool_invocation_id: toolInvocationId,
                    sil_run_id: sil?.runId ?? null,
                    tool_ref: toolRef,
                });
                this.emitProgress(pipe, isLocalSandbox ? "toolport_local" : "toolport_sil", 75, {
                    tool_invocation_id: toolInvocationId,
                    sil_run_id: sil?.runId ?? null,
                });
            } else {
                // ── recipe-only SIL (ToolPort path still SIL-delegated) ───
                this.emitProgress(pipe, "sil", 55);
                sil = await createSilRun(
                    {
                        tenantId: input.tenantId,
                        product: input.product,
                        userId: input.principalId,
                        message:
                            (input.message ?? "").trim() ||
                            task.display_name ||
                            recipeOut.recipe.display_name,
                        locale: input.locale,
                        recipeId: recipeOut.recipe.sil_recipe_id,
                    },
                    env,
                    input.fetchImpl ?? fetch,
                );
                pipe = this.store.setState(input.tenantId, input.product, pipelineId, "recipe", {
                    sil_run_id: sil.runId,
                    progress_json: JSON.stringify({
                        phase: "sil_completed",
                        pct: 70,
                        sil_run_id: sil.runId,
                    }),
                });
                audit(pipe, "sil_callback", input.principalId, "recipe", "recipe", {
                    sil_run_id: sil.runId,
                });
                this.emitProgress(pipe, "sil", 70, { sil_run_id: sil.runId });
            }
        } catch (err) {
            const reason =
                err instanceof SilUnavailable
                    ? err.message
                    : err instanceof WorkspaceError
                      ? err.message
                      : err instanceof Error
                        ? err.message
                        : "pipeline execution failed";
            try {
                await recipes.finalizeDelegated({
                    tenantId: input.tenantId,
                    product: input.product,
                    runId: recipeOut.run.run_id,
                    principalId: input.principalId,
                    outcome: { ok: false, reason },
                });
            } catch {
                /* recipe may already be failed by tool runtime side effects */
            }
            const from = pipe.state;
            return this.failPipe(pipe, input.principalId, from, reason, err);
        }

        if (!sil) {
            const reason = "pipeline missing SIL result";
            await recipes.finalizeDelegated({
                tenantId: input.tenantId,
                product: input.product,
                runId: recipeOut.run.run_id,
                principalId: input.principalId,
                outcome: { ok: false, reason },
            });
            return this.failPipe(pipe, input.principalId, pipe.state, reason);
        }

        // ── completing: recipe finalize + scheduler complete ──────────────
        const fromBeforeComplete = pipe.state;
        assertPipelineTransition(fromBeforeComplete, "completing");
        pipe = this.store.setState(input.tenantId, input.product, pipelineId, "completing", {
            sil_run_id: sil.runId,
            tool_invocation_id: toolInvocationId,
            progress_json: JSON.stringify({ phase: "completing", pct: 90 }),
        });
        audit(pipe, "completing", input.principalId, fromBeforeComplete, "completing", {
            sil_run_id: sil.runId,
        });
        this.emitProgress(pipe, "completing", 90);

        await recipes.finalizeDelegated({
            tenantId: input.tenantId,
            product: input.product,
            runId: recipeOut.run.run_id,
            principalId: input.principalId,
            outcome: { ok: true, sil },
        });
        audit(pipe, "scheduler_complete", input.principalId, "completing", "completing", {
            task_id: task.task_id,
        });

        assertPipelineTransition("completing", "completed");
        const resultPayload = {
            recipe_run_id: recipeOut.run.run_id,
            tool_invocation_id: toolInvocationId,
            sil_run_id: sil.runId,
            recipe_id: recipeOut.recipe.recipe_id,
            tool_ref: toolRef || null,
            chain: context.chain,
        };
        pipe = this.store.setState(input.tenantId, input.product, pipelineId, "completed", {
            sil_run_id: sil.runId,
            tool_invocation_id: toolInvocationId,
            result_json: JSON.stringify(resultPayload),
            progress_json: JSON.stringify({ phase: "completed", pct: 100 }),
            completed_at: nowIso(),
            fail_reason: null,
        });
        audit(pipe, "completed", input.principalId, "completing", "completed", resultPayload);
        this.events.emit(input.tenantId, input.product, task.workspace_id, "pipeline_completed", {
            pipeline_id: pipelineId,
            task_id: task.task_id,
            sil_run_id: sil.runId,
        });

        return {
            pipeline: pipe,
            recipe_run_id: recipeOut.run.run_id,
            tool_invocation_id: toolInvocationId,
            sil_run_id: sil.runId,
        };
    }

    private failPipe(
        pipe: PipelineRow,
        principalId: string,
        from: PipelineState,
        reason: string,
        err?: unknown,
    ): never {
        try {
            assertPipelineTransition(from, "failed");
        } catch {
            throw err instanceof WorkspaceError
                ? err
                : new WorkspaceError("pipeline_failed", reason, 502);
        }
        const failed = this.store.setState(
            pipe.tenant_id,
            pipe.product as Product,
            pipe.pipeline_id,
            "failed",
            {
                fail_reason: reason,
                progress_json: JSON.stringify({ phase: "failed" }),
                completed_at: nowIso(),
            },
        );
        audit(failed, "failed", principalId, from, "failed", { reason });
        this.events.emit(
            pipe.tenant_id,
            pipe.product as Product,
            pipe.workspace_id,
            "pipeline_failed",
            {
                pipeline_id: pipe.pipeline_id,
                reason,
            },
        );
        if (err instanceof WorkspaceError) throw err;
        throw new WorkspaceError("pipeline_failed", reason, 502);
    }

    async cancel(
        tenantId: string,
        product: Product,
        pipelineId: string,
        principalId: string,
    ): Promise<PipelineRow> {
        const pipe = this.store.get(tenantId, product, pipelineId);
        if (!pipe) throw new WorkspaceError("not_found", "pipeline not found", 404);
        if (pipe.state === "completed" || pipe.state === "failed" || pipe.state === "cancelled") {
            throw new IllegalPipelineTransitionError(pipe.state, "cancelled");
        }
        const from = pipe.state;
        assertPipelineTransition(from, "cancelled");

        // Unified cancellation: tool → recipe → (recipe cancel cancels task).
        if (pipe.tool_invocation_id) {
            try {
                await getToolRuntime().cancel(
                    tenantId,
                    product,
                    pipe.tool_invocation_id,
                    principalId,
                );
            } catch {
                /* already terminal */
            }
        }
        if (pipe.recipe_run_id) {
            try {
                await getRecipeRuntime().cancel(tenantId, product, pipe.recipe_run_id, principalId);
            } catch {
                /* already terminal */
            }
        }

        const cancelled = this.store.setState(tenantId, product, pipelineId, "cancelled", {
            completed_at: nowIso(),
            progress_json: JSON.stringify({ phase: "cancelled" }),
        });
        audit(cancelled, "cancel", principalId, from, "cancelled");
        this.events.emit(tenantId, product, pipe.workspace_id, "pipeline_cancelled", {
            pipeline_id: pipelineId,
        });
        return cancelled;
    }
}

let runtime: ExecutionPipeline | null = null;

export function getExecutionPipeline(): ExecutionPipeline {
    if (!runtime) runtime = new ExecutionPipelineImpl();
    return runtime;
}

export function _resetExecutionPipelineForTests(): void {
    runtime = null;
}

/** Boot recovery: sticky pipelines → failed (no auto resume of SIL/ToolPort). */
export function recoverPipelinesOnBoot(): number {
    const pipeStore = getPipelineStore();
    const events = getWorkspaceEventBus();
    let n = 0;
    for (const product of ["corporate", "education", "factory"] as Product[]) {
        let sticky: PipelineRow[] = [];
        try {
            sticky = pipeStore.listRecoverableOnPlane(product);
        } catch {
            continue;
        }
        for (const r of sticky) {
            const prod = r.product as Product;
            try {
                assertPipelineTransition(r.state, "failed");
            } catch {
                continue;
            }
            pipeStore.setState(r.tenant_id, prod, r.pipeline_id, "failed", {
                fail_reason: "boot_recovery_no_auto_resume",
                completed_at: nowIso(),
                progress_json: JSON.stringify({
                    phase: "failed",
                    reason: "boot_recovery",
                    prior_state: r.state,
                }),
            });
            pipeStore.appendAudit({
                audit_id: `paud_${randomUUID().replace(/-/g, "").slice(0, 24)}`,
                pipeline_id: r.pipeline_id,
                workspace_id: r.workspace_id,
                tenant_id: r.tenant_id,
                product: r.product,
                action: "boot_recovery",
                from_state: r.state,
                to_state: "failed",
                principal_id: "system",
                detail_json: JSON.stringify({ reason: "boot_recovery_no_auto_resume" }),
                created_at: nowIso(),
            });
            events.emit(r.tenant_id, prod, r.workspace_id, "pipeline_failed", {
                pipeline_id: r.pipeline_id,
                reason: "boot_recovery_no_auto_resume",
            });
            n += 1;
        }
    }
    return n;
}
