/**
 * WR-6 Tool Runtime — invocation store, executor, cancel, audit, recovery.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Executes deterministic tool refs via existing ToolPort (SIL-delegated only).
 * Never performs inference, selects models, schedules GPUs, or bypasses Moat.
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
import { getProjectRegistry } from "./projects.ts";
import { getWorkspaceEventBus } from "./events.ts";
import { planeDb, nowIso } from "./db.ts";
import {
    authorizeToolInvocation,
    resolveToolCapability,
    sanitizeToolArgs,
    type ToolCapability,
} from "./tools.ts";
import { planToolPortInvocation } from "./toolPort.ts";
import {
    IllegalToolInvocationTransitionError,
    TOOL_INVOCATION_STATES,
    WorkspaceError,
    type ToolInvocationRow,
    type ToolInvocationState,
    type ToolAuditRow,
} from "./types.ts";

const LEGAL: ReadonlyMap<ToolInvocationState, ReadonlySet<ToolInvocationState>> = new Map([
    ["pending", new Set(["authorizing", "cancelled", "failed"])],
    ["authorizing", new Set(["running", "failed", "cancelled"])],
    ["running", new Set(["completed", "failed", "cancelled"])],
    ["completed", new Set()],
    ["failed", new Set()],
    ["cancelled", new Set()],
]);

export function canToolInvocationTransition(
    from: ToolInvocationState,
    to: ToolInvocationState,
): boolean {
    return LEGAL.get(from)?.has(to) === true;
}

function assertToolTransition(from: ToolInvocationState, to: ToolInvocationState): void {
    if (!canToolInvocationTransition(from, to)) {
        throw new IllegalToolInvocationTransitionError(from, to);
    }
}

function isToolInvocationState(v: unknown): v is ToolInvocationState {
    return typeof v === "string" && (TOOL_INVOCATION_STATES as readonly string[]).includes(v);
}

function invFrom(raw: Record<string, unknown>): ToolInvocationRow {
    const stateRaw = raw.state;
    if (!isToolInvocationState(stateRaw)) {
        throw new WorkspaceError(
            "corrupt_tool_invocation_state",
            `invalid tool invocation state: ${String(stateRaw)}`,
            500,
        );
    }
    return {
        invocation_id: String(raw.invocation_id),
        workspace_id: String(raw.workspace_id),
        project_id: String(raw.project_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        tool_ref: String(raw.tool_ref),
        tool_class: String(raw.tool_class),
        recipe_run_id:
            raw.recipe_run_id == null || raw.recipe_run_id === ""
                ? null
                : String(raw.recipe_run_id),
        task_id: raw.task_id == null || raw.task_id === "" ? null : String(raw.task_id),
        agent_id: raw.agent_id == null || raw.agent_id === "" ? null : String(raw.agent_id),
        state: stateRaw,
        sil_run_id: raw.sil_run_id == null ? null : String(raw.sil_run_id),
        sil_recipe_id: String(raw.sil_recipe_id),
        args_json: String(raw.args_json ?? "{}"),
        progress_json: String(raw.progress_json ?? "{}"),
        result_json: String(raw.result_json ?? "{}"),
        fail_reason: raw.fail_reason == null ? null : String(raw.fail_reason),
        requested_by: String(raw.requested_by),
        created_at: String(raw.created_at),
        updated_at: String(raw.updated_at),
        completed_at: raw.completed_at == null ? null : String(raw.completed_at),
    };
}

export function toolInvocationPublicJson(row: ToolInvocationRow): Record<string, unknown> {
    let args: Record<string, unknown> = {};
    let progress: Record<string, unknown> = {};
    let result: Record<string, unknown> = {};
    try {
        const a = JSON.parse(row.args_json);
        if (a && typeof a === "object" && !Array.isArray(a)) args = a;
    } catch {
        args = {};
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
        invocation_id: row.invocation_id,
        workspace_id: row.workspace_id,
        project_id: row.project_id,
        tenant_id: row.tenant_id,
        product: row.product,
        tool_ref: row.tool_ref,
        tool_class: row.tool_class,
        recipe_run_id: row.recipe_run_id,
        task_id: row.task_id,
        agent_id: row.agent_id,
        state: row.state,
        sil_run_id: row.sil_run_id,
        sil_recipe_id: row.sil_recipe_id,
        args,
        progress,
        result,
        fail_reason: row.fail_reason,
        requested_by: row.requested_by,
        created_at: row.created_at,
        updated_at: row.updated_at,
        completed_at: row.completed_at,
    };
}

function auditFrom(raw: Record<string, unknown>): ToolAuditRow {
    return {
        audit_id: String(raw.audit_id),
        invocation_id: String(raw.invocation_id),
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

export function toolAuditPublicJson(row: ToolAuditRow): Record<string, unknown> {
    let detail: Record<string, unknown> = {};
    try {
        const d = JSON.parse(row.detail_json);
        if (d && typeof d === "object" && !Array.isArray(d)) detail = d;
    } catch {
        detail = {};
    }
    return {
        audit_id: row.audit_id,
        invocation_id: row.invocation_id,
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

export interface ToolInvocationStore {
    get(tenantId: string, product: Product, invocationId: string): ToolInvocationRow | null;
    listByProject(tenantId: string, product: Product, projectId: string): ToolInvocationRow[];
    insert(row: ToolInvocationRow): ToolInvocationRow;
    setState(
        tenantId: string,
        product: Product,
        invocationId: string,
        state: ToolInvocationState,
        patch?: Partial<{
            sil_run_id: string | null;
            progress_json: string;
            result_json: string;
            fail_reason: string | null;
            completed_at: string | null;
        }>,
    ): ToolInvocationRow;
    listRecoverableOnPlane(product: Product): ToolInvocationRow[];
    appendAudit(row: ToolAuditRow): void;
    listAudit(
        tenantId: string,
        product: Product,
        invocationId: string,
    ): ToolAuditRow[];
}

class SqliteToolInvocationStore implements ToolInvocationStore {
    get(tenantId: string, product: Product, invocationId: string): ToolInvocationRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_tool_invocations
                 WHERE tenant_id = ? AND product = ? AND invocation_id = ?`,
            )
            .get(tenantId, product, invocationId) as Record<string, unknown> | undefined;
        return raw ? invFrom(raw) : null;
    }

    listByProject(tenantId: string, product: Product, projectId: string): ToolInvocationRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_tool_invocations
                 WHERE tenant_id = ? AND product = ? AND project_id = ?
                 ORDER BY created_at DESC`,
            )
            .all(tenantId, product, projectId) as Array<Record<string, unknown>>;
        return rows.map(invFrom);
    }

    insert(row: ToolInvocationRow): ToolInvocationRow {
        ensureWorkspaceStore(row.product as Product);
        planeDb(row.product as Product)
            .prepare(
                `INSERT INTO wr_tool_invocations (
                    invocation_id, workspace_id, project_id, tenant_id, product,
                    tool_ref, tool_class, recipe_run_id, task_id, agent_id, state,
                    sil_run_id, sil_recipe_id, args_json, progress_json, result_json,
                    fail_reason, requested_by, created_at, updated_at, completed_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
            )
            .run(
                row.invocation_id,
                row.workspace_id,
                row.project_id,
                row.tenant_id,
                row.product,
                row.tool_ref,
                row.tool_class,
                row.recipe_run_id,
                row.task_id,
                row.agent_id,
                row.state,
                row.sil_run_id,
                row.sil_recipe_id,
                row.args_json,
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
        invocationId: string,
        state: ToolInvocationState,
        patch: Parameters<ToolInvocationStore["setState"]>[4] = {},
    ): ToolInvocationRow {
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
        vals.push(tenantId, product, invocationId);
        const changes = planeDb(product)
            .prepare(
                `UPDATE wr_tool_invocations SET ${sets.join(", ")}
                 WHERE tenant_id = ? AND product = ? AND invocation_id = ?`,
            )
            .run(...vals).changes;
        if (changes === 0) {
            throw new WorkspaceError("not_found", "tool invocation not found", 404);
        }
        const row = this.get(tenantId, product, invocationId);
        if (!row) throw new WorkspaceError("not_found", "tool invocation not found", 404);
        return row;
    }

    listRecoverableOnPlane(product: Product): ToolInvocationRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_tool_invocations
                 WHERE product = ? AND state IN ('pending', 'authorizing', 'running')`,
            )
            .all(product) as Array<Record<string, unknown>>;
        return rows.map(invFrom);
    }

    appendAudit(row: ToolAuditRow): void {
        ensureWorkspaceStore(row.product as Product);
        planeDb(row.product as Product)
            .prepare(
                `INSERT INTO wr_tool_audit (
                    audit_id, invocation_id, workspace_id, tenant_id, product,
                    action, from_state, to_state, principal_id, detail_json, created_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
            )
            .run(
                row.audit_id,
                row.invocation_id,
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

    listAudit(tenantId: string, product: Product, invocationId: string): ToolAuditRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_tool_audit
                 WHERE tenant_id = ? AND product = ? AND invocation_id = ?
                 ORDER BY created_at ASC`,
            )
            .all(tenantId, product, invocationId) as Array<Record<string, unknown>>;
        return rows.map(auditFrom);
    }
}

let store: ToolInvocationStore | null = null;

export function getToolInvocationStore(): ToolInvocationStore {
    if (!store) store = new SqliteToolInvocationStore();
    return store;
}

export function _resetToolInvocationStoreForTests(): void {
    store = null;
}

function audit(
    inv: ToolInvocationRow,
    action: string,
    principalId: string,
    from: ToolInvocationState | null,
    to: ToolInvocationState | null,
    detail: Record<string, unknown> = {},
): void {
    getToolInvocationStore().appendAudit({
        audit_id: `taud_${randomUUID().replace(/-/g, "").slice(0, 24)}`,
        invocation_id: inv.invocation_id,
        workspace_id: inv.workspace_id,
        tenant_id: inv.tenant_id,
        product: inv.product,
        action,
        from_state: from,
        to_state: to,
        principal_id: principalId,
        detail_json: JSON.stringify(detail),
        created_at: nowIso(),
    });
}

export type ToolInvokeInput = {
    tenantId: string;
    product: Product;
    projectId: string;
    principalId: string;
    toolRef: string;
    message?: string;
    args?: Record<string, unknown>;
    recipeRunId?: string | null;
    taskId?: string | null;
    agentId?: string | null;
    locale?: string;
    env?: NodeJS.ProcessEnv;
    fetchImpl?: typeof fetch;
};

export type ToolInvokeResult = {
    invocation: ToolInvocationRow;
    capability: ToolCapability;
    sil?: SilRunResult;
};

export interface ToolRuntime {
    invoke(input: ToolInvokeInput): Promise<ToolInvokeResult>;
    cancel(
        tenantId: string,
        product: Product,
        invocationId: string,
        principalId: string,
    ): Promise<ToolInvocationRow>;
    get(tenantId: string, product: Product, invocationId: string): ToolInvocationRow | null;
    listByProject(tenantId: string, product: Product, projectId: string): ToolInvocationRow[];
    listAudit(tenantId: string, product: Product, invocationId: string): ToolAuditRow[];
}

class ToolRuntimeImpl implements ToolRuntime {
    private readonly store: ToolInvocationStore;
    private readonly events: ReturnType<typeof getWorkspaceEventBus>;

    constructor(
        storeInst: ToolInvocationStore = getToolInvocationStore(),
        events: ReturnType<typeof getWorkspaceEventBus> = getWorkspaceEventBus(),
    ) {
        this.store = storeInst;
        this.events = events;
    }

    get(tenantId: string, product: Product, invocationId: string): ToolInvocationRow | null {
        return this.store.get(tenantId, product, invocationId);
    }

    listByProject(tenantId: string, product: Product, projectId: string): ToolInvocationRow[] {
        return this.store.listByProject(tenantId, product, projectId);
    }

    listAudit(tenantId: string, product: Product, invocationId: string): ToolAuditRow[] {
        return this.store.listAudit(tenantId, product, invocationId);
    }

    async invoke(input: ToolInvokeInput): Promise<ToolInvokeResult> {
        const project = getProjectRegistry().get(
            input.tenantId,
            input.product,
            input.projectId,
        );
        if (!project || project.state === "destroyed") {
            throw new WorkspaceError("not_found", "project not found", 404);
        }
        if (project.state !== "active") {
            throw new WorkspaceError("invalid_state", "tools require an active project", 409);
        }

        const safeArgs = sanitizeToolArgs(input.args);
        const { capability, recipe } = authorizeToolInvocation({
            product: input.product,
            toolRef: input.toolRef,
            args: safeArgs,
        });
        const toolPlan = planToolPortInvocation({
            kind:
                capability.execution === "local_sandbox" ? "local_sandbox" : "sil_delegated",
            recipe,
            toolRef: capability.tool_ref,
        });

        const env = input.env ?? process.env;
        const isLocal = capability.execution === "local_sandbox";
        if (!isLocal && !silConfigured(env)) {
            throw new WorkspaceError(
                "sil_unavailable",
                "SIL_BASE_URL / SIL_INTEL_TOKEN required for ToolPort execution",
                503,
            );
        }

        const message =
            (input.message ?? "").trim() ||
            (typeof safeArgs.message === "string" ? String(safeArgs.message).trim() : "") ||
            `tool:${capability.tool_ref}`;
        if (!message) {
            throw new WorkspaceError("invalid_message", "tool message required", 400);
        }

        const now = nowIso();
        const invocationId = `tinv_${randomUUID().replace(/-/g, "").slice(0, 24)}`;
        let inv = this.store.insert({
            invocation_id: invocationId,
            workspace_id: project.workspace_id,
            project_id: project.project_id,
            tenant_id: input.tenantId,
            product: input.product,
            tool_ref: capability.tool_ref,
            tool_class: capability.tool_class,
            recipe_run_id: input.recipeRunId ?? null,
            task_id: input.taskId ?? null,
            agent_id: input.agentId ?? null,
            state: "pending",
            sil_run_id: null,
            sil_recipe_id: recipe.sil_recipe_id,
            args_json: JSON.stringify(safeArgs),
            progress_json: JSON.stringify({ phase: "pending" }),
            result_json: "{}",
            fail_reason: null,
            requested_by: input.principalId,
            created_at: now,
            updated_at: now,
            completed_at: null,
        });
        audit(inv, "created", input.principalId, null, "pending", {
            tool_ref: capability.tool_ref,
        });

        assertToolTransition("pending", "authorizing");
        inv = this.store.setState(input.tenantId, input.product, invocationId, "authorizing", {
            progress_json: JSON.stringify({ phase: "authorizing", toolport: toolPlan }),
        });
        audit(inv, "authorize", input.principalId, "pending", "authorizing");
        this.events.emit(
            input.tenantId,
            input.product,
            project.workspace_id,
            "tool_invocation_authorized",
            {
                invocation_id: invocationId,
                tool_ref: capability.tool_ref,
            },
        );

        assertToolTransition("authorizing", "running");
        inv = this.store.setState(input.tenantId, input.product, invocationId, "running", {
            progress_json: JSON.stringify({
                phase: "running",
                sil_recipe_id: recipe.sil_recipe_id,
                tool_ref: capability.tool_ref,
                execution: capability.execution,
            }),
        });
        audit(inv, "start", input.principalId, "authorizing", "running");
        this.events.emit(
            input.tenantId,
            input.product,
            project.workspace_id,
            "tool_invocation_started",
            {
                invocation_id: invocationId,
                tool_ref: capability.tool_ref,
            },
        );
        this.events.emit(
            input.tenantId,
            input.product,
            project.workspace_id,
            "tool_invocation_progress",
            {
                invocation_id: invocationId,
                phase: isLocal ? "local_sandbox_request" : "sil_toolport_request",
                pct: 10,
            },
        );

        // ── Phase 6 Wave 1: local sandbox (no SIL / Spark) ─────────────────
        if (isLocal) {
            const { tryExecuteDevLocalTool } = await import("../devRuntime/executor.ts");
            const { DevSandboxError } = await import("../devRuntime/sandbox.ts");
            let local;
            try {
                local = await tryExecuteDevLocalTool(capability.tool_ref, safeArgs, env);
                if (!local) {
                    throw new WorkspaceError(
                        "tool_not_local",
                        `tool ${capability.tool_ref} is not a local sandbox tool`,
                        500,
                    );
                }
            } catch (err) {
                const reason =
                    err instanceof DevSandboxError || err instanceof WorkspaceError
                        ? err.message
                        : err instanceof Error
                          ? err.message
                          : "local sandbox tool failed";
                const status =
                    err instanceof DevSandboxError
                        ? err.httpStatus
                        : err instanceof WorkspaceError
                          ? err.httpStatus
                          : 502;
                assertToolTransition("running", "failed");
                inv = this.store.setState(input.tenantId, input.product, invocationId, "failed", {
                    fail_reason: reason,
                    progress_json: JSON.stringify({ phase: "failed" }),
                    completed_at: nowIso(),
                });
                audit(inv, "fail", input.principalId, "running", "failed", { reason });
                this.events.emit(
                    input.tenantId,
                    input.product,
                    project.workspace_id,
                    "tool_invocation_failed",
                    {
                        invocation_id: invocationId,
                        reason,
                    },
                );
                throw new WorkspaceError(
                    err instanceof DevSandboxError ? err.code : "tool_invocation_failed",
                    reason,
                    status >= 400 && status < 600 ? status : 502,
                );
            }

            const localRunId = `local_${invocationId}`;
            const resultPayload: Record<string, unknown> = {
                execution: "local_sandbox",
                tool_ref: capability.tool_ref,
                tool_class: capability.tool_class,
                local_run_id: localRunId,
                result: local.result,
                moat: null,
            };
            assertToolTransition("running", "completed");
            inv = this.store.setState(input.tenantId, input.product, invocationId, "completed", {
                sil_run_id: localRunId,
                result_json: JSON.stringify(resultPayload),
                progress_json: JSON.stringify({ phase: "completed", pct: 100, execution: "local_sandbox" }),
                completed_at: nowIso(),
                fail_reason: null,
            });
            audit(inv, "complete", input.principalId, "running", "completed", {
                local_run_id: localRunId,
            });
            this.events.emit(
                input.tenantId,
                input.product,
                project.workspace_id,
                "tool_invocation_completed",
                {
                    invocation_id: invocationId,
                    tool_ref: capability.tool_ref,
                    sil_run_id: localRunId,
                    execution: "local_sandbox",
                },
            );

            const sil: SilRunResult = {
                runId: localRunId,
                status: "completed",
                recipeId: recipe.sil_recipe_id,
                text: JSON.stringify(local.result),
            };
            return { invocation: inv, capability, sil };
        }

        let sil: SilRunResult;
        try {
            sil = await createSilRun(
                {
                    tenantId: input.tenantId,
                    product: input.product,
                    userId: input.principalId,
                    message,
                    locale: input.locale,
                    recipeId: recipe.sil_recipe_id,
                    toolRef: capability.tool_ref,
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
                      : "ToolPort invocation failed";
            assertToolTransition("running", "failed");
            inv = this.store.setState(input.tenantId, input.product, invocationId, "failed", {
                fail_reason: reason,
                progress_json: JSON.stringify({ phase: "failed" }),
                completed_at: nowIso(),
            });
            audit(inv, "fail", input.principalId, "running", "failed", { reason });
            this.events.emit(
                input.tenantId,
                input.product,
                project.workspace_id,
                "tool_invocation_failed",
                {
                    invocation_id: invocationId,
                    reason,
                },
            );
            throw new WorkspaceError("tool_invocation_failed", reason, 502);
        }

        this.events.emit(
            input.tenantId,
            input.product,
            project.workspace_id,
            "tool_invocation_progress",
            {
                invocation_id: invocationId,
                phase: "sil_toolport_done",
                pct: 90,
            },
        );

        const resultPayload: Record<string, unknown> = {
            sil_run_id: sil.runId,
            sil_status: sil.status,
            sil_recipe_id: sil.recipeId ?? recipe.sil_recipe_id,
            tool_ref: capability.tool_ref,
            tool_class: capability.tool_class,
            text_len: sil.text.length,
            // Mint: never persist tokens; draft pointer only if SIL surfaced one in text meta.
            moat: capability.tool_class === "mint" ? "draft_via_toolport_land_is_core_approve" : null,
        };
        assertToolTransition("running", "completed");
        inv = this.store.setState(input.tenantId, input.product, invocationId, "completed", {
            sil_run_id: sil.runId,
            result_json: JSON.stringify(resultPayload),
            progress_json: JSON.stringify({ phase: "completed", pct: 100 }),
            completed_at: nowIso(),
            fail_reason: null,
        });
        audit(inv, "complete", input.principalId, "running", "completed", {
            sil_run_id: sil.runId,
        });
        this.events.emit(
            input.tenantId,
            input.product,
            project.workspace_id,
            "tool_invocation_completed",
            {
                invocation_id: invocationId,
                tool_ref: capability.tool_ref,
                sil_run_id: sil.runId,
            },
        );

        return { invocation: inv, capability, sil };
    }

    async cancel(
        tenantId: string,
        product: Product,
        invocationId: string,
        principalId: string,
    ): Promise<ToolInvocationRow> {
        const inv = this.store.get(tenantId, product, invocationId);
        if (!inv) throw new WorkspaceError("not_found", "tool invocation not found", 404);
        if (inv.state === "completed" || inv.state === "failed" || inv.state === "cancelled") {
            throw new IllegalToolInvocationTransitionError(inv.state, "cancelled");
        }
        const from = inv.state;
        assertToolTransition(from, "cancelled");
        const cancelled = this.store.setState(tenantId, product, invocationId, "cancelled", {
            completed_at: nowIso(),
            progress_json: JSON.stringify({ phase: "cancelled" }),
        });
        audit(cancelled, "cancel", principalId, from, "cancelled");
        this.events.emit(tenantId, product, inv.workspace_id, "tool_invocation_cancelled", {
            invocation_id: invocationId,
        });
        return cancelled;
    }
}

let runtime: ToolRuntime | null = null;

export function getToolRuntime(): ToolRuntime {
    if (!runtime) runtime = new ToolRuntimeImpl();
    return runtime;
}

export function _resetToolRuntimeForTests(): void {
    runtime = null;
}

/** Boot recovery: sticky tool invocations → failed (no auto ToolPort resume). */
export function recoverToolInvocationsOnBoot(): number {
    const invStore = getToolInvocationStore();
    const events = getWorkspaceEventBus();
    let n = 0;
    for (const product of ["corporate", "education", "factory"] as Product[]) {
        let sticky: ToolInvocationRow[] = [];
        try {
            sticky = invStore.listRecoverableOnPlane(product);
        } catch {
            continue;
        }
        for (const r of sticky) {
            const prod = r.product as Product;
            try {
                assertToolTransition(r.state, "failed");
            } catch {
                continue;
            }
            const failed = invStore.setState(r.tenant_id, prod, r.invocation_id, "failed", {
                fail_reason: "boot_recovery_no_auto_resume",
                completed_at: nowIso(),
                progress_json: JSON.stringify({
                    phase: "failed",
                    reason: "boot_recovery",
                    prior_state: r.state,
                }),
            });
            invStore.appendAudit({
                audit_id: `taud_${randomUUID().replace(/-/g, "").slice(0, 24)}`,
                invocation_id: r.invocation_id,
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
            events.emit(r.tenant_id, prod, r.workspace_id, "tool_invocation_failed", {
                invocation_id: r.invocation_id,
                reason: "boot_recovery_no_auto_resume",
            });
            void failed;
            n += 1;
        }
    }
    return n;
}

// re-export resolve for callers
export { resolveToolCapability };
