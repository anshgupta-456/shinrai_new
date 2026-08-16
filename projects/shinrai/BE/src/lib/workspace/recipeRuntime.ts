/**
 * WR-5 Recipe Runtime — executor, scheduler callbacks, agent progress, recovery.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Requests SIL recipe execution via Core workspaceSilSeam (public HTTP only).
 * Never selects models, loads GPUs, or bypasses ToolPort.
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
import { getTaskRegistry, getWorkspaceScheduler } from "./scheduler.ts";
import { getAgentRegistry } from "./agents.ts";
import { getWorkspaceEventBus } from "./events.ts";
import { planeDb, nowIso } from "./db.ts";
import {
    validateRecipeRequest,
    resolveRecipe,
    type RecipeDefinition,
} from "./recipes.ts";
import { planToolPortInvocation } from "./toolPort.ts";
import {
    IllegalRecipeRunTransitionError,
    RECIPE_RUN_STATES,
    WorkspaceError,
    type RecipeRunRow,
    type RecipeRunState,
} from "./types.ts";

const LEGAL: ReadonlyMap<RecipeRunState, ReadonlySet<RecipeRunState>> = new Map([
    ["pending", new Set(["validating", "cancelled", "failed"])],
    ["validating", new Set(["running", "failed", "cancelled"])],
    ["running", new Set(["completed", "failed", "cancelled"])],
    ["completed", new Set()],
    ["failed", new Set()],
    ["cancelled", new Set()],
]);

export function canRecipeRunTransition(from: RecipeRunState, to: RecipeRunState): boolean {
    return LEGAL.get(from)?.has(to) === true;
}

function assertRecipeRunTransition(from: RecipeRunState, to: RecipeRunState): void {
    if (!canRecipeRunTransition(from, to)) {
        throw new IllegalRecipeRunTransitionError(from, to);
    }
}

function isRecipeRunState(v: unknown): v is RecipeRunState {
    return typeof v === "string" && (RECIPE_RUN_STATES as readonly string[]).includes(v);
}

function runFrom(raw: Record<string, unknown>): RecipeRunRow {
    const stateRaw = raw.state;
    if (!isRecipeRunState(stateRaw)) {
        throw new WorkspaceError(
            "corrupt_recipe_run_state",
            `invalid recipe run state: ${String(stateRaw)}`,
            500,
        );
    }
    return {
        run_id: String(raw.run_id),
        task_id: String(raw.task_id),
        workspace_id: String(raw.workspace_id),
        project_id: String(raw.project_id),
        agent_id: raw.agent_id == null || raw.agent_id === "" ? null : String(raw.agent_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        recipe_id: String(raw.recipe_id),
        recipe_version: String(raw.recipe_version ?? "1"),
        state: stateRaw,
        sil_run_id: raw.sil_run_id == null ? null : String(raw.sil_run_id),
        progress_json: String(raw.progress_json ?? "{}"),
        result_json: String(raw.result_json ?? "{}"),
        fail_reason: raw.fail_reason == null ? null : String(raw.fail_reason),
        created_at: String(raw.created_at),
        updated_at: String(raw.updated_at),
        completed_at: raw.completed_at == null ? null : String(raw.completed_at),
    };
}

export function recipeRunPublicJson(row: RecipeRunRow): Record<string, unknown> {
    let progress: Record<string, unknown> = {};
    let result: Record<string, unknown> = {};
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
        run_id: row.run_id,
        task_id: row.task_id,
        workspace_id: row.workspace_id,
        project_id: row.project_id,
        agent_id: row.agent_id,
        tenant_id: row.tenant_id,
        product: row.product,
        recipe_id: row.recipe_id,
        recipe_version: row.recipe_version,
        state: row.state,
        sil_run_id: row.sil_run_id,
        progress,
        result,
        fail_reason: row.fail_reason,
        created_at: row.created_at,
        updated_at: row.updated_at,
        completed_at: row.completed_at,
    };
}

export interface RecipeRunStore {
    get(tenantId: string, product: Product, runId: string): RecipeRunRow | null;
    listByProject(tenantId: string, product: Product, projectId: string): RecipeRunRow[];
    listByTask(tenantId: string, product: Product, taskId: string): RecipeRunRow[];
    insert(row: RecipeRunRow): RecipeRunRow;
    setState(
        tenantId: string,
        product: Product,
        runId: string,
        state: RecipeRunState,
        patch?: Partial<{
            sil_run_id: string | null;
            progress_json: string;
            result_json: string;
            fail_reason: string | null;
            completed_at: string | null;
        }>,
    ): RecipeRunRow;
    listRecoverableOnPlane(product: Product): RecipeRunRow[];
}

class SqliteRecipeRunStore implements RecipeRunStore {
    get(tenantId: string, product: Product, runId: string): RecipeRunRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_recipe_runs WHERE tenant_id = ? AND product = ? AND run_id = ?`,
            )
            .get(tenantId, product, runId) as Record<string, unknown> | undefined;
        return raw ? runFrom(raw) : null;
    }

    listByProject(tenantId: string, product: Product, projectId: string): RecipeRunRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_recipe_runs
                 WHERE tenant_id = ? AND product = ? AND project_id = ?
                 ORDER BY created_at DESC`,
            )
            .all(tenantId, product, projectId) as Array<Record<string, unknown>>;
        return rows.map(runFrom);
    }

    listByTask(tenantId: string, product: Product, taskId: string): RecipeRunRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_recipe_runs
                 WHERE tenant_id = ? AND product = ? AND task_id = ?
                 ORDER BY created_at DESC`,
            )
            .all(tenantId, product, taskId) as Array<Record<string, unknown>>;
        return rows.map(runFrom);
    }

    insert(row: RecipeRunRow): RecipeRunRow {
        ensureWorkspaceStore(row.product as Product);
        planeDb(row.product as Product)
            .prepare(
                `INSERT INTO wr_recipe_runs (
                    run_id, task_id, workspace_id, project_id, agent_id,
                    tenant_id, product, recipe_id, recipe_version, state,
                    sil_run_id, progress_json, result_json, fail_reason,
                    created_at, updated_at, completed_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
            )
            .run(
                row.run_id,
                row.task_id,
                row.workspace_id,
                row.project_id,
                row.agent_id,
                row.tenant_id,
                row.product,
                row.recipe_id,
                row.recipe_version,
                row.state,
                row.sil_run_id,
                row.progress_json,
                row.result_json,
                row.fail_reason,
                row.created_at,
                row.updated_at,
                row.completed_at,
            );
        return row;
    }

    setState(
        tenantId: string,
        product: Product,
        runId: string,
        state: RecipeRunState,
        patch: Parameters<RecipeRunStore["setState"]>[4] = {},
    ): RecipeRunRow {
        ensureWorkspaceStore(product);
        const now = nowIso();
        const sets = ["state = ?", "updated_at = ?"];
        const vals: unknown[] = [state, now];
        const map: Array<[keyof NonNullable<typeof patch>, string]> = [
            ["sil_run_id", "sil_run_id"],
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
        vals.push(tenantId, product, runId);
        const changes = planeDb(product)
            .prepare(
                `UPDATE wr_recipe_runs SET ${sets.join(", ")}
                 WHERE tenant_id = ? AND product = ? AND run_id = ?`,
            )
            .run(...vals).changes;
        if (changes === 0) {
            throw new WorkspaceError("not_found", "recipe run not found", 404);
        }
        const row = this.get(tenantId, product, runId);
        if (!row) throw new WorkspaceError("not_found", "recipe run not found", 404);
        return row;
    }

    listRecoverableOnPlane(product: Product): RecipeRunRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_recipe_runs
                 WHERE product = ? AND state IN ('pending', 'validating', 'running')`,
            )
            .all(product) as Array<Record<string, unknown>>;
        return rows.map(runFrom);
    }
}

let runStore: RecipeRunStore | null = null;

export function getRecipeRunStore(): RecipeRunStore {
    if (!runStore) runStore = new SqliteRecipeRunStore();
    return runStore;
}

export function _resetRecipeRunStoreForTests(): void {
    runStore = null;
}

function updateAgentProgress(
    tenantId: string,
    product: Product,
    agentId: string | null,
    pointer: string,
): void {
    if (!agentId) return;
    const agents = getAgentRegistry();
    const agent = agents.get(tenantId, product, agentId);
    if (!agent || agent.state === "destroyed") return;
    agents.setState(tenantId, product, agentId, agent.state, {
        execution_pointer: pointer,
        last_activity_at: nowIso(),
    });
}

export type RecipeExecuteInput = {
    tenantId: string;
    product: Product;
    taskId: string;
    principalId: string;
    message?: string;
    locale?: string;
    env?: NodeJS.ProcessEnv;
    fetchImpl?: typeof fetch;
    /**
     * WR-7 Execution Pipeline: validate + start recipe run + start task,
     * but skip SIL request and scheduler complete/fail (pipeline owns the chain).
     */
    pipelineDelegate?: boolean;
};

export type RecipeExecuteResult = {
    run: RecipeRunRow;
    recipe: RecipeDefinition;
    sil?: SilRunResult;
    /** True when pipelineDelegate returned before SIL. */
    delegated?: boolean;
};

export interface RecipeRuntime {
    execute(input: RecipeExecuteInput): Promise<RecipeExecuteResult>;
    finalizeDelegated(input: {
        tenantId: string;
        product: Product;
        runId: string;
        principalId: string;
        outcome: { ok: true; sil: SilRunResult } | { ok: false; reason: string };
    }): Promise<RecipeRunRow>;
    cancel(
        tenantId: string,
        product: Product,
        runId: string,
        principalId: string,
    ): Promise<RecipeRunRow>;
    get(tenantId: string, product: Product, runId: string): RecipeRunRow | null;
    listByProject(tenantId: string, product: Product, projectId: string): RecipeRunRow[];
}

class RecipeRuntimeImpl implements RecipeRuntime {
    private readonly runs: RecipeRunStore;
    private readonly events: ReturnType<typeof getWorkspaceEventBus>;

    constructor(
        runs: RecipeRunStore = getRecipeRunStore(),
        events: ReturnType<typeof getWorkspaceEventBus> = getWorkspaceEventBus(),
    ) {
        this.runs = runs;
        this.events = events;
    }

    get(tenantId: string, product: Product, runId: string): RecipeRunRow | null {
        return this.runs.get(tenantId, product, runId);
    }

    listByProject(tenantId: string, product: Product, projectId: string): RecipeRunRow[] {
        return this.runs.listByProject(tenantId, product, projectId);
    }

    async execute(input: RecipeExecuteInput): Promise<RecipeExecuteResult> {
        const tasks = getTaskRegistry();
        const sched = getWorkspaceScheduler();
        const task = tasks.get(input.tenantId, input.product, input.taskId);
        if (!task) {
            throw new WorkspaceError("not_found", "task not found", 404);
        }
        if (
            task.state === "completed" ||
            task.state === "cancelled" ||
            task.state === "failed"
        ) {
            throw new WorkspaceError(
                "invalid_state",
                `cannot execute recipe for task in ${task.state}`,
                409,
            );
        }

        let meta: Record<string, unknown> = {};
        try {
            const m = JSON.parse(task.metadata_json);
            if (m && typeof m === "object" && !Array.isArray(m)) meta = m;
        } catch {
            meta = {};
        }
        const message =
            (input.message ?? "").trim() ||
            (typeof meta.message === "string" ? meta.message.trim() : "") ||
            task.display_name;

        const validated = validateRecipeRequest({
            recipeRef: task.recipe_ref,
            toolRef: task.tool_ref,
            agentId: task.agent_id,
            message,
            metadata: meta,
        });
        const recipe = validated.recipe;
        const toolPlan = planToolPortInvocation({
            kind: recipe.execution === "local_sandbox" ? "local_sandbox" : "sil_delegated",
            recipe,
            toolRef: task.tool_ref,
        });

        const env = input.env ?? process.env;
        if (recipe.execution === "local_sandbox" && !input.pipelineDelegate) {
            throw new WorkspaceError(
                "local_sandbox_requires_pipeline",
                "local_sandbox recipes must run via Execution Pipeline (or Tool Runtime invoke)",
                409,
            );
        }
        if (!input.pipelineDelegate && !silConfigured(env)) {
            throw new WorkspaceError(
                "sil_unavailable",
                "SIL_BASE_URL / SIL_INTEL_TOKEN required for recipe execution",
                503,
            );
        }

        const now = nowIso();
        const runId = `rrun_${randomUUID().replace(/-/g, "").slice(0, 24)}`;
        let run = this.runs.insert({
            run_id: runId,
            task_id: task.task_id,
            workspace_id: task.workspace_id,
            project_id: task.project_id,
            agent_id: task.agent_id,
            tenant_id: input.tenantId,
            product: input.product,
            recipe_id: recipe.recipe_id,
            recipe_version: recipe.version,
            state: "pending",
            sil_run_id: null,
            progress_json: JSON.stringify({ phase: "pending" }),
            result_json: "{}",
            fail_reason: null,
            created_at: now,
            updated_at: now,
            completed_at: null,
        });

        assertRecipeRunTransition("pending", "validating");
        run = this.runs.setState(input.tenantId, input.product, runId, "validating", {
            progress_json: JSON.stringify({ phase: "validating", toolport: toolPlan }),
        });
        this.events.emit(input.tenantId, input.product, task.workspace_id, "recipe_validated", {
            run_id: runId,
            recipe_id: recipe.recipe_id,
            task_id: task.task_id,
        });

        // Scheduler callback: ensure task is running.
        if (task.state === "queued" || task.state === "paused" || task.state === "retry_wait") {
            await sched.start(input.tenantId, input.product, task.task_id, input.principalId);
        } else if (task.state === "waiting") {
            throw new WorkspaceError("waiting_deps", "task dependencies incomplete", 409);
        }

        updateAgentProgress(
            input.tenantId,
            input.product,
            task.agent_id,
            `recipe:${recipe.recipe_id}:running`,
        );

        assertRecipeRunTransition("validating", "running");
        run = this.runs.setState(input.tenantId, input.product, runId, "running", {
            progress_json: JSON.stringify({ phase: "running", sil_recipe_id: recipe.sil_recipe_id }),
        });
        this.events.emit(input.tenantId, input.product, task.workspace_id, "recipe_started", {
            run_id: runId,
            recipe_id: recipe.recipe_id,
            task_id: task.task_id,
        });
        this.events.emit(input.tenantId, input.product, task.workspace_id, "recipe_progress", {
            run_id: runId,
            phase: "sil_request",
        });

        // WR-7: Execution Pipeline owns SIL + Tool Runtime + scheduler completion.
        if (input.pipelineDelegate) {
            run = this.runs.setState(input.tenantId, input.product, runId, "running", {
                progress_json: JSON.stringify({
                    phase: "pipeline_delegated",
                    sil_recipe_id: recipe.sil_recipe_id,
                    toolport: toolPlan,
                }),
            });
            return { run, recipe, delegated: true };
        }

        let sil: SilRunResult;
        try {
            sil = await createSilRun(
                {
                    tenantId: input.tenantId,
                    product: input.product,
                    userId: input.principalId,
                    message: validated.message,
                    locale: input.locale,
                    recipeId: recipe.sil_recipe_id,
                },
                env,
                input.fetchImpl ?? fetch,
            );
        } catch (err) {
            const reason =
                err instanceof SilUnavailable
                    ? err.message
                    : err instanceof Error
                      ? err.message
                      : "SIL recipe failed";
            assertRecipeRunTransition("running", "failed");
            run = this.runs.setState(input.tenantId, input.product, runId, "failed", {
                fail_reason: reason,
                progress_json: JSON.stringify({ phase: "failed" }),
                completed_at: nowIso(),
            });
            this.events.emit(input.tenantId, input.product, task.workspace_id, "recipe_failed", {
                run_id: runId,
                reason,
            });
            updateAgentProgress(
                input.tenantId,
                input.product,
                task.agent_id,
                `recipe:${recipe.recipe_id}:failed`,
            );
            // Scheduler callback: fail task (retry policy applies).
            try {
                const cur = tasks.get(input.tenantId, input.product, task.task_id);
                if (cur?.state === "running") {
                    await sched.fail(
                        input.tenantId,
                        input.product,
                        task.task_id,
                        input.principalId,
                        reason,
                    );
                }
            } catch {
                /* swallow secondary scheduler errors */
            }
            throw new WorkspaceError("recipe_failed", reason, 502);
        }

        const resultPayload = {
            sil_run_id: sil.runId,
            sil_status: sil.status,
            sil_recipe_id: sil.recipeId ?? recipe.sil_recipe_id,
            text_len: sil.text.length,
            // Do not persist full inference text by default — orchestration pointer only.
        };
        assertRecipeRunTransition("running", "completed");
        run = this.runs.setState(input.tenantId, input.product, runId, "completed", {
            sil_run_id: sil.runId,
            result_json: JSON.stringify(resultPayload),
            progress_json: JSON.stringify({ phase: "completed" }),
            completed_at: nowIso(),
            fail_reason: null,
        });
        this.events.emit(input.tenantId, input.product, task.workspace_id, "recipe_completed", {
            run_id: runId,
            recipe_id: recipe.recipe_id,
            sil_run_id: sil.runId,
        });
        updateAgentProgress(
            input.tenantId,
            input.product,
            task.agent_id,
            `recipe:${recipe.recipe_id}:completed`,
        );

        // Scheduler callback: complete task.
        try {
            const cur = tasks.get(input.tenantId, input.product, task.task_id);
            if (cur?.state === "running") {
                await sched.complete(
                    input.tenantId,
                    input.product,
                    task.task_id,
                    input.principalId,
                );
            }
        } catch {
            /* swallow — recipe already completed */
        }

        return { run, recipe, sil };
    }

    /**
     * WR-7: finalize a pipeline-delegated recipe run (SIL already performed by
     * Tool Runtime or pipeline SIL leg). Also drives scheduler complete/fail.
     */
    async finalizeDelegated(
        input: {
            tenantId: string;
            product: Product;
            runId: string;
            principalId: string;
            outcome:
                | { ok: true; sil: SilRunResult }
                | { ok: false; reason: string };
        },
    ): Promise<RecipeRunRow> {
        const run = this.runs.get(input.tenantId, input.product, input.runId);
        if (!run) throw new WorkspaceError("not_found", "recipe run not found", 404);
        if (run.state !== "running") {
            throw new WorkspaceError(
                "invalid_state",
                `cannot finalize recipe run in ${run.state}`,
                409,
            );
        }
        const tasks = getTaskRegistry();
        const sched = getWorkspaceScheduler();
        if (input.outcome.ok) {
            const sil = input.outcome.sil;
            const resultPayload = {
                sil_run_id: sil.runId,
                sil_status: sil.status,
                sil_recipe_id: sil.recipeId ?? run.recipe_id,
                text_len: sil.text.length,
                pipeline: true,
            };
            assertRecipeRunTransition("running", "completed");
            const completed = this.runs.setState(
                input.tenantId,
                input.product,
                input.runId,
                "completed",
                {
                    sil_run_id: sil.runId,
                    result_json: JSON.stringify(resultPayload),
                    progress_json: JSON.stringify({ phase: "completed", pipeline: true }),
                    completed_at: nowIso(),
                    fail_reason: null,
                },
            );
            this.events.emit(input.tenantId, input.product, run.workspace_id, "recipe_completed", {
                run_id: run.run_id,
                recipe_id: run.recipe_id,
                sil_run_id: sil.runId,
            });
            updateAgentProgress(
                input.tenantId,
                input.product,
                run.agent_id,
                `recipe:${run.recipe_id}:completed`,
            );
            try {
                const cur = tasks.get(input.tenantId, input.product, run.task_id);
                if (cur?.state === "running") {
                    await sched.complete(
                        input.tenantId,
                        input.product,
                        run.task_id,
                        input.principalId,
                    );
                }
            } catch {
                /* swallow */
            }
            return completed;
        }

        const reason = input.outcome.reason;
        assertRecipeRunTransition("running", "failed");
        const failed = this.runs.setState(input.tenantId, input.product, input.runId, "failed", {
            fail_reason: reason,
            progress_json: JSON.stringify({ phase: "failed", pipeline: true }),
            completed_at: nowIso(),
        });
        this.events.emit(input.tenantId, input.product, run.workspace_id, "recipe_failed", {
            run_id: run.run_id,
            reason,
        });
        updateAgentProgress(
            input.tenantId,
            input.product,
            run.agent_id,
            `recipe:${run.recipe_id}:failed`,
        );
        try {
            const cur = tasks.get(input.tenantId, input.product, run.task_id);
            if (cur?.state === "running") {
                await sched.fail(
                    input.tenantId,
                    input.product,
                    run.task_id,
                    input.principalId,
                    reason,
                );
            }
        } catch {
            /* swallow */
        }
        return failed;
    }

    async cancel(
        tenantId: string,
        product: Product,
        runId: string,
        principalId: string,
    ): Promise<RecipeRunRow> {
        const run = this.runs.get(tenantId, product, runId);
        if (!run) throw new WorkspaceError("not_found", "recipe run not found", 404);
        void principalId;
        if (run.state === "completed" || run.state === "failed" || run.state === "cancelled") {
            throw new IllegalRecipeRunTransitionError(run.state, "cancelled");
        }
        assertRecipeRunTransition(run.state, "cancelled");
        const cancelled = this.runs.setState(tenantId, product, runId, "cancelled", {
            completed_at: nowIso(),
            progress_json: JSON.stringify({ phase: "cancelled" }),
        });
        this.events.emit(tenantId, product, run.workspace_id, "recipe_cancelled", {
            run_id: runId,
        });
        try {
            const task = getTaskRegistry().get(tenantId, product, run.task_id);
            if (
                task &&
                task.state !== "completed" &&
                task.state !== "cancelled" &&
                task.state !== "failed"
            ) {
                await getWorkspaceScheduler().cancel(tenantId, product, run.task_id, principalId);
            }
        } catch {
            /* ignore */
        }
        updateAgentProgress(
            tenantId,
            product,
            run.agent_id,
            `recipe:${run.recipe_id}:cancelled`,
        );
        return cancelled;
    }
}

let runtime: RecipeRuntime | null = null;

export function getRecipeRuntime(): RecipeRuntime {
    if (!runtime) runtime = new RecipeRuntimeImpl();
    return runtime;
}

export function _resetRecipeRuntimeForTests(): void {
    runtime = null;
}

/** Boot recovery: sticky recipe runs → failed (no auto SIL resume). */
export function recoverRecipeRunsOnBoot(): number {
    const store = getRecipeRunStore();
    const events = getWorkspaceEventBus();
    let n = 0;
    for (const product of ["corporate", "education", "factory"] as Product[]) {
        let sticky: RecipeRunRow[] = [];
        try {
            sticky = store.listRecoverableOnPlane(product);
        } catch {
            continue;
        }
        for (const r of sticky) {
            const prod = r.product as Product;
            try {
                assertRecipeRunTransition(r.state, "failed");
            } catch {
                continue;
            }
            store.setState(r.tenant_id, prod, r.run_id, "failed", {
                fail_reason: "boot_recovery_no_auto_resume",
                completed_at: nowIso(),
                progress_json: JSON.stringify({
                    phase: "failed",
                    reason: "boot_recovery",
                    prior_state: r.state,
                }),
            });
            events.emit(r.tenant_id, prod, r.workspace_id, "recipe_failed", {
                run_id: r.run_id,
                reason: "boot_recovery_no_auto_resume",
            });
            n += 1;
        }
    }
    return n;
}

// re-export resolve for callers
export { resolveRecipe };
