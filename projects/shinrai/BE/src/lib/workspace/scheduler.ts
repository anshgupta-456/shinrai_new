/**
 * WR-4 Workspace Scheduler — orchestration task queue only.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Decides what orchestration step runs next, retries, waits, deps, pause/resume.
 * NEVER owns inference, Spark admission, GPU residency, batching, or tool execution.
 */
import { randomUUID } from "node:crypto";
import type { Product } from "../product.ts";
import { ensureWorkspaceStore } from "./registry.ts";
import { getProjectRegistry } from "./projects.ts";
import { getAgentRegistry } from "./agents.ts";
import { getWorkspaceEventBus } from "./events.ts";
import { planeDb, nowIso } from "./db.ts";
import {
    IllegalTaskTransitionError,
    TASK_STATES,
    WorkspaceError,
    type SchedulerStateRow,
    type TaskDependencyRow,
    type TaskRow,
    type TaskState,
} from "./types.ts";

/** Legal orchestration task edges. */
const LEGAL: ReadonlyMap<TaskState, ReadonlySet<TaskState>> = new Map([
    ["queued", new Set(["waiting", "running", "paused", "cancelled", "failed"])],
    ["waiting", new Set(["queued", "running", "paused", "cancelled", "failed"])],
    ["running", new Set(["paused", "retry_wait", "completed", "cancelled", "failed", "waiting"])],
    ["paused", new Set(["queued", "running", "cancelled", "failed"])],
    ["retry_wait", new Set(["queued", "running", "cancelled", "failed"])],
    ["completed", new Set()],
    ["cancelled", new Set()],
    ["failed", new Set(["queued", "cancelled"])],
]);

export function canTaskTransition(from: TaskState, to: TaskState): boolean {
    return LEGAL.get(from)?.has(to) === true;
}

function assertTaskTransition(from: TaskState, to: TaskState): void {
    if (!canTaskTransition(from, to)) {
        throw new IllegalTaskTransitionError(from, to);
    }
}

function isTaskState(v: unknown): v is TaskState {
    return typeof v === "string" && (TASK_STATES as readonly string[]).includes(v);
}

function taskFrom(raw: Record<string, unknown>): TaskRow {
    const stateRaw = raw.state;
    if (!isTaskState(stateRaw)) {
        throw new WorkspaceError("corrupt_task_state", `invalid task state: ${String(stateRaw)}`, 500);
    }
    return {
        task_id: String(raw.task_id),
        workspace_id: String(raw.workspace_id),
        project_id: String(raw.project_id),
        agent_id: raw.agent_id == null || raw.agent_id === "" ? null : String(raw.agent_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        owner_principal_id: String(raw.owner_principal_id),
        display_name: String(raw.display_name ?? ""),
        recipe_ref: raw.recipe_ref == null || raw.recipe_ref === "" ? null : String(raw.recipe_ref),
        tool_ref: raw.tool_ref == null || raw.tool_ref === "" ? null : String(raw.tool_ref),
        state: stateRaw,
        priority: Number(raw.priority ?? 0),
        background: Number(raw.background ?? 0) ? 1 : 0,
        retry_count: Number(raw.retry_count ?? 0),
        max_retries: Number(raw.max_retries ?? 0),
        retry_reason: raw.retry_reason == null ? null : String(raw.retry_reason),
        backoff_until: raw.backoff_until == null ? null : String(raw.backoff_until),
        backoff_json: String(raw.backoff_json ?? "{}"),
        metadata_json: String(raw.metadata_json ?? "{}"),
        labels_json: String(raw.labels_json ?? "[]"),
        last_activity_at: raw.last_activity_at == null ? null : String(raw.last_activity_at),
        fail_reason: raw.fail_reason == null ? null : String(raw.fail_reason),
        created_at: String(raw.created_at),
        updated_at: String(raw.updated_at),
        completed_at: raw.completed_at == null ? null : String(raw.completed_at),
        cancelled_at: raw.cancelled_at == null ? null : String(raw.cancelled_at),
    };
}

/** Strip forbidden inference / Spark keys from orchestration metadata. */
export function sanitizeTaskMetadata(input: Record<string, unknown>): Record<string, unknown> {
    const banned = new Set([
        "spark",
        "gpu",
        "llm",
        "model",
        "tool_runtime",
        "inference",
        "kv_cache",
        "tokens",
        "hermes",
        "sil_run",
    ]);
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(input)) {
        if (banned.has(k.toLowerCase())) continue;
        out[k] = v;
    }
    return out;
}

export function taskPublicJson(row: TaskRow): Record<string, unknown> {
    let labels: unknown[] = [];
    let metadata: Record<string, unknown> = {};
    let backoff: Record<string, unknown> = {};
    try {
        const l = JSON.parse(row.labels_json);
        if (Array.isArray(l)) labels = l;
    } catch {
        labels = [];
    }
    try {
        const m = JSON.parse(row.metadata_json);
        if (m && typeof m === "object" && !Array.isArray(m)) metadata = m;
    } catch {
        metadata = {};
    }
    try {
        const b = JSON.parse(row.backoff_json);
        if (b && typeof b === "object" && !Array.isArray(b)) backoff = b;
    } catch {
        backoff = {};
    }
    return {
        task_id: row.task_id,
        workspace_id: row.workspace_id,
        project_id: row.project_id,
        agent_id: row.agent_id,
        tenant_id: row.tenant_id,
        product: row.product,
        owner_principal_id: row.owner_principal_id,
        display_name: row.display_name,
        recipe_ref: row.recipe_ref,
        tool_ref: row.tool_ref,
        state: row.state,
        priority: row.priority,
        background: row.background === 1,
        retry_count: row.retry_count,
        max_retries: row.max_retries,
        retry_reason: row.retry_reason,
        backoff_until: row.backoff_until,
        backoff,
        metadata,
        labels,
        last_activity_at: row.last_activity_at,
        fail_reason: row.fail_reason,
        created_at: row.created_at,
        updated_at: row.updated_at,
        completed_at: row.completed_at,
        cancelled_at: row.cancelled_at,
    };
}

const taskLocks = new Map<string, Promise<unknown>>();

async function withTaskLock<T>(
    tenantId: string,
    product: string,
    taskId: string,
    fn: () => Promise<T> | T,
): Promise<T> {
    const key = `${tenantId}\0${product}\0${taskId}`;
    const prev = taskLocks.get(key) ?? Promise.resolve();
    let release!: () => void;
    const gate = new Promise<void>((r) => {
        release = r;
    });
    const tail = prev.then(() => gate);
    taskLocks.set(
        key,
        tail.catch(() => undefined),
    );
    await prev.catch(() => undefined);
    try {
        return await fn();
    } finally {
        release();
        if (taskLocks.get(key) === tail) taskLocks.delete(key);
    }
}

export interface TaskRegistry {
    get(tenantId: string, product: Product, taskId: string): TaskRow | null;
    listByProject(
        tenantId: string,
        product: Product,
        projectId: string,
        opts?: { states?: TaskState[] },
    ): TaskRow[];
    setState(
        tenantId: string,
        product: Product,
        taskId: string,
        state: TaskState,
        patch?: Partial<{
            display_name: string;
            agent_id: string | null;
            recipe_ref: string | null;
            tool_ref: string | null;
            priority: number;
            background: number;
            retry_count: number;
            max_retries: number;
            retry_reason: string | null;
            backoff_until: string | null;
            backoff_json: string;
            metadata_json: string;
            labels_json: string;
            last_activity_at: string | null;
            fail_reason: string | null;
            completed_at: string | null;
            cancelled_at: string | null;
        }>,
    ): TaskRow;
    listRecoverableOnPlane(product: Product): TaskRow[];
    listQueuedReady(
        tenantId: string,
        product: Product,
        workspaceId: string,
        limit?: number,
    ): TaskRow[];
}

class SqliteTaskRegistry implements TaskRegistry {
    get(tenantId: string, product: Product, taskId: string): TaskRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_tasks WHERE tenant_id = ? AND product = ? AND task_id = ?`,
            )
            .get(tenantId, product, taskId) as Record<string, unknown> | undefined;
        return raw ? taskFrom(raw) : null;
    }

    listByProject(
        tenantId: string,
        product: Product,
        projectId: string,
        opts?: { states?: TaskState[] },
    ): TaskRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_tasks
                 WHERE tenant_id = ? AND product = ? AND project_id = ?
                 ORDER BY priority DESC, created_at ASC`,
            )
            .all(tenantId, product, projectId) as Array<Record<string, unknown>>;
        let out = rows.map(taskFrom);
        if (opts?.states && opts.states.length > 0) {
            const allow = new Set(opts.states);
            out = out.filter((t) => allow.has(t.state));
        }
        return out;
    }

    setState(
        tenantId: string,
        product: Product,
        taskId: string,
        state: TaskState,
        patch: Parameters<TaskRegistry["setState"]>[4] = {},
    ): TaskRow {
        ensureWorkspaceStore(product);
        const now = nowIso();
        const sets = ["state = ?", "updated_at = ?"];
        const vals: unknown[] = [state, now];
        const map: Array<[keyof NonNullable<typeof patch>, string]> = [
            ["display_name", "display_name"],
            ["agent_id", "agent_id"],
            ["recipe_ref", "recipe_ref"],
            ["tool_ref", "tool_ref"],
            ["priority", "priority"],
            ["background", "background"],
            ["retry_count", "retry_count"],
            ["max_retries", "max_retries"],
            ["retry_reason", "retry_reason"],
            ["backoff_until", "backoff_until"],
            ["backoff_json", "backoff_json"],
            ["metadata_json", "metadata_json"],
            ["labels_json", "labels_json"],
            ["last_activity_at", "last_activity_at"],
            ["fail_reason", "fail_reason"],
            ["completed_at", "completed_at"],
            ["cancelled_at", "cancelled_at"],
        ];
        for (const [key, col] of map) {
            if (patch[key] !== undefined) {
                sets.push(`${col} = ?`);
                vals.push(patch[key]);
            }
        }
        vals.push(tenantId, product, taskId);
        const changes = planeDb(product)
            .prepare(
                `UPDATE wr_tasks SET ${sets.join(", ")}
                 WHERE tenant_id = ? AND product = ? AND task_id = ?`,
            )
            .run(...vals).changes;
        if (changes === 0) {
            throw new WorkspaceError("not_found", "task not found", 404);
        }
        const row = this.get(tenantId, product, taskId);
        if (!row) throw new WorkspaceError("not_found", "task not found", 404);
        return row;
    }

    listRecoverableOnPlane(product: Product): TaskRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_tasks
                 WHERE product = ? AND state IN ('running', 'waiting')`,
            )
            .all(product) as Array<Record<string, unknown>>;
        return rows.map(taskFrom);
    }

    listQueuedReady(
        tenantId: string,
        product: Product,
        workspaceId: string,
        limit = 32,
    ): TaskRow[] {
        ensureWorkspaceStore(product);
        const now = nowIso();
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_tasks
                 WHERE tenant_id = ? AND product = ? AND workspace_id = ?
                   AND state = 'queued'
                   AND (backoff_until IS NULL OR backoff_until <= ?)
                 ORDER BY priority DESC, created_at ASC
                 LIMIT ?`,
            )
            .all(tenantId, product, workspaceId, now, limit) as Array<Record<string, unknown>>;
        return rows.map(taskFrom);
    }
}

let taskRegistry: TaskRegistry | null = null;

export function getTaskRegistry(): TaskRegistry {
    if (!taskRegistry) taskRegistry = new SqliteTaskRegistry();
    return taskRegistry;
}

export function _resetTaskRegistryForTests(): void {
    taskRegistry = null;
    taskLocks.clear();
}

function depFrom(raw: Record<string, unknown>): TaskDependencyRow {
    return {
        dependency_id: String(raw.dependency_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        workspace_id: String(raw.workspace_id),
        project_id: String(raw.project_id),
        task_id: String(raw.task_id),
        depends_on_task_id: String(raw.depends_on_task_id),
        created_at: String(raw.created_at),
    };
}

export interface TaskDependencyStore {
    listForTask(tenantId: string, product: Product, taskId: string): TaskDependencyRow[];
    listDependents(tenantId: string, product: Product, depTaskId: string): TaskDependencyRow[];
    add(
        tenantId: string,
        product: Product,
        row: Omit<TaskDependencyRow, "dependency_id" | "created_at"> & { created_at?: string },
    ): TaskDependencyRow;
}

class SqliteTaskDependencyStore implements TaskDependencyStore {
    listForTask(tenantId: string, product: Product, taskId: string): TaskDependencyRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_task_dependencies
                 WHERE tenant_id = ? AND product = ? AND task_id = ?`,
            )
            .all(tenantId, product, taskId) as Array<Record<string, unknown>>;
        return rows.map(depFrom);
    }

    listDependents(tenantId: string, product: Product, depTaskId: string): TaskDependencyRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_task_dependencies
                 WHERE tenant_id = ? AND product = ? AND depends_on_task_id = ?`,
            )
            .all(tenantId, product, depTaskId) as Array<Record<string, unknown>>;
        return rows.map(depFrom);
    }

    add(
        tenantId: string,
        product: Product,
        row: Omit<TaskDependencyRow, "dependency_id" | "created_at"> & { created_at?: string },
    ): TaskDependencyRow {
        ensureWorkspaceStore(product);
        const dependencyId = `tdep_${randomUUID().replace(/-/g, "").slice(0, 24)}`;
        const created = row.created_at ?? nowIso();
        planeDb(product)
            .prepare(
                `INSERT INTO wr_task_dependencies (
                    dependency_id, tenant_id, product, workspace_id, project_id,
                    task_id, depends_on_task_id, created_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
            )
            .run(
                dependencyId,
                tenantId,
                product,
                row.workspace_id,
                row.project_id,
                row.task_id,
                row.depends_on_task_id,
                created,
            );
        return {
            dependency_id: dependencyId,
            tenant_id: tenantId,
            product,
            workspace_id: row.workspace_id,
            project_id: row.project_id,
            task_id: row.task_id,
            depends_on_task_id: row.depends_on_task_id,
            created_at: created,
        };
    }
}

let depStore: TaskDependencyStore | null = null;

export function getTaskDependencyStore(): TaskDependencyStore {
    if (!depStore) depStore = new SqliteTaskDependencyStore();
    return depStore;
}

export function _resetTaskDependencyStoreForTests(): void {
    depStore = null;
}

function schedulerFrom(raw: Record<string, unknown>): SchedulerStateRow {
    return {
        workspace_id: String(raw.workspace_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        paused: Number(raw.paused ?? 0) ? 1 : 0,
        last_tick_at: raw.last_tick_at == null ? null : String(raw.last_tick_at),
        metadata_json: String(raw.metadata_json ?? "{}"),
        updated_at: String(raw.updated_at),
    };
}

export interface SchedulerRegistry {
    get(tenantId: string, product: Product, workspaceId: string): SchedulerStateRow;
    setPaused(
        tenantId: string,
        product: Product,
        workspaceId: string,
        paused: boolean,
    ): SchedulerStateRow;
    touchTick(tenantId: string, product: Product, workspaceId: string): SchedulerStateRow;
}

class SqliteSchedulerRegistry implements SchedulerRegistry {
    get(tenantId: string, product: Product, workspaceId: string): SchedulerStateRow {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_scheduler_state
                 WHERE tenant_id = ? AND product = ? AND workspace_id = ?`,
            )
            .get(tenantId, product, workspaceId) as Record<string, unknown> | undefined;
        if (raw) return schedulerFrom(raw);
        const now = nowIso();
        planeDb(product)
            .prepare(
                `INSERT INTO wr_scheduler_state (
                    workspace_id, tenant_id, product, paused, last_tick_at, metadata_json, updated_at
                 ) VALUES (?, ?, ?, 0, NULL, '{}', ?)`,
            )
            .run(workspaceId, tenantId, product, now);
        return {
            workspace_id: workspaceId,
            tenant_id: tenantId,
            product,
            paused: 0,
            last_tick_at: null,
            metadata_json: "{}",
            updated_at: now,
        };
    }

    setPaused(
        tenantId: string,
        product: Product,
        workspaceId: string,
        paused: boolean,
    ): SchedulerStateRow {
        this.get(tenantId, product, workspaceId);
        const now = nowIso();
        planeDb(product)
            .prepare(
                `UPDATE wr_scheduler_state SET paused = ?, updated_at = ?
                 WHERE tenant_id = ? AND product = ? AND workspace_id = ?`,
            )
            .run(paused ? 1 : 0, now, tenantId, product, workspaceId);
        return this.get(tenantId, product, workspaceId);
    }

    touchTick(tenantId: string, product: Product, workspaceId: string): SchedulerStateRow {
        this.get(tenantId, product, workspaceId);
        const now = nowIso();
        planeDb(product)
            .prepare(
                `UPDATE wr_scheduler_state SET last_tick_at = ?, updated_at = ?
                 WHERE tenant_id = ? AND product = ? AND workspace_id = ?`,
            )
            .run(now, now, tenantId, product, workspaceId);
        return this.get(tenantId, product, workspaceId);
    }
}

let schedulerRegistry: SchedulerRegistry | null = null;

export function getSchedulerRegistry(): SchedulerRegistry {
    if (!schedulerRegistry) schedulerRegistry = new SqliteSchedulerRegistry();
    return schedulerRegistry;
}

export function _resetSchedulerRegistryForTests(): void {
    schedulerRegistry = null;
}

/** Default dead-task threshold for running orchestration without heartbeat. */
export const DEFAULT_DEAD_TASK_MS = 30 * 60 * 1000;

export interface WorkspaceScheduler {
    create(input: {
        tenantId: string;
        product: Product;
        projectId: string;
        ownerPrincipalId: string;
        displayName: string;
        agentId?: string | null;
        recipeRef?: string | null;
        toolRef?: string | null;
        priority?: number;
        background?: boolean;
        maxRetries?: number;
        dependsOn?: string[];
        labels?: string[];
        metadata?: Record<string, unknown>;
        backoff?: Record<string, unknown>;
    }): Promise<TaskRow>;
    get(tenantId: string, product: Product, taskId: string): TaskRow | null;
    listByProject(tenantId: string, product: Product, projectId: string): TaskRow[];
    listDependencies(
        tenantId: string,
        product: Product,
        taskId: string,
    ): TaskDependencyRow[];
    update(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
        patch: {
            display_name?: string;
            priority?: number;
            background?: boolean;
            max_retries?: number;
            labels?: string[];
            metadata?: Record<string, unknown>;
            recipe_ref?: string | null;
            tool_ref?: string | null;
        },
    ): Promise<TaskRow>;
    start(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow>;
    dequeueNext(
        tenantId: string,
        product: Product,
        workspaceId: string,
        principalId: string,
    ): Promise<TaskRow | null>;
    pause(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow>;
    resume(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow>;
    cancel(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow>;
    complete(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow>;
    fail(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
        reason: string,
        opts?: { backoffUntil?: string | null; backoff?: Record<string, unknown> },
    ): Promise<TaskRow>;
    requeueFromRetry(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow>;
    heartbeat(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow>;
    detectDeadTasks(
        tenantId: string,
        product: Product,
        workspaceId: string,
        deadAfterMs?: number,
    ): TaskRow[];
    depsSatisfied(tenantId: string, product: Product, taskId: string): boolean;
}

function wouldCreateCycle(
    tenantId: string,
    product: Product,
    taskId: string,
    dependsOn: string[],
    deps: TaskDependencyStore,
): boolean {
    // BFS from each dep following depends_on edges; cycle if we reach taskId.
    const seen = new Set<string>();
    const queue = [...dependsOn];
    while (queue.length > 0) {
        const cur = queue.shift()!;
        if (cur === taskId) return true;
        if (seen.has(cur)) continue;
        seen.add(cur);
        for (const edge of deps.listForTask(tenantId, product, cur)) {
            queue.push(edge.depends_on_task_id);
        }
    }
    return false;
}

class WorkspaceSchedulerImpl implements WorkspaceScheduler {
    private readonly tasks: TaskRegistry;
    private readonly deps: TaskDependencyStore;
    private readonly sched: SchedulerRegistry;
    private readonly events: ReturnType<typeof getWorkspaceEventBus>;

    constructor(
        tasks: TaskRegistry = getTaskRegistry(),
        deps: TaskDependencyStore = getTaskDependencyStore(),
        sched: SchedulerRegistry = getSchedulerRegistry(),
        events: ReturnType<typeof getWorkspaceEventBus> = getWorkspaceEventBus(),
    ) {
        this.tasks = tasks;
        this.deps = deps;
        this.sched = sched;
        this.events = events;
    }

    get(tenantId: string, product: Product, taskId: string): TaskRow | null {
        return this.tasks.get(tenantId, product, taskId);
    }

    listByProject(tenantId: string, product: Product, projectId: string): TaskRow[] {
        return this.tasks.listByProject(tenantId, product, projectId);
    }

    listDependencies(
        tenantId: string,
        product: Product,
        taskId: string,
    ): TaskDependencyRow[] {
        return this.deps.listForTask(tenantId, product, taskId);
    }

    depsSatisfied(tenantId: string, product: Product, taskId: string): boolean {
        const edges = this.deps.listForTask(tenantId, product, taskId);
        for (const e of edges) {
            const dep = this.tasks.get(tenantId, product, e.depends_on_task_id);
            if (!dep || dep.state !== "completed") return false;
        }
        return true;
    }

    private promoteWaitingDependents(
        tenantId: string,
        product: Product,
        completedTaskId: string,
    ): void {
        const dependents = this.deps.listDependents(tenantId, product, completedTaskId);
        for (const edge of dependents) {
            const t = this.tasks.get(tenantId, product, edge.task_id);
            if (!t || t.state !== "waiting") continue;
            if (!this.depsSatisfied(tenantId, product, t.task_id)) continue;
            assertTaskTransition("waiting", "queued");
            const queued = this.tasks.setState(tenantId, product, t.task_id, "queued", {
                last_activity_at: nowIso(),
            });
            this.events.emit(tenantId, product, t.workspace_id, "task_resumed", {
                task_id: queued.task_id,
                reason: "deps_satisfied",
                state: "queued",
            });
        }
    }

    async create(input: {
        tenantId: string;
        product: Product;
        projectId: string;
        ownerPrincipalId: string;
        displayName: string;
        agentId?: string | null;
        recipeRef?: string | null;
        toolRef?: string | null;
        priority?: number;
        background?: boolean;
        maxRetries?: number;
        dependsOn?: string[];
        labels?: string[];
        metadata?: Record<string, unknown>;
        backoff?: Record<string, unknown>;
    }): Promise<TaskRow> {
        const project = getProjectRegistry().get(input.tenantId, input.product, input.projectId);
        if (!project || project.state === "destroyed") {
            throw new WorkspaceError("not_found", "project not found", 404);
        }
        if (project.state !== "active") {
            throw new WorkspaceError("invalid_state", "tasks require an active project", 409);
        }
        const displayName = input.displayName.trim();
        if (!displayName) {
            throw new WorkspaceError("invalid_name", "display_name required");
        }
        let agentId: string | null = input.agentId ?? null;
        if (agentId) {
            const agent = getAgentRegistry().get(input.tenantId, input.product, agentId);
            if (!agent || agent.state === "destroyed") {
                throw new WorkspaceError("not_found", "agent not found", 404);
            }
            if (agent.project_id !== project.project_id) {
                throw new WorkspaceError("invalid_agent", "agent must belong to the project", 409);
            }
        }

        const dependsOn = [...new Set((input.dependsOn ?? []).filter((x) => typeof x === "string"))];
        for (const depId of dependsOn) {
            const dep = this.tasks.get(input.tenantId, input.product, depId);
            if (!dep) {
                throw new WorkspaceError("not_found", `dependency task not found: ${depId}`, 404);
            }
            if (dep.project_id !== project.project_id) {
                throw new WorkspaceError(
                    "invalid_dependency",
                    "dependencies must be in the same project",
                    409,
                );
            }
        }

        ensureWorkspaceStore(input.product);
        const taskId = `tsk_${randomUUID().replace(/-/g, "").slice(0, 24)}`;
        if (wouldCreateCycle(input.tenantId, input.product, taskId, dependsOn, this.deps)) {
            throw new WorkspaceError("dependency_cycle", "dependency cycle rejected", 409);
        }

        const now = nowIso();
        const meta = sanitizeTaskMetadata(input.metadata ?? {});
        const backoff = sanitizeTaskMetadata(input.backoff ?? {});
        const labels = (input.labels ?? []).filter((x) => typeof x === "string");
        const priority = Number.isFinite(input.priority) ? Math.trunc(input.priority as number) : 0;
        const maxRetries =
            Number.isFinite(input.maxRetries) && (input.maxRetries as number) >= 0
                ? Math.trunc(input.maxRetries as number)
                : 0;
        const background = input.background ? 1 : 0;

        // Initial insert as queued; may flip to waiting after deps recorded.
        planeDb(input.product)
            .prepare(
                `INSERT INTO wr_tasks (
                    task_id, workspace_id, project_id, agent_id, tenant_id, product,
                    owner_principal_id, display_name, recipe_ref, tool_ref, state,
                    priority, background, retry_count, max_retries, retry_reason,
                    backoff_until, backoff_json, metadata_json, labels_json,
                    last_activity_at, fail_reason, created_at, updated_at,
                    completed_at, cancelled_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, 0, ?, NULL,
                    NULL, ?, ?, ?, ?, NULL, ?, ?, NULL, NULL)`,
            )
            .run(
                taskId,
                project.workspace_id,
                project.project_id,
                agentId,
                input.tenantId,
                input.product,
                input.ownerPrincipalId,
                displayName,
                input.recipeRef ?? null,
                input.toolRef ?? null,
                priority,
                background,
                maxRetries,
                JSON.stringify(backoff),
                JSON.stringify(meta),
                JSON.stringify(labels),
                now,
                now,
                now,
            );

        for (const depId of dependsOn) {
            this.deps.add(input.tenantId, input.product, {
                tenant_id: input.tenantId,
                product: input.product,
                workspace_id: project.workspace_id,
                project_id: project.project_id,
                task_id: taskId,
                depends_on_task_id: depId,
            });
        }

        this.sched.get(input.tenantId, input.product, project.workspace_id);

        let row = this.tasks.get(input.tenantId, input.product, taskId)!;
        const ready = this.depsSatisfied(input.tenantId, input.product, taskId);
        if (!ready) {
            assertTaskTransition("queued", "waiting");
            row = this.tasks.setState(input.tenantId, input.product, taskId, "waiting", {
                last_activity_at: now,
            });
            this.events.emit(input.tenantId, input.product, project.workspace_id, "task_created", {
                task: taskPublicJson(row),
            });
            this.events.emit(input.tenantId, input.product, project.workspace_id, "task_waiting", {
                task_id: taskId,
                reason: "dependencies",
            });
        } else {
            this.events.emit(input.tenantId, input.product, project.workspace_id, "task_created", {
                task: taskPublicJson(row),
            });
        }
        return row;
    }

    async update(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
        patch: {
            display_name?: string;
            priority?: number;
            background?: boolean;
            max_retries?: number;
            labels?: string[];
            metadata?: Record<string, unknown>;
            recipe_ref?: string | null;
            tool_ref?: string | null;
        },
    ): Promise<TaskRow> {
        return withTaskLock(tenantId, product, taskId, () => {
            const row = this.tasks.get(tenantId, product, taskId);
            if (!row) throw new WorkspaceError("not_found", "task not found", 404);
            if (
                row.state === "completed" ||
                row.state === "cancelled" ||
                row.state === "failed"
            ) {
                throw new WorkspaceError("invalid_state", `cannot update task in ${row.state}`, 409);
            }
            void principalId;
            const name =
                patch.display_name !== undefined ? patch.display_name.trim() : undefined;
            if (name !== undefined && !name) {
                throw new WorkspaceError("invalid_name", "display_name required");
            }
            return this.tasks.setState(tenantId, product, taskId, row.state, {
                display_name: name,
                priority:
                    patch.priority !== undefined && Number.isFinite(patch.priority)
                        ? Math.trunc(patch.priority)
                        : undefined,
                background:
                    patch.background !== undefined ? (patch.background ? 1 : 0) : undefined,
                max_retries:
                    patch.max_retries !== undefined && Number.isFinite(patch.max_retries)
                        ? Math.max(0, Math.trunc(patch.max_retries))
                        : undefined,
                labels_json:
                    patch.labels !== undefined ? JSON.stringify(patch.labels) : undefined,
                metadata_json:
                    patch.metadata !== undefined
                        ? JSON.stringify(sanitizeTaskMetadata(patch.metadata))
                        : undefined,
                recipe_ref: patch.recipe_ref !== undefined ? patch.recipe_ref : undefined,
                tool_ref: patch.tool_ref !== undefined ? patch.tool_ref : undefined,
                last_activity_at: nowIso(),
            });
        });
    }

    async start(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow> {
        return withTaskLock(tenantId, product, taskId, () => {
            const row = this.tasks.get(tenantId, product, taskId);
            if (!row) throw new WorkspaceError("not_found", "task not found", 404);
            void principalId;
            const sched = this.sched.get(tenantId, product, row.workspace_id);
            if (sched.paused) {
                throw new WorkspaceError("scheduler_paused", "workspace scheduler is paused", 409);
            }
            if (row.state !== "queued" && row.state !== "retry_wait" && row.state !== "paused") {
                throw new IllegalTaskTransitionError(row.state, "running");
            }
            if (!this.depsSatisfied(tenantId, product, taskId)) {
                assertTaskTransition(row.state, "waiting");
                const waiting = this.tasks.setState(tenantId, product, taskId, "waiting", {
                    last_activity_at: nowIso(),
                });
                this.events.emit(tenantId, product, row.workspace_id, "task_waiting", {
                    task_id: taskId,
                    reason: "dependencies",
                });
                return waiting;
            }
            assertTaskTransition(row.state, "running");
            const started = this.tasks.setState(tenantId, product, taskId, "running", {
                last_activity_at: nowIso(),
                fail_reason: null,
                retry_reason: row.state === "retry_wait" ? row.retry_reason : null,
            });
            this.sched.touchTick(tenantId, product, row.workspace_id);
            this.events.emit(tenantId, product, row.workspace_id, "task_started", {
                task: taskPublicJson(started),
            });
            return started;
        });
    }

    async dequeueNext(
        tenantId: string,
        product: Product,
        workspaceId: string,
        principalId: string,
    ): Promise<TaskRow | null> {
        const sched = this.sched.get(tenantId, product, workspaceId);
        if (sched.paused) {
            throw new WorkspaceError("scheduler_paused", "workspace scheduler is paused", 409);
        }
        const ready = this.tasks.listQueuedReady(tenantId, product, workspaceId, 16);
        for (const candidate of ready) {
            if (!this.depsSatisfied(tenantId, product, candidate.task_id)) {
                await withTaskLock(tenantId, product, candidate.task_id, () => {
                    const cur = this.tasks.get(tenantId, product, candidate.task_id);
                    if (!cur || cur.state !== "queued") return;
                    assertTaskTransition("queued", "waiting");
                    this.tasks.setState(tenantId, product, candidate.task_id, "waiting", {
                        last_activity_at: nowIso(),
                    });
                    this.events.emit(tenantId, product, workspaceId, "task_waiting", {
                        task_id: candidate.task_id,
                        reason: "dependencies",
                    });
                });
                continue;
            }
            return this.start(tenantId, product, candidate.task_id, principalId);
        }
        this.sched.touchTick(tenantId, product, workspaceId);
        return null;
    }

    async pause(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow> {
        return withTaskLock(tenantId, product, taskId, () => {
            const row = this.tasks.get(tenantId, product, taskId);
            if (!row) throw new WorkspaceError("not_found", "task not found", 404);
            void principalId;
            if (
                row.state !== "queued" &&
                row.state !== "waiting" &&
                row.state !== "running" &&
                row.state !== "retry_wait"
            ) {
                throw new IllegalTaskTransitionError(row.state, "paused");
            }
            assertTaskTransition(row.state, "paused");
            const paused = this.tasks.setState(tenantId, product, taskId, "paused", {
                last_activity_at: nowIso(),
            });
            this.events.emit(tenantId, product, row.workspace_id, "task_paused", {
                task: taskPublicJson(paused),
            });
            return paused;
        });
    }

    async resume(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow> {
        return withTaskLock(tenantId, product, taskId, () => {
            const row = this.tasks.get(tenantId, product, taskId);
            if (!row) throw new WorkspaceError("not_found", "task not found", 404);
            void principalId;
            if (row.state !== "paused") {
                throw new IllegalTaskTransitionError(row.state, "queued");
            }
            const next: TaskState = this.depsSatisfied(tenantId, product, taskId)
                ? "queued"
                : "waiting";
            // paused → queued is legal; paused → waiting is not — go via queued then waiting.
            assertTaskTransition("paused", "queued");
            let out = this.tasks.setState(tenantId, product, taskId, "queued", {
                last_activity_at: nowIso(),
            });
            this.events.emit(tenantId, product, row.workspace_id, "task_resumed", {
                task: taskPublicJson(out),
            });
            if (next === "waiting") {
                assertTaskTransition("queued", "waiting");
                out = this.tasks.setState(tenantId, product, taskId, "waiting", {
                    last_activity_at: nowIso(),
                });
                this.events.emit(tenantId, product, row.workspace_id, "task_waiting", {
                    task_id: taskId,
                    reason: "dependencies",
                });
            }
            return out;
        });
    }

    async cancel(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow> {
        return withTaskLock(tenantId, product, taskId, () => {
            const row = this.tasks.get(tenantId, product, taskId);
            if (!row) throw new WorkspaceError("not_found", "task not found", 404);
            void principalId;
            if (
                row.state === "completed" ||
                row.state === "cancelled" ||
                row.state === "failed"
            ) {
                throw new IllegalTaskTransitionError(row.state, "cancelled");
            }
            assertTaskTransition(row.state, "cancelled");
            const now = nowIso();
            const cancelled = this.tasks.setState(tenantId, product, taskId, "cancelled", {
                cancelled_at: now,
                last_activity_at: now,
            });
            this.events.emit(tenantId, product, row.workspace_id, "task_cancelled", {
                task: taskPublicJson(cancelled),
            });
            return cancelled;
        });
    }

    async complete(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow> {
        return withTaskLock(tenantId, product, taskId, () => {
            const row = this.tasks.get(tenantId, product, taskId);
            if (!row) throw new WorkspaceError("not_found", "task not found", 404);
            void principalId;
            if (row.state !== "running") {
                throw new IllegalTaskTransitionError(row.state, "completed");
            }
            assertTaskTransition("running", "completed");
            const now = nowIso();
            const completed = this.tasks.setState(tenantId, product, taskId, "completed", {
                completed_at: now,
                last_activity_at: now,
                fail_reason: null,
            });
            this.events.emit(tenantId, product, row.workspace_id, "task_completed", {
                task: taskPublicJson(completed),
            });
            this.promoteWaitingDependents(tenantId, product, taskId);
            return completed;
        });
    }

    async fail(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
        reason: string,
        opts?: { backoffUntil?: string | null; backoff?: Record<string, unknown> },
    ): Promise<TaskRow> {
        return withTaskLock(tenantId, product, taskId, () => {
            const row = this.tasks.get(tenantId, product, taskId);
            if (!row) throw new WorkspaceError("not_found", "task not found", 404);
            void principalId;
            if (row.state !== "running") {
                throw new IllegalTaskTransitionError(row.state, "failed");
            }
            const failReason = reason.trim() || "failed";
            const nextCount = row.retry_count + 1;
            const backoffJson = opts?.backoff
                ? JSON.stringify(sanitizeTaskMetadata(opts.backoff))
                : row.backoff_json;
            if (nextCount <= row.max_retries) {
                assertTaskTransition("running", "retry_wait");
                const waiting = this.tasks.setState(tenantId, product, taskId, "retry_wait", {
                    retry_count: nextCount,
                    retry_reason: failReason,
                    fail_reason: failReason,
                    backoff_until: opts?.backoffUntil ?? null,
                    backoff_json: backoffJson,
                    last_activity_at: nowIso(),
                });
                this.events.emit(tenantId, product, row.workspace_id, "task_retry", {
                    task: taskPublicJson(waiting),
                    retry_count: nextCount,
                    reason: failReason,
                });
                return waiting;
            }
            assertTaskTransition("running", "failed");
            const failed = this.tasks.setState(tenantId, product, taskId, "failed", {
                retry_count: nextCount,
                retry_reason: failReason,
                fail_reason: failReason,
                backoff_json: backoffJson,
                last_activity_at: nowIso(),
            });
            this.events.emit(tenantId, product, row.workspace_id, "task_failed", {
                task: taskPublicJson(failed),
                reason: failReason,
            });
            return failed;
        });
    }

    async requeueFromRetry(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow> {
        return withTaskLock(tenantId, product, taskId, () => {
            const row = this.tasks.get(tenantId, product, taskId);
            if (!row) throw new WorkspaceError("not_found", "task not found", 404);
            void principalId;
            if (row.state !== "retry_wait" && row.state !== "failed") {
                throw new IllegalTaskTransitionError(row.state, "queued");
            }
            if (row.backoff_until && row.backoff_until > nowIso()) {
                throw new WorkspaceError("backoff_active", "task still in backoff window", 409);
            }
            assertTaskTransition(row.state, "queued");
            const queued = this.tasks.setState(tenantId, product, taskId, "queued", {
                last_activity_at: nowIso(),
                fail_reason: null,
            });
            this.events.emit(tenantId, product, row.workspace_id, "task_resumed", {
                task: taskPublicJson(queued),
                reason: "requeue",
            });
            return queued;
        });
    }

    async heartbeat(
        tenantId: string,
        product: Product,
        taskId: string,
        principalId: string,
    ): Promise<TaskRow> {
        return withTaskLock(tenantId, product, taskId, () => {
            const row = this.tasks.get(tenantId, product, taskId);
            if (!row) throw new WorkspaceError("not_found", "task not found", 404);
            void principalId;
            if (row.state !== "running") {
                throw new WorkspaceError("invalid_state", "heartbeat requires running task", 409);
            }
            return this.tasks.setState(tenantId, product, taskId, "running", {
                last_activity_at: nowIso(),
            });
        });
    }

    detectDeadTasks(
        tenantId: string,
        product: Product,
        workspaceId: string,
        deadAfterMs = DEFAULT_DEAD_TASK_MS,
    ): TaskRow[] {
        const cutoff = new Date(Date.now() - deadAfterMs).toISOString();
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_tasks
                 WHERE tenant_id = ? AND product = ? AND workspace_id = ?
                   AND state = 'running'
                   AND (last_activity_at IS NULL OR last_activity_at < ?)`,
            )
            .all(tenantId, product, workspaceId, cutoff) as Array<Record<string, unknown>>;
        return rows.map(taskFrom);
    }
}

let scheduler: WorkspaceScheduler | null = null;

export function getWorkspaceScheduler(): WorkspaceScheduler {
    if (!scheduler) scheduler = new WorkspaceSchedulerImpl();
    return scheduler;
}

export function _resetWorkspaceSchedulerForTests(): void {
    scheduler = null;
}
