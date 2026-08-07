/**
 * WR-3 Persistent Agent — registry, lifecycle, sessions, checkpoints.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Orchestration object only: no inference, Spark, GPU, tools, or scheduler.
 */
import { randomUUID } from "node:crypto";
import type { Product } from "../product.ts";
import { ensureWorkspaceStore } from "./registry.ts";
import { getProjectRegistry } from "./projects.ts";
import { getWorkspaceEventBus } from "./events.ts";
import { getWorkspaceGraphStore } from "./graph.ts";
import { planeDb, nowIso } from "./db.ts";
import {
    AGENT_STATES,
    IllegalAgentTransitionError,
    WorkspaceError,
    type AgentCheckpointRow,
    type AgentRow,
    type AgentSessionRow,
    type AgentState,
} from "./types.ts";

/** Legal agent state edges. */
const LEGAL: ReadonlyMap<AgentState, ReadonlySet<AgentState>> = new Map([
    ["creating", new Set(["idle", "failed", "destroyed"])],
    ["idle", new Set(["running", "paused", "checkpointing", "cancelled", "completed", "destroyed", "failed"])],
    ["running", new Set(["idle", "paused", "checkpointing", "completed", "cancelled", "failed", "destroyed"])],
    ["paused", new Set(["running", "idle", "checkpointing", "restoring", "cancelled", "destroyed", "failed"])],
    ["checkpointing", new Set(["paused", "idle", "running", "failed", "destroyed"])],
    ["restoring", new Set(["idle", "paused", "failed", "destroyed"])],
    ["completed", new Set(["destroyed"])],
    ["cancelled", new Set(["destroyed"])],
    ["failed", new Set(["idle", "restoring", "destroyed"])],
    ["destroyed", new Set()],
]);

export function canAgentTransition(from: AgentState, to: AgentState): boolean {
    return LEGAL.get(from)?.has(to) === true;
}

function assertAgentTransition(from: AgentState, to: AgentState): void {
    if (!canAgentTransition(from, to)) {
        throw new IllegalAgentTransitionError(from, to);
    }
}

function isAgentState(v: unknown): v is AgentState {
    return typeof v === "string" && (AGENT_STATES as readonly string[]).includes(v);
}

function agentFrom(raw: Record<string, unknown>): AgentRow {
    const stateRaw = raw.state;
    if (!isAgentState(stateRaw)) {
        throw new WorkspaceError("corrupt_agent_state", `invalid agent state: ${String(stateRaw)}`, 500);
    }
    return {
        agent_id: String(raw.agent_id),
        workspace_id: String(raw.workspace_id),
        project_id: String(raw.project_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        owner_principal_id: String(raw.owner_principal_id),
        display_name: String(raw.display_name ?? ""),
        description: String(raw.description ?? ""),
        labels_json: String(raw.labels_json ?? "[]"),
        metadata_json: String(raw.metadata_json ?? "{}"),
        state: stateRaw,
        config_json: String(raw.config_json ?? "{}"),
        last_activity_at: raw.last_activity_at == null ? null : String(raw.last_activity_at),
        execution_pointer: raw.execution_pointer == null ? null : String(raw.execution_pointer),
        fail_reason: raw.fail_reason == null ? null : String(raw.fail_reason),
        created_at: String(raw.created_at),
        updated_at: String(raw.updated_at),
        destroyed_at: raw.destroyed_at == null ? null : String(raw.destroyed_at),
    };
}

export function agentPublicJson(row: AgentRow): Record<string, unknown> {
    let labels: unknown[] = [];
    let metadata: Record<string, unknown> = {};
    let config: Record<string, unknown> = {};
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
        const c = JSON.parse(row.config_json);
        if (c && typeof c === "object" && !Array.isArray(c)) config = c;
    } catch {
        config = {};
    }
    return {
        agent_id: row.agent_id,
        workspace_id: row.workspace_id,
        project_id: row.project_id,
        tenant_id: row.tenant_id,
        product: row.product,
        owner_principal_id: row.owner_principal_id,
        display_name: row.display_name,
        description: row.description,
        labels,
        metadata,
        config,
        state: row.state,
        last_activity_at: row.last_activity_at,
        execution_pointer: row.execution_pointer,
        fail_reason: row.fail_reason,
        created_at: row.created_at,
        updated_at: row.updated_at,
        destroyed_at: row.destroyed_at,
    };
}

const agentLocks = new Map<string, Promise<unknown>>();

async function withAgentLock<T>(
    tenantId: string,
    product: string,
    agentId: string,
    fn: () => Promise<T> | T,
): Promise<T> {
    const key = `${tenantId}\0${product}\0${agentId}`;
    const prev = agentLocks.get(key) ?? Promise.resolve();
    let release!: () => void;
    const gate = new Promise<void>((r) => {
        release = r;
    });
    const tail = prev.then(() => gate);
    agentLocks.set(
        key,
        tail.catch(() => undefined),
    );
    await prev.catch(() => undefined);
    try {
        return await fn();
    } finally {
        release();
        if (agentLocks.get(key) === tail) agentLocks.delete(key);
    }
}

export interface AgentRegistry {
    get(tenantId: string, product: Product, agentId: string): AgentRow | null;
    list(
        tenantId: string,
        product: Product,
        projectId: string,
        opts?: { includeDestroyed?: boolean },
    ): AgentRow[];
    setState(
        tenantId: string,
        product: Product,
        agentId: string,
        state: AgentState,
        patch?: Partial<{
            display_name: string;
            description: string;
            labels_json: string;
            metadata_json: string;
            config_json: string;
            last_activity_at: string | null;
            execution_pointer: string | null;
            fail_reason: string | null;
            destroyed_at: string | null;
        }>,
    ): AgentRow;
    listRecoverableOnPlane(product: Product): AgentRow[];
}

class SqliteAgentRegistry implements AgentRegistry {
    get(tenantId: string, product: Product, agentId: string): AgentRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_agents
                 WHERE tenant_id = ? AND product = ? AND agent_id = ?`,
            )
            .get(tenantId, product, agentId) as Record<string, unknown> | undefined;
        if (!raw) return null;
        try {
            return agentFrom(raw);
        } catch (err) {
            if (err instanceof WorkspaceError && err.code === "corrupt_agent_state") {
                planeDb(product)
                    .prepare(
                        `UPDATE wr_agents SET state = 'failed', fail_reason = ?, updated_at = ?
                         WHERE tenant_id = ? AND product = ? AND agent_id = ?`,
                    )
                    .run(`corrupt_state:${String(raw.state)}`, nowIso(), tenantId, product, agentId);
                const fixed = planeDb(product)
                    .prepare(
                        `SELECT * FROM wr_agents
                         WHERE tenant_id = ? AND product = ? AND agent_id = ?`,
                    )
                    .get(tenantId, product, agentId) as Record<string, unknown>;
                return agentFrom(fixed);
            }
            throw err;
        }
    }

    list(
        tenantId: string,
        product: Product,
        projectId: string,
        opts: { includeDestroyed?: boolean } = {},
    ): AgentRow[] {
        ensureWorkspaceStore(product);
        const sql = opts.includeDestroyed
            ? `SELECT * FROM wr_agents
               WHERE tenant_id = ? AND product = ? AND project_id = ?
               ORDER BY created_at ASC`
            : `SELECT * FROM wr_agents
               WHERE tenant_id = ? AND product = ? AND project_id = ?
                 AND state != 'destroyed'
               ORDER BY created_at ASC`;
        const rows = planeDb(product).prepare(sql).all(tenantId, product, projectId) as Record<
            string,
            unknown
        >[];
        return rows.map((r) => this.get(tenantId, product, String(r.agent_id))!).filter(Boolean);
    }

    setState(
        tenantId: string,
        product: Product,
        agentId: string,
        state: AgentState,
        patch: Partial<{
            display_name: string;
            description: string;
            labels_json: string;
            metadata_json: string;
            config_json: string;
            last_activity_at: string | null;
            execution_pointer: string | null;
            fail_reason: string | null;
            destroyed_at: string | null;
        }> = {},
    ): AgentRow {
        ensureWorkspaceStore(product);
        const existing = this.get(tenantId, product, agentId);
        if (!existing) throw new WorkspaceError("not_found", "agent not found", 404);
        const now = nowIso();
        planeDb(product)
            .prepare(
                `UPDATE wr_agents SET
                    state = ?,
                    updated_at = ?,
                    display_name = COALESCE(?, display_name),
                    description = COALESCE(?, description),
                    labels_json = COALESCE(?, labels_json),
                    metadata_json = COALESCE(?, metadata_json),
                    config_json = COALESCE(?, config_json),
                    last_activity_at = CASE WHEN ? THEN ? ELSE last_activity_at END,
                    execution_pointer = CASE WHEN ? THEN ? ELSE execution_pointer END,
                    fail_reason = CASE WHEN ? THEN ? ELSE fail_reason END,
                    destroyed_at = CASE WHEN ? THEN ? ELSE destroyed_at END
                 WHERE tenant_id = ? AND product = ? AND agent_id = ?`,
            )
            .run(
                state,
                now,
                patch.display_name !== undefined ? patch.display_name : null,
                patch.description !== undefined ? patch.description : null,
                patch.labels_json !== undefined ? patch.labels_json : null,
                patch.metadata_json !== undefined ? patch.metadata_json : null,
                patch.config_json !== undefined ? patch.config_json : null,
                patch.last_activity_at !== undefined ? 1 : null,
                patch.last_activity_at !== undefined ? patch.last_activity_at : null,
                patch.execution_pointer !== undefined ? 1 : null,
                patch.execution_pointer !== undefined ? patch.execution_pointer : null,
                patch.fail_reason !== undefined ? 1 : null,
                patch.fail_reason !== undefined ? patch.fail_reason : null,
                patch.destroyed_at !== undefined ? 1 : null,
                patch.destroyed_at !== undefined ? patch.destroyed_at : null,
                tenantId,
                product,
                agentId,
            );
        if (patch.fail_reason === null) {
            planeDb(product)
                .prepare(
                    `UPDATE wr_agents SET fail_reason = NULL
                     WHERE tenant_id = ? AND product = ? AND agent_id = ?`,
                )
                .run(tenantId, product, agentId);
        }
        if (patch.destroyed_at === null) {
            planeDb(product)
                .prepare(
                    `UPDATE wr_agents SET destroyed_at = NULL
                     WHERE tenant_id = ? AND product = ? AND agent_id = ?`,
                )
                .run(tenantId, product, agentId);
        }
        if (patch.last_activity_at === null) {
            planeDb(product)
                .prepare(
                    `UPDATE wr_agents SET last_activity_at = NULL
                     WHERE tenant_id = ? AND product = ? AND agent_id = ?`,
                )
                .run(tenantId, product, agentId);
        }
        if (patch.execution_pointer === null) {
            planeDb(product)
                .prepare(
                    `UPDATE wr_agents SET execution_pointer = NULL
                     WHERE tenant_id = ? AND product = ? AND agent_id = ?`,
                )
                .run(tenantId, product, agentId);
        }
        return this.get(tenantId, product, agentId)!;
    }

    listRecoverableOnPlane(product: Product): AgentRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_agents
                 WHERE state IN ('running', 'checkpointing', 'restoring', 'creating')`,
            )
            .all() as Record<string, unknown>[];
        const out: AgentRow[] = [];
        for (const r of rows) {
            const row = this.get(String(r.tenant_id), product, String(r.agent_id));
            if (row) out.push(row);
        }
        return out;
    }
}

let agentRegistrySingleton: AgentRegistry | null = null;

export function getAgentRegistry(): AgentRegistry {
    if (!agentRegistrySingleton) agentRegistrySingleton = new SqliteAgentRegistry();
    return agentRegistrySingleton;
}

export function _resetAgentRegistryForTests(): void {
    agentRegistrySingleton = null;
    agentLocks.clear();
}

// ── sessions ────────────────────────────────────────────────────────────────

function sessionFrom(raw: Record<string, unknown>): AgentSessionRow {
    return {
        session_id: String(raw.session_id),
        agent_id: String(raw.agent_id),
        workspace_id: String(raw.workspace_id),
        project_id: String(raw.project_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        principal_id: String(raw.principal_id),
        created_at: String(raw.created_at),
        detached_at: raw.detached_at == null ? null : String(raw.detached_at),
    };
}

export interface AgentSessionManager {
    attach(
        tenantId: string,
        product: Product,
        agent: AgentRow,
        principalId: string,
    ): AgentSessionRow;
    detachAll(tenantId: string, product: Product, agentId: string): number;
    detach(
        tenantId: string,
        product: Product,
        agentId: string,
        sessionId: string,
    ): AgentSessionRow | null;
    countActive(tenantId: string, product: Product, agentId: string): number;
}

class SqliteAgentSessionManager implements AgentSessionManager {
    attach(
        tenantId: string,
        product: Product,
        agent: AgentRow,
        principalId: string,
    ): AgentSessionRow {
        ensureWorkspaceStore(product);
        const sessionId = `ags_${randomUUID().replace(/-/g, "").slice(0, 24)}`;
        const created = nowIso();
        planeDb(product)
            .prepare(
                `INSERT INTO wr_agent_sessions (
                    session_id, agent_id, workspace_id, project_id, tenant_id, product,
                    principal_id, created_at, detached_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)`,
            )
            .run(
                sessionId,
                agent.agent_id,
                agent.workspace_id,
                agent.project_id,
                tenantId,
                product,
                principalId,
                created,
            );
        return {
            session_id: sessionId,
            agent_id: agent.agent_id,
            workspace_id: agent.workspace_id,
            project_id: agent.project_id,
            tenant_id: tenantId,
            product,
            principal_id: principalId,
            created_at: created,
            detached_at: null,
        };
    }

    detachAll(tenantId: string, product: Product, agentId: string): number {
        ensureWorkspaceStore(product);
        return planeDb(product)
            .prepare(
                `UPDATE wr_agent_sessions SET detached_at = ?
                 WHERE tenant_id = ? AND product = ? AND agent_id = ?
                   AND detached_at IS NULL`,
            )
            .run(nowIso(), tenantId, product, agentId).changes;
    }

    detach(
        tenantId: string,
        product: Product,
        agentId: string,
        sessionId: string,
    ): AgentSessionRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_agent_sessions
                 WHERE tenant_id = ? AND product = ? AND agent_id = ? AND session_id = ?`,
            )
            .get(tenantId, product, agentId, sessionId) as Record<string, unknown> | undefined;
        if (!raw) return null;
        if (raw.detached_at == null) {
            planeDb(product)
                .prepare(
                    `UPDATE wr_agent_sessions SET detached_at = ?
                     WHERE tenant_id = ? AND product = ? AND session_id = ?`,
                )
                .run(nowIso(), tenantId, product, sessionId);
        }
        const updated = planeDb(product)
            .prepare(
                `SELECT * FROM wr_agent_sessions
                 WHERE tenant_id = ? AND product = ? AND session_id = ?`,
            )
            .get(tenantId, product, sessionId) as Record<string, unknown>;
        return sessionFrom(updated);
    }

    countActive(tenantId: string, product: Product, agentId: string): number {
        ensureWorkspaceStore(product);
        const row = planeDb(product)
            .prepare(
                `SELECT COUNT(*) AS n FROM wr_agent_sessions
                 WHERE tenant_id = ? AND product = ? AND agent_id = ?
                   AND detached_at IS NULL`,
            )
            .get(tenantId, product, agentId) as { n: number };
        return Number(row?.n ?? 0);
    }
}

let agentSessionSingleton: AgentSessionManager | null = null;

export function getAgentSessionManager(): AgentSessionManager {
    if (!agentSessionSingleton) agentSessionSingleton = new SqliteAgentSessionManager();
    return agentSessionSingleton;
}

export function _resetAgentSessionsForTests(): void {
    agentSessionSingleton = null;
}

// ── checkpoints (orchestration metadata only) ───────────────────────────────

export interface AgentCheckpointStore {
    write(input: {
        tenantId: string;
        product: Product;
        agent: AgentRow;
        payload: Record<string, unknown>;
    }): AgentCheckpointRow;
    latest(
        tenantId: string,
        product: Product,
        agentId: string,
    ): AgentCheckpointRow | null;
    list(
        tenantId: string,
        product: Product,
        agentId: string,
        limit?: number,
    ): AgentCheckpointRow[];
}

function checkpointFrom(raw: Record<string, unknown>): AgentCheckpointRow {
    return {
        checkpoint_id: String(raw.checkpoint_id),
        agent_id: String(raw.agent_id),
        workspace_id: String(raw.workspace_id),
        project_id: String(raw.project_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        payload_json: String(raw.payload_json),
        created_at: String(raw.created_at),
    };
}

/** Strip forbidden keys — never persist Spark/GPU/LLM/tool runtime blobs. */
export function sanitizeCheckpointPayload(
    input: Record<string, unknown>,
): Record<string, unknown> {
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

class SqliteAgentCheckpointStore implements AgentCheckpointStore {
    write(input: {
        tenantId: string;
        product: Product;
        agent: AgentRow;
        payload: Record<string, unknown>;
    }): AgentCheckpointRow {
        ensureWorkspaceStore(input.product);
        const checkpointId = `acp_${randomUUID().replace(/-/g, "").slice(0, 20)}`;
        const created = nowIso();
        const safeJson = (s: string): Record<string, unknown> => {
            try {
                const v = JSON.parse(s || "{}");
                return v && typeof v === "object" && !Array.isArray(v) ? v : {};
            } catch {
                return {};
            }
        };
        const payload = sanitizeCheckpointPayload({
            workspace_id: input.agent.workspace_id,
            project_id: input.agent.project_id,
            agent_id: input.agent.agent_id,
            agent_state: input.agent.state,
            display_name: input.agent.display_name,
            config: safeJson(input.agent.config_json),
            metadata: safeJson(input.agent.metadata_json),
            last_activity_at: input.agent.last_activity_at,
            execution_pointer: input.agent.execution_pointer,
            ...input.payload,
        });
        planeDb(input.product)
            .prepare(
                `INSERT INTO wr_agent_checkpoints (
                    checkpoint_id, agent_id, workspace_id, project_id, tenant_id, product,
                    payload_json, created_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
            )
            .run(
                checkpointId,
                input.agent.agent_id,
                input.agent.workspace_id,
                input.agent.project_id,
                input.tenantId,
                input.product,
                JSON.stringify(payload),
                created,
            );
        return {
            checkpoint_id: checkpointId,
            agent_id: input.agent.agent_id,
            workspace_id: input.agent.workspace_id,
            project_id: input.agent.project_id,
            tenant_id: input.tenantId,
            product: input.product,
            payload_json: JSON.stringify(payload),
            created_at: created,
        };
    }

    latest(
        tenantId: string,
        product: Product,
        agentId: string,
    ): AgentCheckpointRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_agent_checkpoints
                 WHERE tenant_id = ? AND product = ? AND agent_id = ?
                 ORDER BY created_at DESC LIMIT 1`,
            )
            .get(tenantId, product, agentId) as Record<string, unknown> | undefined;
        return raw ? checkpointFrom(raw) : null;
    }

    list(
        tenantId: string,
        product: Product,
        agentId: string,
        limit = 20,
    ): AgentCheckpointRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_agent_checkpoints
                 WHERE tenant_id = ? AND product = ? AND agent_id = ?
                 ORDER BY created_at DESC LIMIT ?`,
            )
            .all(tenantId, product, agentId, limit) as Record<string, unknown>[];
        return rows.map(checkpointFrom);
    }
}

let checkpointSingleton: AgentCheckpointStore | null = null;

export function getAgentCheckpointStore(): AgentCheckpointStore {
    if (!checkpointSingleton) checkpointSingleton = new SqliteAgentCheckpointStore();
    return checkpointSingleton;
}

export function _resetAgentCheckpointsForTests(): void {
    checkpointSingleton = null;
}

// ── lifecycle ───────────────────────────────────────────────────────────────

export interface AgentLifecycle {
    create(input: {
        tenantId: string;
        product: Product;
        projectId: string;
        ownerPrincipalId: string;
        displayName: string;
        description?: string;
        labels?: string[];
        metadata?: Record<string, unknown>;
        config?: Record<string, unknown>;
    }): Promise<AgentRow>;
    update(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
        patch: {
            display_name?: string;
            description?: string;
            labels?: string[];
            metadata?: Record<string, unknown>;
            config?: Record<string, unknown>;
            execution_pointer?: string | null;
        },
    ): Promise<AgentRow>;
    attach(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
    ): Promise<{ agent: AgentRow; session_id: string }>;
    detach(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
        sessionId?: string,
    ): Promise<AgentRow>;
    pause(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
    ): Promise<AgentRow>;
    resume(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
    ): Promise<{ agent: AgentRow; session_id: string }>;
    checkpoint(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
        extra?: Record<string, unknown>,
    ): Promise<{ agent: AgentRow; checkpoint: AgentCheckpointRow }>;
    cancel(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
    ): Promise<AgentRow>;
    complete(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
    ): Promise<AgentRow>;
    destroy(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
    ): Promise<AgentRow>;
    markFailed(
        tenantId: string,
        product: Product,
        agentId: string,
        reason: string,
    ): Promise<AgentRow>;
}

function assertOwner(row: AgentRow, principalId: string, destroy: boolean): void {
    if (destroy && row.owner_principal_id !== principalId) {
        throw new WorkspaceError("forbidden", "only owner may destroy agent", 403);
    }
}

class AgentLifecycleManager implements AgentLifecycle {
    private readonly agents: AgentRegistry;
    private readonly sessions: AgentSessionManager;
    private readonly checkpoints: AgentCheckpointStore;
    private readonly events: ReturnType<typeof getWorkspaceEventBus>;
    private readonly graph: ReturnType<typeof getWorkspaceGraphStore>;

    constructor(
        agents: AgentRegistry = getAgentRegistry(),
        sessions: AgentSessionManager = getAgentSessionManager(),
        checkpoints: AgentCheckpointStore = getAgentCheckpointStore(),
        events: ReturnType<typeof getWorkspaceEventBus> = getWorkspaceEventBus(),
        graph: ReturnType<typeof getWorkspaceGraphStore> = getWorkspaceGraphStore(),
    ) {
        this.agents = agents;
        this.sessions = sessions;
        this.checkpoints = checkpoints;
        this.events = events;
        this.graph = graph;
    }

    private touchActivity(
        tenantId: string,
        product: Product,
        agentId: string,
        state: AgentState,
        patch: Parameters<AgentRegistry["setState"]>[4] = {},
    ): AgentRow {
        return this.agents.setState(tenantId, product, agentId, state, {
            ...patch,
            last_activity_at: nowIso(),
        });
    }

    async create(input: {
        tenantId: string;
        product: Product;
        projectId: string;
        ownerPrincipalId: string;
        displayName: string;
        description?: string;
        labels?: string[];
        metadata?: Record<string, unknown>;
        config?: Record<string, unknown>;
    }): Promise<AgentRow> {
        const project = getProjectRegistry().get(input.tenantId, input.product, input.projectId);
        if (!project || project.state === "destroyed") {
            throw new WorkspaceError("not_found", "project not found", 404);
        }
        if (project.state !== "active") {
            throw new WorkspaceError("invalid_state", "agents require an active project", 409);
        }
        const displayName = input.displayName.trim();
        if (!displayName) {
            throw new WorkspaceError("invalid_name", "display_name required");
        }

        ensureWorkspaceStore(input.product);
        const agentId = `agt_${randomUUID().replace(/-/g, "").slice(0, 24)}`;
        const now = nowIso();
        planeDb(input.product)
            .prepare(
                `INSERT INTO wr_agents (
                    agent_id, workspace_id, project_id, tenant_id, product,
                    owner_principal_id, display_name, description, labels_json, metadata_json,
                    state, config_json, last_activity_at, execution_pointer, fail_reason,
                    created_at, updated_at, destroyed_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'creating', ?, ?, NULL, NULL, ?, ?, NULL)`,
            )
            .run(
                agentId,
                project.workspace_id,
                project.project_id,
                input.tenantId,
                input.product,
                input.ownerPrincipalId,
                displayName,
                input.description?.trim() || "",
                JSON.stringify(input.labels ?? []),
                JSON.stringify(input.metadata ?? {}),
                JSON.stringify(input.config ?? {}),
                now,
                now,
                now,
            );

        return withAgentLock(input.tenantId, input.product, agentId, async () => {
            try {
                const idle = this.touchActivity(input.tenantId, input.product, agentId, "idle", {
                    fail_reason: null,
                });
                this.graph.createRelationship({
                    tenantId: input.tenantId,
                    product: input.product,
                    workspaceId: project.workspace_id,
                    projectId: project.project_id,
                    relType: "contains",
                    fromKind: "project",
                    fromId: project.project_id,
                    toKind: "agent",
                    toId: agentId,
                });
                this.events.emit(input.tenantId, input.product, project.workspace_id, "agent_created", {
                    agent: agentPublicJson(idle),
                });
                this.events.emit(
                    input.tenantId,
                    input.product,
                    project.workspace_id,
                    "relationship_created",
                    {
                        project_id: project.project_id,
                        rel_type: "contains",
                        from_kind: "project",
                        from_id: project.project_id,
                        to_kind: "agent",
                        to_id: agentId,
                    },
                );
                return idle;
            } catch (err) {
                try {
                    this.agents.setState(input.tenantId, input.product, agentId, "failed", {
                        fail_reason: err instanceof Error ? err.message : "create_failed",
                    });
                    this.events.emit(
                        input.tenantId,
                        input.product,
                        project.workspace_id,
                        "agent_failed",
                        { agent_id: agentId, reason: err instanceof Error ? err.message : "create_failed" },
                    );
                } catch {
                    /* best-effort */
                }
                throw err;
            }
        });
    }

    async update(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
        patch: {
            display_name?: string;
            description?: string;
            labels?: string[];
            metadata?: Record<string, unknown>;
            config?: Record<string, unknown>;
            execution_pointer?: string | null;
        },
    ): Promise<AgentRow> {
        return withAgentLock(tenantId, product, agentId, async () => {
            const row = this.agents.get(tenantId, product, agentId);
            if (!row || row.state === "destroyed") {
                throw new WorkspaceError("not_found", "agent not found", 404);
            }
            assertOwner(row, principalId, false);
            if (
                row.state === "completed" ||
                row.state === "cancelled" ||
                row.state === "creating"
            ) {
                throw new WorkspaceError("invalid_state", `cannot update agent in ${row.state}`, 409);
            }
            const name =
                patch.display_name !== undefined ? patch.display_name.trim() : undefined;
            if (name !== undefined && !name) {
                throw new WorkspaceError("invalid_name", "display_name required");
            }
            return this.touchActivity(tenantId, product, agentId, row.state, {
                display_name: name,
                description: patch.description,
                labels_json: patch.labels !== undefined ? JSON.stringify(patch.labels) : undefined,
                metadata_json:
                    patch.metadata !== undefined ? JSON.stringify(patch.metadata) : undefined,
                config_json: patch.config !== undefined ? JSON.stringify(patch.config) : undefined,
                execution_pointer: patch.execution_pointer,
            });
        });
    }

    async attach(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
    ): Promise<{ agent: AgentRow; session_id: string }> {
        return withAgentLock(tenantId, product, agentId, async () => {
            const row = this.agents.get(tenantId, product, agentId);
            if (!row || row.state === "destroyed") {
                throw new WorkspaceError("not_found", "agent not found", 404);
            }
            if (row.state !== "idle" && row.state !== "running" && row.state !== "paused") {
                throw new IllegalAgentTransitionError(row.state, "running");
            }
            if (row.state === "paused") {
                throw new WorkspaceError("must_resume", "paused agent requires resume", 409);
            }
            const session = this.sessions.attach(tenantId, product, row, principalId);
            let agent = row;
            if (row.state === "idle") {
                assertAgentTransition("idle", "running");
                agent = this.touchActivity(tenantId, product, agentId, "running");
            } else {
                agent = this.touchActivity(tenantId, product, agentId, "running");
            }
            this.events.emit(tenantId, product, row.workspace_id, "agent_started", {
                agent: agentPublicJson(agent),
                session_id: session.session_id,
            });
            return { agent, session_id: session.session_id };
        });
    }

    async detach(
        tenantId: string,
        product: Product,
        agentId: string,
        _principalId: string,
        sessionId?: string,
    ): Promise<AgentRow> {
        return withAgentLock(tenantId, product, agentId, async () => {
            const row = this.agents.get(tenantId, product, agentId);
            if (!row || row.state === "destroyed") {
                throw new WorkspaceError("not_found", "agent not found", 404);
            }
            if (sessionId) {
                this.sessions.detach(tenantId, product, agentId, sessionId);
            } else {
                this.sessions.detachAll(tenantId, product, agentId);
            }
            const active = this.sessions.countActive(tenantId, product, agentId);
            if (row.state === "running" && active === 0) {
                assertAgentTransition("running", "idle");
                return this.touchActivity(tenantId, product, agentId, "idle");
            }
            return this.touchActivity(tenantId, product, agentId, row.state);
        });
    }

    async pause(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
    ): Promise<AgentRow> {
        return withAgentLock(tenantId, product, agentId, async () => {
            const row = this.agents.get(tenantId, product, agentId);
            if (!row || row.state === "destroyed") {
                throw new WorkspaceError("not_found", "agent not found", 404);
            }
            assertOwner(row, principalId, false);
            if (row.state !== "idle" && row.state !== "running") {
                throw new IllegalAgentTransitionError(row.state, "paused");
            }
            // Orchestration checkpoint on pause (no inference state).
            this.checkpoints.write({
                tenantId,
                product,
                agent: row,
                payload: { reason: "pause" },
            });
            this.sessions.detachAll(tenantId, product, agentId);
            assertAgentTransition(row.state, "paused");
            const paused = this.touchActivity(tenantId, product, agentId, "paused");
            this.events.emit(tenantId, product, row.workspace_id, "agent_paused", {
                agent: agentPublicJson(paused),
            });
            this.events.emit(tenantId, product, row.workspace_id, "agent_checkpointed", {
                agent_id: agentId,
                reason: "pause",
            });
            return paused;
        });
    }

    async resume(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
    ): Promise<{ agent: AgentRow; session_id: string }> {
        return withAgentLock(tenantId, product, agentId, async () => {
            const row = this.agents.get(tenantId, product, agentId);
            if (!row || row.state === "destroyed") {
                throw new WorkspaceError("not_found", "agent not found", 404);
            }
            assertOwner(row, principalId, false);
            if (row.state !== "paused" && row.state !== "failed") {
                throw new IllegalAgentTransitionError(row.state, "running");
            }
            if (row.state === "failed") {
                assertAgentTransition("failed", "restoring");
                this.agents.setState(tenantId, product, agentId, "restoring", {
                    fail_reason: null,
                });
                assertAgentTransition("restoring", "idle");
                this.agents.setState(tenantId, product, agentId, "idle");
                this.events.emit(tenantId, product, row.workspace_id, "agent_restored", {
                    agent_id: agentId,
                });
            } else {
                assertAgentTransition("paused", "running");
            }
            const current = this.agents.get(tenantId, product, agentId)!;
            const session = this.sessions.attach(tenantId, product, current, principalId);
            if (current.state !== "running") {
                assertAgentTransition(current.state, "running");
            }
            const running = this.touchActivity(tenantId, product, agentId, "running", {
                fail_reason: null,
            });
            this.events.emit(tenantId, product, row.workspace_id, "agent_resumed", {
                agent: agentPublicJson(running),
                session_id: session.session_id,
            });
            this.events.emit(tenantId, product, row.workspace_id, "agent_started", {
                agent: agentPublicJson(running),
                session_id: session.session_id,
            });
            return { agent: running, session_id: session.session_id };
        });
    }

    async checkpoint(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
        extra: Record<string, unknown> = {},
    ): Promise<{ agent: AgentRow; checkpoint: AgentCheckpointRow }> {
        return withAgentLock(tenantId, product, agentId, async () => {
            const row = this.agents.get(tenantId, product, agentId);
            if (!row || row.state === "destroyed") {
                throw new WorkspaceError("not_found", "agent not found", 404);
            }
            assertOwner(row, principalId, false);
            if (row.state !== "idle" && row.state !== "running" && row.state !== "paused") {
                throw new IllegalAgentTransitionError(row.state, "checkpointing");
            }
            const prior = row.state;
            assertAgentTransition(prior, "checkpointing");
            this.agents.setState(tenantId, product, agentId, "checkpointing");
            const cp = this.checkpoints.write({
                tenantId,
                product,
                agent: row,
                payload: { reason: "explicit", ...extra },
            });
            // Return to prior logical state (paused preferred if was running).
            const next: AgentState = prior === "running" ? "paused" : prior;
            assertAgentTransition("checkpointing", next);
            if (prior === "running") {
                this.sessions.detachAll(tenantId, product, agentId);
            }
            const agent = this.touchActivity(tenantId, product, agentId, next);
            this.events.emit(tenantId, product, row.workspace_id, "agent_checkpointed", {
                agent: agentPublicJson(agent),
                checkpoint_id: cp.checkpoint_id,
            });
            if (next === "paused" && prior === "running") {
                this.events.emit(tenantId, product, row.workspace_id, "agent_paused", {
                    agent: agentPublicJson(agent),
                    reason: "checkpoint",
                });
            }
            return { agent, checkpoint: cp };
        });
    }

    async cancel(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
    ): Promise<AgentRow> {
        return withAgentLock(tenantId, product, agentId, async () => {
            const row = this.agents.get(tenantId, product, agentId);
            if (!row || row.state === "destroyed") {
                throw new WorkspaceError("not_found", "agent not found", 404);
            }
            assertOwner(row, principalId, false);
            assertAgentTransition(row.state, "cancelled");
            this.sessions.detachAll(tenantId, product, agentId);
            const cancelled = this.touchActivity(tenantId, product, agentId, "cancelled");
            this.events.emit(tenantId, product, row.workspace_id, "agent_cancelled", {
                agent: agentPublicJson(cancelled),
            });
            return cancelled;
        });
    }

    async complete(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
    ): Promise<AgentRow> {
        return withAgentLock(tenantId, product, agentId, async () => {
            const row = this.agents.get(tenantId, product, agentId);
            if (!row || row.state === "destroyed") {
                throw new WorkspaceError("not_found", "agent not found", 404);
            }
            assertOwner(row, principalId, false);
            assertAgentTransition(row.state, "completed");
            this.sessions.detachAll(tenantId, product, agentId);
            const completed = this.touchActivity(tenantId, product, agentId, "completed");
            this.events.emit(tenantId, product, row.workspace_id, "agent_completed", {
                agent: agentPublicJson(completed),
            });
            return completed;
        });
    }

    async destroy(
        tenantId: string,
        product: Product,
        agentId: string,
        principalId: string,
    ): Promise<AgentRow> {
        return withAgentLock(tenantId, product, agentId, async () => {
            const row = this.agents.get(tenantId, product, agentId);
            if (!row) throw new WorkspaceError("not_found", "agent not found", 404);
            if (row.state === "destroyed") return row;
            assertOwner(row, principalId, true);
            assertAgentTransition(row.state, "destroyed");
            this.sessions.detachAll(tenantId, product, agentId);
            for (const rel of this.graph.listRelationships(tenantId, product, row.project_id)) {
                if (
                    (rel.to_kind === "agent" && rel.to_id === agentId) ||
                    (rel.from_kind === "agent" && rel.from_id === agentId)
                ) {
                    this.graph.removeRelationship(tenantId, product, rel.relationship_id);
                    this.events.emit(tenantId, product, row.workspace_id, "relationship_removed", {
                        relationship_id: rel.relationship_id,
                        agent_id: agentId,
                    });
                }
            }
            const destroyed = this.agents.setState(tenantId, product, agentId, "destroyed", {
                destroyed_at: nowIso(),
                last_activity_at: nowIso(),
            });
            this.events.emit(tenantId, product, row.workspace_id, "agent_destroyed", {
                agent: agentPublicJson(destroyed),
            });
            return destroyed;
        });
    }

    async markFailed(
        tenantId: string,
        product: Product,
        agentId: string,
        reason: string,
    ): Promise<AgentRow> {
        return withAgentLock(tenantId, product, agentId, async () => {
            const row = this.agents.get(tenantId, product, agentId);
            if (!row || row.state === "destroyed") {
                throw new WorkspaceError("not_found", "agent not found", 404);
            }
            if (row.state === "failed") {
                return this.agents.setState(tenantId, product, agentId, "failed", {
                    fail_reason: reason,
                });
            }
            assertAgentTransition(row.state, "failed");
            this.sessions.detachAll(tenantId, product, agentId);
            const failed = this.agents.setState(tenantId, product, agentId, "failed", {
                fail_reason: reason,
                last_activity_at: nowIso(),
            });
            this.events.emit(tenantId, product, row.workspace_id, "agent_failed", {
                agent: agentPublicJson(failed),
                reason,
            });
            return failed;
        });
    }
}

let agentLifecycleSingleton: AgentLifecycle | null = null;

export function getAgentLifecycle(): AgentLifecycle {
    if (!agentLifecycleSingleton) agentLifecycleSingleton = new AgentLifecycleManager();
    return agentLifecycleSingleton;
}

export function _resetAgentLifecycleForTests(): void {
    agentLifecycleSingleton = null;
}
