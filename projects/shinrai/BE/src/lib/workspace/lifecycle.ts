/**
 * WR-1 lifecycle state machine — sole authority for state changes.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * `idle` collapsed into `open` (brief §5.1).
 */
import type { Product } from "../product.ts";
import { getWorkspaceRegistry, type WorkspaceRegistry } from "./registry.ts";
import { getWorkspaceEventBus, type WorkspaceEventBus } from "./events.ts";
import {
    getWorkspaceSessionManager,
    type WorkspaceSessionManager,
} from "./session.ts";
import { getWorkspaceGraphStore } from "./graph.ts";
import {
    IllegalTransitionError,
    WorkspaceError,
    type WorkspaceRow,
    type WorkspaceState,
} from "./types.ts";

/** Legal directed edges (from → set of to). */
const LEGAL: ReadonlyMap<WorkspaceState, ReadonlySet<WorkspaceState>> = new Map([
    ["creating", new Set(["open", "failed"])],
    ["open", new Set(["running", "suspended", "closing", "destroying", "failed"])],
    ["running", new Set(["open", "suspended", "closing", "destroying", "failed"])],
    ["suspended", new Set(["restoring", "closing", "destroying", "failed"])],
    ["restoring", new Set(["open", "running", "failed"])],
    ["closing", new Set(["closed", "failed"])],
    ["closed", new Set(["open", "destroying", "failed"])],
    ["destroying", new Set(["destroyed", "failed"])],
    ["destroyed", new Set()],
    ["failed", new Set(["restoring", "destroying", "closed"])],
]);

export function canTransition(from: WorkspaceState, to: WorkspaceState): boolean {
    return LEGAL.get(from)?.has(to) === true;
}

export function assertTransition(from: WorkspaceState, to: WorkspaceState): void {
    if (!canTransition(from, to)) {
        throw new IllegalTransitionError(from, to);
    }
}

/** Per-workspace serial queue (brief §11 concurrency). */
const locks = new Map<string, Promise<unknown>>();

function lockKey(tenantId: string, product: string, workspaceId: string): string {
    return `${tenantId}\0${product}\0${workspaceId}`;
}

export async function withWorkspaceLock<T>(
    tenantId: string,
    product: string,
    workspaceId: string,
    fn: () => Promise<T> | T,
): Promise<T> {
    const key = lockKey(tenantId, product, workspaceId);
    const prev = locks.get(key) ?? Promise.resolve();
    let release!: () => void;
    const gate = new Promise<void>((r) => {
        release = r;
    });
    const tail = prev.then(() => gate);
    locks.set(
        key,
        tail.catch(() => undefined),
    );
    await prev.catch(() => undefined);
    try {
        return await fn();
    } finally {
        release();
        if (locks.get(key) === tail) locks.delete(key);
    }
}

export interface WorkspaceLifecycle {
    create(input: {
        tenantId: string;
        product: Product;
        ownerPrincipalId: string;
        title?: string;
        labels?: string[];
    }): Promise<WorkspaceRow>;
    open(tenantId: string, product: Product, workspaceId: string, principalId: string): Promise<{
        workspace: WorkspaceRow;
        session_id: string;
    }>;
    close(tenantId: string, product: Product, workspaceId: string, principalId: string): Promise<WorkspaceRow>;
    suspend(tenantId: string, product: Product, workspaceId: string, principalId: string): Promise<WorkspaceRow>;
    restore(tenantId: string, product: Product, workspaceId: string, principalId: string): Promise<{
        workspace: WorkspaceRow;
        session_id: string;
    }>;
    destroy(tenantId: string, product: Product, workspaceId: string, principalId: string): Promise<WorkspaceRow>;
    /** Internal: mark failed (from creating|restoring|closing|destroying or operator). */
    markFailed(
        tenantId: string,
        product: Product,
        workspaceId: string,
        reason: string,
    ): Promise<WorkspaceRow>;
    /** Session count change may flip open ↔ running. */
    syncActivity(tenantId: string, product: Product, workspaceId: string): Promise<WorkspaceRow | null>;
}

function assertActor(
    row: WorkspaceRow,
    principalId: string,
    action: "mutate" | "destroy",
): void {
    if (action === "destroy" && row.owner_principal_id !== principalId) {
        throw new WorkspaceError("forbidden", "only owner may destroy workspace", 403);
    }
}

function publicView(row: WorkspaceRow): Record<string, unknown> {
    let labels: unknown[] = [];
    try {
        labels = JSON.parse(row.labels_json);
        if (!Array.isArray(labels)) labels = [];
    } catch {
        labels = [];
    }
    return {
        workspace_id: row.workspace_id,
        tenant_id: row.tenant_id,
        product: row.product,
        owner_principal_id: row.owner_principal_id,
        title: row.title,
        labels,
        state: row.state,
        default_project_id: row.default_project_id,
        checkpoint_ref: row.checkpoint_ref,
        created_at: row.created_at,
        updated_at: row.updated_at,
        closed_at: row.closed_at,
        destroyed_at: row.destroyed_at,
        fail_reason: row.fail_reason,
    };
}

export function workspacePublicJson(row: WorkspaceRow): Record<string, unknown> {
    return publicView(row);
}

class WorkspaceLifecycleManager implements WorkspaceLifecycle {
    private readonly registry: WorkspaceRegistry;
    private readonly sessions: WorkspaceSessionManager;
    private readonly events: WorkspaceEventBus;

    constructor(
        registry: WorkspaceRegistry = getWorkspaceRegistry(),
        sessions: WorkspaceSessionManager = getWorkspaceSessionManager(),
        events: WorkspaceEventBus = getWorkspaceEventBus(),
    ) {
        this.registry = registry;
        this.sessions = sessions;
        this.events = events;
    }

    private transition(
        tenantId: string,
        product: Product,
        workspaceId: string,
        to: WorkspaceState,
        patch?: Parameters<WorkspaceRegistry["setState"]>[4],
    ): WorkspaceRow {
        const current = this.registry.get(tenantId, product, workspaceId);
        if (!current) throw new WorkspaceError("not_found", "workspace not found", 404);
        assertTransition(current.state, to);
        return this.registry.setState(tenantId, product, workspaceId, to, patch);
    }

    async create(input: {
        tenantId: string;
        product: Product;
        ownerPrincipalId: string;
        title?: string;
        labels?: string[];
    }): Promise<WorkspaceRow> {
        const creating = this.registry.insertCreating(input);
        return withWorkspaceLock(input.tenantId, input.product, creating.workspace_id, async () => {
            try {
                // O1 safe default: auto-create one `default` project.
                const project = this.registry.insertProject({
                    tenantId: input.tenantId,
                    product: input.product,
                    workspaceId: creating.workspace_id,
                    name: "default",
                    ownerPrincipalId: input.ownerPrincipalId,
                });
                // WR-2: workspace → default project contains edge
                getWorkspaceGraphStore().createRelationship({
                    tenantId: input.tenantId,
                    product: input.product,
                    workspaceId: creating.workspace_id,
                    projectId: project.project_id,
                    relType: "contains",
                    fromKind: "workspace",
                    fromId: creating.workspace_id,
                    toKind: "project",
                    toId: project.project_id,
                });
                this.events.emit(
                    input.tenantId,
                    input.product,
                    creating.workspace_id,
                    "project_created",
                    {
                        project: {
                            project_id: project.project_id,
                            workspace_id: project.workspace_id,
                            name: project.name,
                            state: project.state,
                            owner_principal_id: project.owner_principal_id,
                        },
                    },
                );
                this.events.emit(
                    input.tenantId,
                    input.product,
                    creating.workspace_id,
                    "relationship_created",
                    {
                        project_id: project.project_id,
                        rel_type: "contains",
                        from_kind: "workspace",
                        from_id: creating.workspace_id,
                        to_kind: "project",
                        to_id: project.project_id,
                    },
                );
                const open = this.transition(
                    input.tenantId,
                    input.product,
                    creating.workspace_id,
                    "open",
                    { default_project_id: project.project_id, fail_reason: null },
                );
                this.events.emit(input.tenantId, input.product, creating.workspace_id, "workspace_created", {
                    workspace: publicView(open),
                });
                return open;
            } catch (err) {
                try {
                    this.transition(input.tenantId, input.product, creating.workspace_id, "failed", {
                        fail_reason: err instanceof Error ? err.message : "create_failed",
                    });
                    this.events.emit(
                        input.tenantId,
                        input.product,
                        creating.workspace_id,
                        "workspace_failed",
                        { reason: err instanceof Error ? err.message : "create_failed" },
                    );
                } catch {
                    /* best-effort */
                }
                throw err;
            }
        });
    }

    async open(
        tenantId: string,
        product: Product,
        workspaceId: string,
        principalId: string,
    ): Promise<{ workspace: WorkspaceRow; session_id: string }> {
        return withWorkspaceLock(tenantId, product, workspaceId, async () => {
            const current = this.registry.get(tenantId, product, workspaceId);
            if (!current) throw new WorkspaceError("not_found", "workspace not found", 404);
            if (current.state === "destroyed") {
                throw new WorkspaceError("destroyed", "workspace is destroyed", 410);
            }
            assertActor(current, principalId, "mutate");

            let row = current;
            if (row.state === "closed") {
                row = this.transition(tenantId, product, workspaceId, "open", {
                    closed_at: null,
                    fail_reason: null,
                });
            } else if (row.state === "open" || row.state === "running") {
                // already open — attach session only
            } else if (row.state === "suspended") {
                throw new WorkspaceError(
                    "must_restore",
                    "suspended workspace requires restore",
                    409,
                );
            } else {
                throw new IllegalTransitionError(row.state, "open");
            }

            const session = this.sessions.attach(tenantId, product, workspaceId, principalId);
            row = (await this.syncActivity(tenantId, product, workspaceId)) ?? row;
            this.events.emit(tenantId, product, workspaceId, "workspace_opened", {
                workspace: publicView(row),
                session_id: session.session_id,
            });
            return { workspace: row, session_id: session.session_id };
        });
    }

    async close(
        tenantId: string,
        product: Product,
        workspaceId: string,
        principalId: string,
    ): Promise<WorkspaceRow> {
        return withWorkspaceLock(tenantId, product, workspaceId, async () => {
            const current = this.registry.get(tenantId, product, workspaceId);
            if (!current) throw new WorkspaceError("not_found", "workspace not found", 404);
            assertActor(current, principalId, "mutate");
            if (
                current.state !== "open" &&
                current.state !== "running" &&
                current.state !== "suspended"
            ) {
                throw new IllegalTransitionError(current.state, "closing");
            }
            // Drain sessions before closing (brief: must drain or force-cancel).
            this.sessions.invalidateAll(tenantId, product, workspaceId);
            try {
                this.transition(tenantId, product, workspaceId, "closing");
                const closed = this.transition(tenantId, product, workspaceId, "closed", {
                    closed_at: new Date().toISOString(),
                });
                this.events.emit(tenantId, product, workspaceId, "workspace_closed", {
                    workspace: publicView(closed),
                });
                return closed;
            } catch (err) {
                await this.markFailed(
                    tenantId,
                    product,
                    workspaceId,
                    err instanceof Error ? err.message : "close_failed",
                );
                throw err;
            }
        });
    }

    async suspend(
        tenantId: string,
        product: Product,
        workspaceId: string,
        principalId: string,
    ): Promise<WorkspaceRow> {
        return withWorkspaceLock(tenantId, product, workspaceId, async () => {
            const current = this.registry.get(tenantId, product, workspaceId);
            if (!current) throw new WorkspaceError("not_found", "workspace not found", 404);
            assertActor(current, principalId, "mutate");
            if (current.state !== "open" && current.state !== "running") {
                throw new IllegalTransitionError(current.state, "suspended");
            }
            this.sessions.invalidateAll(tenantId, product, workspaceId);
            const checkpoint = JSON.stringify({
                paused_at: new Date().toISOString(),
                prior_state: current.state,
            });
            const suspended = this.transition(tenantId, product, workspaceId, "suspended", {
                checkpoint_ref: `inline:${workspaceId}`,
                checkpoint_json: checkpoint,
            });
            this.events.emit(tenantId, product, workspaceId, "workspace_paused", {
                workspace: publicView(suspended),
            });
            return suspended;
        });
    }

    async restore(
        tenantId: string,
        product: Product,
        workspaceId: string,
        principalId: string,
    ): Promise<{ workspace: WorkspaceRow; session_id: string }> {
        return withWorkspaceLock(tenantId, product, workspaceId, async () => {
            const current = this.registry.get(tenantId, product, workspaceId);
            if (!current) throw new WorkspaceError("not_found", "workspace not found", 404);
            assertActor(current, principalId, "mutate");
            if (current.state !== "suspended" && current.state !== "failed") {
                throw new IllegalTransitionError(current.state, "restoring");
            }
            try {
                this.transition(tenantId, product, workspaceId, "restoring", {
                    fail_reason: null,
                });
                // Old sessions invalidated; mint new session (brief §7).
                this.sessions.invalidateAll(tenantId, product, workspaceId);
                const open = this.transition(tenantId, product, workspaceId, "open");
                const session = this.sessions.attach(tenantId, product, workspaceId, principalId);
                const running =
                    (await this.syncActivity(tenantId, product, workspaceId)) ?? open;
                this.events.emit(tenantId, product, workspaceId, "workspace_resumed", {
                    workspace: publicView(running),
                    session_id: session.session_id,
                });
                return { workspace: running, session_id: session.session_id };
            } catch (err) {
                await this.markFailed(
                    tenantId,
                    product,
                    workspaceId,
                    err instanceof Error ? err.message : "restore_failed",
                );
                throw err;
            }
        });
    }

    async destroy(
        tenantId: string,
        product: Product,
        workspaceId: string,
        principalId: string,
    ): Promise<WorkspaceRow> {
        return withWorkspaceLock(tenantId, product, workspaceId, async () => {
            const current = this.registry.get(tenantId, product, workspaceId);
            if (!current) throw new WorkspaceError("not_found", "workspace not found", 404);
            if (current.state === "destroyed") {
                // Idempotent double-destroy.
                return current;
            }
            assertActor(current, principalId, "destroy");
            this.sessions.invalidateAll(tenantId, product, workspaceId);
            try {
                this.transition(tenantId, product, workspaceId, "destroying");
                // O2 soft tombstone — retain row with destroyed_at.
                const destroyed = this.transition(tenantId, product, workspaceId, "destroyed", {
                    destroyed_at: new Date().toISOString(),
                });
                this.events.emit(tenantId, product, workspaceId, "workspace_destroyed", {
                    workspace: publicView(destroyed),
                });
                return destroyed;
            } catch (err) {
                await this.markFailed(
                    tenantId,
                    product,
                    workspaceId,
                    err instanceof Error ? err.message : "destroy_failed",
                );
                throw err;
            }
        });
    }

    async markFailed(
        tenantId: string,
        product: Product,
        workspaceId: string,
        reason: string,
    ): Promise<WorkspaceRow> {
        const current = this.registry.get(tenantId, product, workspaceId);
        if (!current) throw new WorkspaceError("not_found", "workspace not found", 404);
        if (current.state === "destroyed") return current;
        if (current.state === "failed") {
            return this.registry.setState(tenantId, product, workspaceId, "failed", {
                fail_reason: reason,
            });
        }
        if (!canTransition(current.state, "failed")) {
            // Force quarantine via registry when illegal from product states like open —
            // brief: creating|restoring|closing|destroying → failed; also allow from others for corruption.
            if (
                current.state === "open" ||
                current.state === "running" ||
                current.state === "suspended" ||
                current.state === "closed"
            ) {
                // Not in the creating|restoring|closing|destroying list — still allow operator path via closed→failed? 
                // Brief only lists creating|restoring|closing|destroying → failed.
                // For open/running use destroying path or closed. Use setState only if legal.
                throw new IllegalTransitionError(current.state, "failed");
            }
        }
        const failed = this.transition(tenantId, product, workspaceId, "failed", {
            fail_reason: reason,
        });
        this.events.emit(tenantId, product, workspaceId, "workspace_failed", {
            workspace: publicView(failed),
            reason,
        });
        return failed;
    }

    async syncActivity(
        tenantId: string,
        product: Product,
        workspaceId: string,
    ): Promise<WorkspaceRow | null> {
        const current = this.registry.get(tenantId, product, workspaceId);
        if (!current) return null;
        if (current.state !== "open" && current.state !== "running") return current;
        const active = this.sessions.countActive(tenantId, product, workspaceId);
        if (active > 0 && current.state === "open") {
            return this.transition(tenantId, product, workspaceId, "running");
        }
        if (active === 0 && current.state === "running") {
            return this.transition(tenantId, product, workspaceId, "open");
        }
        return current;
    }
}

let lifecycleSingleton: WorkspaceLifecycle | null = null;

export function getWorkspaceLifecycle(): WorkspaceLifecycle {
    if (!lifecycleSingleton) lifecycleSingleton = new WorkspaceLifecycleManager();
    return lifecycleSingleton;
}

export function _resetWorkspaceLifecycleForTests(): void {
    lifecycleSingleton = null;
    locks.clear();
}
