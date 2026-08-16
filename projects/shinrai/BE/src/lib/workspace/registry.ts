/**
 * WR-1 Workspace Registry — durable CRUD under Core DB ns discipline.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { randomUUID } from "node:crypto";
import type Database from "better-sqlite3";
import { getDb, getFactoryDb } from "../../db/shinraiDb.ts";
import type { Product } from "../product.ts";
import { ensureWorkspaceSchema } from "./schema.ts";
import {
    WORKSPACE_STATES,
    PROJECT_STATES,
    WorkspaceError,
    type ProjectState,
    type WorkspaceProjectRow,
    type WorkspaceRow,
    type WorkspaceState,
} from "./types.ts";

function planeDb(product: Product): Database.Database {
    const plane = product === "factory" ? getFactoryDb() : getDb();
    return (plane as unknown as { db: Database.Database }).db;
}

function projectRowFromRaw(raw: Record<string, unknown>): WorkspaceProjectRow {
    const stateRaw = raw.state ?? "active";
    const state =
        typeof stateRaw === "string" && (PROJECT_STATES as readonly string[]).includes(stateRaw)
            ? (stateRaw as ProjectState)
            : "active";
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

/** Ensure WR tables exist on the plane that will serve this product. */
export function ensureWorkspaceStore(product: Product): void {
    ensureWorkspaceSchema(planeDb(product));
}

function nowIso(): string {
    return new Date().toISOString();
}

function isState(v: unknown): v is WorkspaceState {
    return typeof v === "string" && (WORKSPACE_STATES as readonly string[]).includes(v);
}

function rowFrom(raw: Record<string, unknown>): WorkspaceRow {
    const state = raw.state;
    if (!isState(state)) {
        throw new WorkspaceError(
            "corrupt_state",
            `invalid workspace state enum: ${String(state)}`,
            500,
        );
    }
    return {
        workspace_id: String(raw.workspace_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        owner_principal_id: String(raw.owner_principal_id),
        title: String(raw.title ?? ""),
        labels_json: String(raw.labels_json ?? "[]"),
        state,
        default_project_id: raw.default_project_id == null ? null : String(raw.default_project_id),
        checkpoint_ref: raw.checkpoint_ref == null ? null : String(raw.checkpoint_ref),
        checkpoint_json: raw.checkpoint_json == null ? null : String(raw.checkpoint_json),
        created_at: String(raw.created_at),
        updated_at: String(raw.updated_at),
        closed_at: raw.closed_at == null ? null : String(raw.closed_at),
        destroyed_at: raw.destroyed_at == null ? null : String(raw.destroyed_at),
        fail_reason: raw.fail_reason == null ? null : String(raw.fail_reason),
    };
}

export interface WorkspaceRegistry {
    insertCreating(input: {
        tenantId: string;
        product: Product;
        ownerPrincipalId: string;
        title?: string;
        labels?: string[];
    }): WorkspaceRow;
    finalizeCreate(tenantId: string, product: Product, workspaceId: string, projectId: string): WorkspaceRow;
    get(tenantId: string, product: Product, workspaceId: string): WorkspaceRow | null;
    list(tenantId: string, product: Product): WorkspaceRow[];
    setState(
        tenantId: string,
        product: Product,
        workspaceId: string,
        state: WorkspaceState,
        patch?: Partial<{
            closed_at: string | null;
            destroyed_at: string | null;
            fail_reason: string | null;
            checkpoint_ref: string | null;
            checkpoint_json: string | null;
            default_project_id: string | null;
        }>,
    ): WorkspaceRow;
    insertProject(input: {
        tenantId: string;
        product: Product;
        workspaceId: string;
        name: string;
        ownerPrincipalId?: string;
    }): WorkspaceProjectRow;
    listProjects(tenantId: string, product: Product, workspaceId: string): WorkspaceProjectRow[];
    /** All rows on a plane (boot recovery); not ns-filtered — BE-internal only. */
    listAllOnPlane(product: Product): WorkspaceRow[];
}

class SqliteWorkspaceRegistry implements WorkspaceRegistry {
    insertCreating(input: {
        tenantId: string;
        product: Product;
        ownerPrincipalId: string;
        title?: string;
        labels?: string[];
    }): WorkspaceRow {
        ensureWorkspaceStore(input.product);
        const db = planeDb(input.product);
        const workspaceId = `ws_${randomUUID().replace(/-/g, "").slice(0, 24)}`;
        const now = nowIso();
        const labelsJson = JSON.stringify(Array.isArray(input.labels) ? input.labels : []);
        db.prepare(
            `INSERT INTO wr_workspaces (
                workspace_id, tenant_id, product, owner_principal_id, title, labels_json,
                state, default_project_id, checkpoint_ref, checkpoint_json,
                created_at, updated_at, closed_at, destroyed_at, fail_reason
             ) VALUES (?, ?, ?, ?, ?, ?, 'creating', NULL, NULL, NULL, ?, ?, NULL, NULL, NULL)`,
        ).run(
            workspaceId,
            input.tenantId,
            input.product,
            input.ownerPrincipalId,
            input.title?.trim() || "",
            labelsJson,
            now,
            now,
        );
        const row = this.get(input.tenantId, input.product, workspaceId);
        if (!row) throw new WorkspaceError("create_failed", "workspace insert vanished", 500);
        return row;
    }

    finalizeCreate(
        tenantId: string,
        product: Product,
        workspaceId: string,
        projectId: string,
    ): WorkspaceRow {
        return this.setState(tenantId, product, workspaceId, "open", {
            default_project_id: projectId,
            fail_reason: null,
        });
    }

    get(tenantId: string, product: Product, workspaceId: string): WorkspaceRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_workspaces
                 WHERE tenant_id = ? AND product = ? AND workspace_id = ?`,
            )
            .get(tenantId, product, workspaceId) as Record<string, unknown> | undefined;
        if (!raw) return null;
        try {
            return rowFrom(raw);
        } catch (err) {
            if (err instanceof WorkspaceError && err.code === "corrupt_state") {
                // Quarantine corrupt enum to failed (brief §11).
                planeDb(product)
                    .prepare(
                        `UPDATE wr_workspaces SET state = 'failed', fail_reason = ?, updated_at = ?
                         WHERE tenant_id = ? AND product = ? AND workspace_id = ?`,
                    )
                    .run(
                        `corrupt_state:${String(raw.state)}`,
                        nowIso(),
                        tenantId,
                        product,
                        workspaceId,
                    );
                const fixed = planeDb(product)
                    .prepare(
                        `SELECT * FROM wr_workspaces
                         WHERE tenant_id = ? AND product = ? AND workspace_id = ?`,
                    )
                    .get(tenantId, product, workspaceId) as Record<string, unknown>;
                return rowFrom(fixed);
            }
            throw err;
        }
    }

    list(tenantId: string, product: Product): WorkspaceRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_workspaces
                 WHERE tenant_id = ? AND product = ?
                 ORDER BY updated_at DESC`,
            )
            .all(tenantId, product) as Record<string, unknown>[];
        return rows.map((r) => {
            try {
                return rowFrom(r);
            } catch {
                return this.get(tenantId, product, String(r.workspace_id))!;
            }
        }).filter(Boolean);
    }

    setState(
        tenantId: string,
        product: Product,
        workspaceId: string,
        state: WorkspaceState,
        patch: Partial<{
            closed_at: string | null;
            destroyed_at: string | null;
            fail_reason: string | null;
            checkpoint_ref: string | null;
            checkpoint_json: string | null;
            default_project_id: string | null;
        }> = {},
    ): WorkspaceRow {
        ensureWorkspaceStore(product);
        const now = nowIso();
        const existing = this.get(tenantId, product, workspaceId);
        if (!existing) {
            throw new WorkspaceError("not_found", "workspace not found", 404);
        }
        planeDb(product)
            .prepare(
                `UPDATE wr_workspaces SET
                    state = ?,
                    updated_at = ?,
                    closed_at = COALESCE(?, closed_at),
                    destroyed_at = COALESCE(?, destroyed_at),
                    fail_reason = CASE WHEN ? IS NOT NULL THEN ? ELSE fail_reason END,
                    checkpoint_ref = CASE WHEN ? THEN ? ELSE checkpoint_ref END,
                    checkpoint_json = CASE WHEN ? THEN ? ELSE checkpoint_json END,
                    default_project_id = CASE WHEN ? THEN ? ELSE default_project_id END
                 WHERE tenant_id = ? AND product = ? AND workspace_id = ?`,
            )
            .run(
                state,
                now,
                patch.closed_at !== undefined ? patch.closed_at : null,
                patch.destroyed_at !== undefined ? patch.destroyed_at : null,
                patch.fail_reason !== undefined ? 1 : null,
                patch.fail_reason !== undefined ? patch.fail_reason : null,
                patch.checkpoint_ref !== undefined ? 1 : null,
                patch.checkpoint_ref !== undefined ? patch.checkpoint_ref : null,
                patch.checkpoint_json !== undefined ? 1 : null,
                patch.checkpoint_json !== undefined ? patch.checkpoint_json : null,
                patch.default_project_id !== undefined ? 1 : null,
                patch.default_project_id !== undefined ? patch.default_project_id : null,
                tenantId,
                product,
                workspaceId,
            );
        // Allow clearing closed_at / destroyed_at / fail_reason explicitly with null when keys set.
        if (patch.closed_at === null) {
            planeDb(product)
                .prepare(
                    `UPDATE wr_workspaces SET closed_at = NULL
                     WHERE tenant_id = ? AND product = ? AND workspace_id = ?`,
                )
                .run(tenantId, product, workspaceId);
        }
        if (patch.destroyed_at === null) {
            planeDb(product)
                .prepare(
                    `UPDATE wr_workspaces SET destroyed_at = NULL
                     WHERE tenant_id = ? AND product = ? AND workspace_id = ?`,
                )
                .run(tenantId, product, workspaceId);
        }
        if (patch.fail_reason === null) {
            planeDb(product)
                .prepare(
                    `UPDATE wr_workspaces SET fail_reason = NULL
                     WHERE tenant_id = ? AND product = ? AND workspace_id = ?`,
                )
                .run(tenantId, product, workspaceId);
        }
        const row = this.get(tenantId, product, workspaceId);
        if (!row) throw new WorkspaceError("not_found", "workspace not found", 404);
        return row;
    }

    insertProject(input: {
        tenantId: string;
        product: Product;
        workspaceId: string;
        name: string;
        ownerPrincipalId?: string;
    }): WorkspaceProjectRow {
        ensureWorkspaceStore(input.product);
        const projectId = `prj_${randomUUID().replace(/-/g, "").slice(0, 20)}`;
        const created = nowIso();
        const owner = input.ownerPrincipalId ?? "";
        planeDb(input.product)
            .prepare(
                `INSERT INTO wr_projects (
                    project_id, workspace_id, tenant_id, product, name, created_at,
                    state, owner_principal_id, metadata_json, labels_json, updated_at,
                    archived_at, destroyed_at
                 ) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, '{}', '[]', ?, NULL, NULL)`,
            )
            .run(
                projectId,
                input.workspaceId,
                input.tenantId,
                input.product,
                input.name,
                created,
                owner,
                created,
            );
        return projectRowFromRaw(
            planeDb(input.product)
                .prepare(
                    `SELECT * FROM wr_projects
                     WHERE tenant_id = ? AND product = ? AND project_id = ?`,
                )
                .get(input.tenantId, input.product, projectId) as Record<string, unknown>,
        );
    }

    listProjects(
        tenantId: string,
        product: Product,
        workspaceId: string,
    ): WorkspaceProjectRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_projects
                 WHERE tenant_id = ? AND product = ? AND workspace_id = ?
                 ORDER BY created_at ASC`,
            )
            .all(tenantId, product, workspaceId) as Record<string, unknown>[];
        return rows.map(projectRowFromRaw);
    }

    listAllOnPlane(product: Product): WorkspaceRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(`SELECT * FROM wr_workspaces`)
            .all() as Record<string, unknown>[];
        const out: WorkspaceRow[] = [];
        for (const r of rows) {
            try {
                out.push(rowFrom(r));
            } catch {
                const fixed = this.get(String(r.tenant_id), product, String(r.workspace_id));
                if (fixed) out.push(fixed);
            }
        }
        return out;
    }
}

let singleton: WorkspaceRegistry | null = null;

export function getWorkspaceRegistry(): WorkspaceRegistry {
    if (!singleton) singleton = new SqliteWorkspaceRegistry();
    return singleton;
}

/** Test helper — reset singleton between hermetic DB paths. */
export function _resetWorkspaceRegistryForTests(): void {
    singleton = null;
}
