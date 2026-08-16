/**
 * WR-2 Project Registry + lifecycle (under a single Workspace).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { randomUUID } from "node:crypto";
import type { Product } from "../product.ts";
import { ensureWorkspaceStore, getWorkspaceRegistry } from "./registry.ts";
import { getWorkspaceEventBus } from "./events.ts";
import {
    getWorkspaceGraphStore,
} from "./graph.ts";
import { planeDb, nowIso } from "./db.ts";
import { withWorkspaceLock } from "./lifecycle.ts";
import {
    IllegalProjectTransitionError,
    PROJECT_STATES,
    WorkspaceError,
    type ArtifactRefRow,
    type ProjectState,
    type RelationshipRow,
    type WorkspaceProjectRow,
} from "./types.ts";

const LEGAL: ReadonlyMap<ProjectState, ReadonlySet<ProjectState>> = new Map([
    ["creating", new Set(["active", "destroyed"])],
    ["active", new Set(["archived", "destroyed"])],
    ["archived", new Set(["restoring", "destroyed"])],
    ["restoring", new Set(["active", "destroyed"])],
    ["destroyed", new Set()],
]);

export function canProjectTransition(from: ProjectState, to: ProjectState): boolean {
    return LEGAL.get(from)?.has(to) === true;
}

function assertProjectTransition(from: ProjectState, to: ProjectState): void {
    if (!canProjectTransition(from, to)) {
        throw new IllegalProjectTransitionError(from, to);
    }
}

function isProjectState(v: unknown): v is ProjectState {
    return typeof v === "string" && (PROJECT_STATES as readonly string[]).includes(v);
}

export function projectRowFrom(raw: Record<string, unknown>): WorkspaceProjectRow {
    const stateRaw = raw.state ?? "active";
    const state = isProjectState(stateRaw) ? stateRaw : "active";
    const created = String(raw.created_at);
    return {
        project_id: String(raw.project_id),
        workspace_id: String(raw.workspace_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        name: String(raw.name),
        created_at: created,
        state,
        owner_principal_id: String(raw.owner_principal_id ?? ""),
        metadata_json: String(raw.metadata_json ?? "{}"),
        labels_json: String(raw.labels_json ?? "[]"),
        updated_at: String(raw.updated_at ?? created),
        archived_at: raw.archived_at == null ? null : String(raw.archived_at),
        destroyed_at: raw.destroyed_at == null ? null : String(raw.destroyed_at),
    };
}

export function projectPublicJson(row: WorkspaceProjectRow): Record<string, unknown> {
    let metadata: Record<string, unknown> = {};
    let labels: unknown[] = [];
    try {
        const m = JSON.parse(row.metadata_json);
        if (m && typeof m === "object" && !Array.isArray(m)) metadata = m;
    } catch {
        metadata = {};
    }
    try {
        const l = JSON.parse(row.labels_json);
        if (Array.isArray(l)) labels = l;
    } catch {
        labels = [];
    }
    return {
        project_id: row.project_id,
        workspace_id: row.workspace_id,
        tenant_id: row.tenant_id,
        product: row.product,
        name: row.name,
        state: row.state,
        owner_principal_id: row.owner_principal_id,
        metadata,
        labels,
        created_at: row.created_at,
        updated_at: row.updated_at,
        archived_at: row.archived_at,
        destroyed_at: row.destroyed_at,
    };
}

const projectLocks = new Map<string, Promise<unknown>>();

async function withProjectLock<T>(
    tenantId: string,
    product: string,
    projectId: string,
    fn: () => Promise<T> | T,
): Promise<T> {
    const key = `${tenantId}\0${product}\0${projectId}`;
    const prev = projectLocks.get(key) ?? Promise.resolve();
    let release!: () => void;
    const gate = new Promise<void>((r) => {
        release = r;
    });
    const tail = prev.then(() => gate);
    projectLocks.set(
        key,
        tail.catch(() => undefined),
    );
    await prev.catch(() => undefined);
    try {
        return await fn();
    } finally {
        release();
        if (projectLocks.get(key) === tail) projectLocks.delete(key);
    }
}

export interface ProjectRegistry {
    get(tenantId: string, product: Product, projectId: string): WorkspaceProjectRow | null;
    list(
        tenantId: string,
        product: Product,
        workspaceId: string,
        opts?: { includeDestroyed?: boolean },
    ): WorkspaceProjectRow[];
    setState(
        tenantId: string,
        product: Product,
        projectId: string,
        state: ProjectState,
        patch?: Partial<{
            name: string;
            metadata_json: string;
            labels_json: string;
            archived_at: string | null;
            destroyed_at: string | null;
            owner_principal_id: string;
        }>,
    ): WorkspaceProjectRow;
    listStuckOnPlane(product: Product): WorkspaceProjectRow[];
}

class SqliteProjectRegistry implements ProjectRegistry {
    get(tenantId: string, product: Product, projectId: string): WorkspaceProjectRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_projects
                 WHERE tenant_id = ? AND product = ? AND project_id = ?`,
            )
            .get(tenantId, product, projectId) as Record<string, unknown> | undefined;
        return raw ? projectRowFrom(raw) : null;
    }

    list(
        tenantId: string,
        product: Product,
        workspaceId: string,
        opts: { includeDestroyed?: boolean } = {},
    ): WorkspaceProjectRow[] {
        ensureWorkspaceStore(product);
        const sql = opts.includeDestroyed
            ? `SELECT * FROM wr_projects
               WHERE tenant_id = ? AND product = ? AND workspace_id = ?
               ORDER BY created_at ASC`
            : `SELECT * FROM wr_projects
               WHERE tenant_id = ? AND product = ? AND workspace_id = ?
                 AND (state IS NULL OR state != 'destroyed')
               ORDER BY created_at ASC`;
        const rows = planeDb(product).prepare(sql).all(tenantId, product, workspaceId) as Record<
            string,
            unknown
        >[];
        return rows.map(projectRowFrom);
    }

    setState(
        tenantId: string,
        product: Product,
        projectId: string,
        state: ProjectState,
        patch: Partial<{
            name: string;
            metadata_json: string;
            labels_json: string;
            archived_at: string | null;
            destroyed_at: string | null;
            owner_principal_id: string;
        }> = {},
    ): WorkspaceProjectRow {
        ensureWorkspaceStore(product);
        const existing = this.get(tenantId, product, projectId);
        if (!existing) throw new WorkspaceError("not_found", "project not found", 404);
        const now = nowIso();
        planeDb(product)
            .prepare(
                `UPDATE wr_projects SET
                    state = ?,
                    updated_at = ?,
                    name = COALESCE(?, name),
                    metadata_json = COALESCE(?, metadata_json),
                    labels_json = COALESCE(?, labels_json),
                    owner_principal_id = COALESCE(?, owner_principal_id),
                    archived_at = CASE WHEN ? THEN ? ELSE archived_at END,
                    destroyed_at = CASE WHEN ? THEN ? ELSE destroyed_at END
                 WHERE tenant_id = ? AND product = ? AND project_id = ?`,
            )
            .run(
                state,
                now,
                patch.name !== undefined ? patch.name : null,
                patch.metadata_json !== undefined ? patch.metadata_json : null,
                patch.labels_json !== undefined ? patch.labels_json : null,
                patch.owner_principal_id !== undefined ? patch.owner_principal_id : null,
                patch.archived_at !== undefined ? 1 : null,
                patch.archived_at !== undefined ? patch.archived_at : null,
                patch.destroyed_at !== undefined ? 1 : null,
                patch.destroyed_at !== undefined ? patch.destroyed_at : null,
                tenantId,
                product,
                projectId,
            );
        if (patch.archived_at === null) {
            planeDb(product)
                .prepare(
                    `UPDATE wr_projects SET archived_at = NULL
                     WHERE tenant_id = ? AND product = ? AND project_id = ?`,
                )
                .run(tenantId, product, projectId);
        }
        if (patch.destroyed_at === null) {
            planeDb(product)
                .prepare(
                    `UPDATE wr_projects SET destroyed_at = NULL
                     WHERE tenant_id = ? AND product = ? AND project_id = ?`,
                )
                .run(tenantId, product, projectId);
        }
        return this.get(tenantId, product, projectId)!;
    }

    listStuckOnPlane(product: Product): WorkspaceProjectRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_projects WHERE state IN ('creating', 'restoring')`,
            )
            .all() as Record<string, unknown>[];
        return rows.map(projectRowFrom);
    }
}

let projectRegistrySingleton: ProjectRegistry | null = null;

export function getProjectRegistry(): ProjectRegistry {
    if (!projectRegistrySingleton) projectRegistrySingleton = new SqliteProjectRegistry();
    return projectRegistrySingleton;
}

export function _resetProjectRegistryForTests(): void {
    projectRegistrySingleton = null;
    projectLocks.clear();
}

export interface ProjectLifecycle {
    create(input: {
        tenantId: string;
        product: Product;
        workspaceId: string;
        ownerPrincipalId: string;
        name: string;
        labels?: string[];
        metadata?: Record<string, unknown>;
    }): Promise<WorkspaceProjectRow>;
    rename(
        tenantId: string,
        product: Product,
        projectId: string,
        principalId: string,
        name: string,
    ): Promise<WorkspaceProjectRow>;
    updateMetadata(
        tenantId: string,
        product: Product,
        projectId: string,
        principalId: string,
        patch: { name?: string; labels?: string[]; metadata?: Record<string, unknown> },
    ): Promise<WorkspaceProjectRow>;
    archive(
        tenantId: string,
        product: Product,
        projectId: string,
        principalId: string,
    ): Promise<WorkspaceProjectRow>;
    restore(
        tenantId: string,
        product: Product,
        projectId: string,
        principalId: string,
    ): Promise<WorkspaceProjectRow>;
    destroy(
        tenantId: string,
        product: Product,
        projectId: string,
        principalId: string,
    ): Promise<WorkspaceProjectRow>;
}

function assertProjectActor(row: WorkspaceProjectRow, principalId: string, destroy: boolean): void {
    if (destroy && row.owner_principal_id && row.owner_principal_id !== principalId) {
        throw new WorkspaceError("forbidden", "only owner may delete project", 403);
    }
}

class ProjectLifecycleManager implements ProjectLifecycle {
    private readonly projects: ProjectRegistry;
    private readonly graph: ReturnType<typeof getWorkspaceGraphStore>;
    private readonly events: ReturnType<typeof getWorkspaceEventBus>;

    constructor(
        projects: ProjectRegistry = getProjectRegistry(),
        graph: ReturnType<typeof getWorkspaceGraphStore> = getWorkspaceGraphStore(),
        events: ReturnType<typeof getWorkspaceEventBus> = getWorkspaceEventBus(),
    ) {
        this.projects = projects;
        this.graph = graph;
        this.events = events;
    }

    async create(input: {
        tenantId: string;
        product: Product;
        workspaceId: string;
        ownerPrincipalId: string;
        name: string;
        labels?: string[];
        metadata?: Record<string, unknown>;
    }): Promise<WorkspaceProjectRow> {
        const ws = getWorkspaceRegistry().get(input.tenantId, input.product, input.workspaceId);
        if (!ws) throw new WorkspaceError("not_found", "workspace not found", 404);
        if (ws.state === "destroyed") {
            throw new WorkspaceError("destroyed", "workspace is destroyed", 410);
        }
        const name = input.name.trim();
        if (!name) throw new WorkspaceError("invalid_name", "project name required");

        return withWorkspaceLock(input.tenantId, input.product, input.workspaceId, async () => {
            ensureWorkspaceStore(input.product);
            const projectId = `prj_${randomUUID().replace(/-/g, "").slice(0, 20)}`;
            const now = nowIso();
            const labelsJson = JSON.stringify(input.labels ?? []);
            const metadataJson = JSON.stringify(input.metadata ?? {});
            planeDb(input.product)
                .prepare(
                    `INSERT INTO wr_projects (
                        project_id, workspace_id, tenant_id, product, name, created_at,
                        state, owner_principal_id, metadata_json, labels_json, updated_at,
                        archived_at, destroyed_at
                     ) VALUES (?, ?, ?, ?, ?, ?, 'creating', ?, ?, ?, ?, NULL, NULL)`,
                )
                .run(
                    projectId,
                    input.workspaceId,
                    input.tenantId,
                    input.product,
                    name,
                    now,
                    input.ownerPrincipalId,
                    metadataJson,
                    labelsJson,
                    now,
                );
            const active = this.projects.setState(
                input.tenantId,
                input.product,
                projectId,
                "active",
            );
            this.graph.createRelationship({
                tenantId: input.tenantId,
                product: input.product,
                workspaceId: input.workspaceId,
                projectId,
                relType: "contains",
                fromKind: "workspace",
                fromId: input.workspaceId,
                toKind: "project",
                toId: projectId,
            });
            this.events.emit(input.tenantId, input.product, input.workspaceId, "project_created", {
                project: projectPublicJson(active),
            });
            this.events.emit(
                input.tenantId,
                input.product,
                input.workspaceId,
                "relationship_created",
                {
                    project_id: projectId,
                    rel_type: "contains",
                    from_kind: "workspace",
                    from_id: input.workspaceId,
                    to_kind: "project",
                    to_id: projectId,
                },
            );
            return active;
        });
    }

    async rename(
        tenantId: string,
        product: Product,
        projectId: string,
        principalId: string,
        name: string,
    ): Promise<WorkspaceProjectRow> {
        return this.updateMetadata(tenantId, product, projectId, principalId, { name });
    }

    async updateMetadata(
        tenantId: string,
        product: Product,
        projectId: string,
        principalId: string,
        patch: { name?: string; labels?: string[]; metadata?: Record<string, unknown> },
    ): Promise<WorkspaceProjectRow> {
        return withProjectLock(tenantId, product, projectId, async () => {
            const row = this.projects.get(tenantId, product, projectId);
            if (!row) throw new WorkspaceError("not_found", "project not found", 404);
            if (row.state === "destroyed") {
                throw new WorkspaceError("destroyed", "project is destroyed", 410);
            }
            assertProjectActor(row, principalId, false);
            if (row.state !== "active" && row.state !== "archived") {
                throw new WorkspaceError(
                    "invalid_state",
                    `cannot update project in state ${row.state}`,
                    409,
                );
            }
            const name = patch.name !== undefined ? patch.name.trim() : undefined;
            if (name !== undefined && !name) {
                throw new WorkspaceError("invalid_name", "project name required");
            }
            const updated = this.projects.setState(tenantId, product, projectId, row.state, {
                name,
                labels_json:
                    patch.labels !== undefined ? JSON.stringify(patch.labels) : undefined,
                metadata_json:
                    patch.metadata !== undefined ? JSON.stringify(patch.metadata) : undefined,
            });
            this.events.emit(tenantId, product, row.workspace_id, "project_updated", {
                project: projectPublicJson(updated),
            });
            return updated;
        });
    }

    async archive(
        tenantId: string,
        product: Product,
        projectId: string,
        principalId: string,
    ): Promise<WorkspaceProjectRow> {
        return withProjectLock(tenantId, product, projectId, async () => {
            const row = this.projects.get(tenantId, product, projectId);
            if (!row) throw new WorkspaceError("not_found", "project not found", 404);
            assertProjectActor(row, principalId, false);
            assertProjectTransition(row.state, "archived");
            const archived = this.projects.setState(tenantId, product, projectId, "archived", {
                archived_at: nowIso(),
            });
            this.events.emit(tenantId, product, row.workspace_id, "project_archived", {
                project: projectPublicJson(archived),
            });
            return archived;
        });
    }

    async restore(
        tenantId: string,
        product: Product,
        projectId: string,
        principalId: string,
    ): Promise<WorkspaceProjectRow> {
        return withProjectLock(tenantId, product, projectId, async () => {
            const row = this.projects.get(tenantId, product, projectId);
            if (!row) throw new WorkspaceError("not_found", "project not found", 404);
            assertProjectActor(row, principalId, false);
            assertProjectTransition(row.state, "restoring");
            this.projects.setState(tenantId, product, projectId, "restoring");
            const active = this.projects.setState(tenantId, product, projectId, "active", {
                archived_at: null,
            });
            this.events.emit(tenantId, product, row.workspace_id, "project_restored", {
                project: projectPublicJson(active),
            });
            return active;
        });
    }

    async destroy(
        tenantId: string,
        product: Product,
        projectId: string,
        principalId: string,
    ): Promise<WorkspaceProjectRow> {
        return withProjectLock(tenantId, product, projectId, async () => {
            const row = this.projects.get(tenantId, product, projectId);
            if (!row) throw new WorkspaceError("not_found", "project not found", 404);
            if (row.state === "destroyed") return row;
            assertProjectActor(row, principalId, true);
            assertProjectTransition(row.state, "destroyed");
            // Soft-detach artifacts + remove edges
            for (const art of this.graph.listArtifacts(tenantId, product, projectId)) {
                this.graph.detachArtifact(tenantId, product, projectId, art.artifact_ref_id);
                this.events.emit(tenantId, product, row.workspace_id, "artifact_detached", {
                    project_id: projectId,
                    artifact_ref_id: art.artifact_ref_id,
                });
            }
            for (const rel of this.graph.listRelationships(tenantId, product, projectId)) {
                this.graph.removeRelationship(tenantId, product, rel.relationship_id);
                this.events.emit(tenantId, product, row.workspace_id, "relationship_removed", {
                    project_id: projectId,
                    relationship_id: rel.relationship_id,
                });
            }
            const destroyed = this.projects.setState(tenantId, product, projectId, "destroyed", {
                destroyed_at: nowIso(),
            });
            this.events.emit(tenantId, product, row.workspace_id, "project_deleted", {
                project: projectPublicJson(destroyed),
            });
            return destroyed;
        });
    }
}

let projectLifecycleSingleton: ProjectLifecycle | null = null;

export function getProjectLifecycle(): ProjectLifecycle {
    if (!projectLifecycleSingleton) projectLifecycleSingleton = new ProjectLifecycleManager();
    return projectLifecycleSingleton;
}

export function _resetProjectLifecycleForTests(): void {
    projectLifecycleSingleton = null;
}

/** Resolve project tree: project + artifacts + relationships (no algorithms). */
export function resolveProjectTree(
    tenantId: string,
    product: Product,
    projectId: string,
): {
    project: WorkspaceProjectRow;
    artifacts: ArtifactRefRow[];
    relationships: RelationshipRow[];
} {
    const project = getProjectRegistry().get(tenantId, product, projectId);
    if (!project) throw new WorkspaceError("not_found", "project not found", 404);
    const graph = getWorkspaceGraphStore();
    return {
        project,
        artifacts: graph.listArtifacts(tenantId, product, projectId),
        relationships: graph.listRelationships(tenantId, product, projectId),
    };
}