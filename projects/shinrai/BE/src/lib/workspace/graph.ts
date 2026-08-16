/**
 * WR-2 Workspace Graph — deterministic metadata edges (not execution).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { randomUUID } from "node:crypto";
import type { Product } from "../product.ts";
import { ensureWorkspaceStore } from "./registry.ts";
import { planeDb, nowIso } from "./db.ts";
import {
    ARTIFACT_KINDS,
    RELATIONSHIP_TYPES,
    WorkspaceError,
    type ArtifactKind,
    type ArtifactRefRow,
    type GraphNodeKind,
    type RelationshipRow,
    type RelationshipType,
} from "./types.ts";

function isArtifactKind(v: unknown): v is ArtifactKind {
    return typeof v === "string" && (ARTIFACT_KINDS as readonly string[]).includes(v);
}

function isRelType(v: unknown): v is RelationshipType {
    return typeof v === "string" && (RELATIONSHIP_TYPES as readonly string[]).includes(v);
}

function artifactFrom(raw: Record<string, unknown>): ArtifactRefRow {
    const kind = raw.kind;
    if (!isArtifactKind(kind)) {
        throw new WorkspaceError("invalid_artifact_kind", `invalid artifact kind: ${String(kind)}`);
    }
    return {
        artifact_ref_id: String(raw.artifact_ref_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        workspace_id: String(raw.workspace_id),
        project_id: String(raw.project_id),
        kind,
        external_id: String(raw.external_id),
        label: String(raw.label ?? ""),
        metadata_json: String(raw.metadata_json ?? "{}"),
        created_at: String(raw.created_at),
        detached_at: raw.detached_at == null ? null : String(raw.detached_at),
    };
}

function relFrom(raw: Record<string, unknown>): RelationshipRow {
    const relType = raw.rel_type;
    if (!isRelType(relType)) {
        throw new WorkspaceError("invalid_relationship", `invalid relationship type: ${String(relType)}`);
    }
    return {
        relationship_id: String(raw.relationship_id),
        tenant_id: String(raw.tenant_id),
        product: String(raw.product),
        workspace_id: String(raw.workspace_id),
        project_id: String(raw.project_id),
        rel_type: relType,
        from_kind: String(raw.from_kind) as GraphNodeKind,
        from_id: String(raw.from_id),
        to_kind: String(raw.to_kind) as GraphNodeKind,
        to_id: String(raw.to_id),
        created_at: String(raw.created_at),
        removed_at: raw.removed_at == null ? null : String(raw.removed_at),
    };
}

export function assertRelationshipType(v: unknown): RelationshipType {
    if (!isRelType(v)) {
        throw new WorkspaceError(
            "invalid_relationship",
            `relationship type must be one of: ${RELATIONSHIP_TYPES.join(", ")}`,
        );
    }
    return v;
}

export function assertArtifactKind(v: unknown): ArtifactKind {
    if (!isArtifactKind(v)) {
        throw new WorkspaceError(
            "invalid_artifact_kind",
            `artifact kind must be one of: ${ARTIFACT_KINDS.join(", ")}`,
        );
    }
    return v;
}

export interface WorkspaceGraphStore {
    attachArtifact(input: {
        tenantId: string;
        product: Product;
        workspaceId: string;
        projectId: string;
        kind: ArtifactKind;
        externalId: string;
        label?: string;
        metadata?: Record<string, unknown>;
    }): ArtifactRefRow;
    detachArtifact(
        tenantId: string,
        product: Product,
        projectId: string,
        artifactRefId: string,
    ): ArtifactRefRow | null;
    listArtifacts(
        tenantId: string,
        product: Product,
        projectId: string,
        opts?: { includeDetached?: boolean },
    ): ArtifactRefRow[];
    getArtifact(
        tenantId: string,
        product: Product,
        artifactRefId: string,
    ): ArtifactRefRow | null;
    createRelationship(input: {
        tenantId: string;
        product: Product;
        workspaceId: string;
        projectId: string;
        relType: RelationshipType;
        fromKind: GraphNodeKind;
        fromId: string;
        toKind: GraphNodeKind;
        toId: string;
    }): RelationshipRow;
    removeRelationship(
        tenantId: string,
        product: Product,
        relationshipId: string,
    ): RelationshipRow | null;
    listRelationships(
        tenantId: string,
        product: Product,
        projectId: string,
        opts?: { includeRemoved?: boolean },
    ): RelationshipRow[];
    listWorkspaceRelationships(
        tenantId: string,
        product: Product,
        workspaceId: string,
    ): RelationshipRow[];
}

class SqliteWorkspaceGraphStore implements WorkspaceGraphStore {
    attachArtifact(input: {
        tenantId: string;
        product: Product;
        workspaceId: string;
        projectId: string;
        kind: ArtifactKind;
        externalId: string;
        label?: string;
        metadata?: Record<string, unknown>;
    }): ArtifactRefRow {
        ensureWorkspaceStore(input.product);
        const externalId = String(input.externalId ?? "").trim();
        if (!externalId) {
            throw new WorkspaceError("invalid_external_id", "external_id required");
        }
        const existing = planeDb(input.product)
            .prepare(
                `SELECT * FROM wr_artifacts
                 WHERE tenant_id = ? AND product = ? AND project_id = ?
                   AND kind = ? AND external_id = ? AND detached_at IS NULL`,
            )
            .get(
                input.tenantId,
                input.product,
                input.projectId,
                input.kind,
                externalId,
            ) as Record<string, unknown> | undefined;
        if (existing) {
            return artifactFrom(existing);
        }
        const id = `art_${randomUUID().replace(/-/g, "").slice(0, 20)}`;
        const created = nowIso();
        const metadataJson = JSON.stringify(input.metadata ?? {});
        planeDb(input.product)
            .prepare(
                `INSERT INTO wr_artifacts (
                    artifact_ref_id, tenant_id, product, workspace_id, project_id,
                    kind, external_id, label, metadata_json, created_at, detached_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)`,
            )
            .run(
                id,
                input.tenantId,
                input.product,
                input.workspaceId,
                input.projectId,
                input.kind,
                externalId,
                input.label?.trim() || "",
                metadataJson,
                created,
            );
        // Deterministic contains: project → artifact
        this.createRelationship({
            tenantId: input.tenantId,
            product: input.product,
            workspaceId: input.workspaceId,
            projectId: input.projectId,
            relType: "contains",
            fromKind: "project",
            fromId: input.projectId,
            toKind: "artifact",
            toId: id,
        });
        return this.getArtifact(input.tenantId, input.product, id)!;
    }

    detachArtifact(
        tenantId: string,
        product: Product,
        projectId: string,
        artifactRefId: string,
    ): ArtifactRefRow | null {
        ensureWorkspaceStore(product);
        const row = this.getArtifact(tenantId, product, artifactRefId);
        if (!row || row.project_id !== projectId) return null;
        if (row.detached_at) return row;
        const now = nowIso();
        planeDb(product)
            .prepare(
                `UPDATE wr_artifacts SET detached_at = ?
                 WHERE tenant_id = ? AND product = ? AND artifact_ref_id = ?`,
            )
            .run(now, tenantId, product, artifactRefId);
        // Soft-remove contains edges to this artifact
        planeDb(product)
            .prepare(
                `UPDATE wr_relationships SET removed_at = ?
                 WHERE tenant_id = ? AND product = ? AND project_id = ?
                   AND to_kind = 'artifact' AND to_id = ? AND removed_at IS NULL`,
            )
            .run(now, tenantId, product, projectId, artifactRefId);
        return this.getArtifact(tenantId, product, artifactRefId);
    }

    listArtifacts(
        tenantId: string,
        product: Product,
        projectId: string,
        opts: { includeDetached?: boolean } = {},
    ): ArtifactRefRow[] {
        ensureWorkspaceStore(product);
        const sql = opts.includeDetached
            ? `SELECT * FROM wr_artifacts
               WHERE tenant_id = ? AND product = ? AND project_id = ?
               ORDER BY created_at ASC`
            : `SELECT * FROM wr_artifacts
               WHERE tenant_id = ? AND product = ? AND project_id = ?
                 AND detached_at IS NULL
               ORDER BY created_at ASC`;
        const rows = planeDb(product).prepare(sql).all(tenantId, product, projectId) as Record<
            string,
            unknown
        >[];
        return rows.map(artifactFrom);
    }

    getArtifact(
        tenantId: string,
        product: Product,
        artifactRefId: string,
    ): ArtifactRefRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_artifacts
                 WHERE tenant_id = ? AND product = ? AND artifact_ref_id = ?`,
            )
            .get(tenantId, product, artifactRefId) as Record<string, unknown> | undefined;
        return raw ? artifactFrom(raw) : null;
    }

    createRelationship(input: {
        tenantId: string;
        product: Product;
        workspaceId: string;
        projectId: string;
        relType: RelationshipType;
        fromKind: GraphNodeKind;
        fromId: string;
        toKind: GraphNodeKind;
        toId: string;
    }): RelationshipRow {
        ensureWorkspaceStore(input.product);
        const allowedKinds: GraphNodeKind[] = ["workspace", "project", "artifact", "agent"];
        if (!allowedKinds.includes(input.fromKind) || !allowedKinds.includes(input.toKind)) {
            throw new WorkspaceError("invalid_graph_node", "from_kind/to_kind must be workspace|project|artifact|agent");
        }
        // Idempotent: same active edge returns existing
        const existing = planeDb(input.product)
            .prepare(
                `SELECT * FROM wr_relationships
                 WHERE tenant_id = ? AND product = ? AND project_id = ?
                   AND rel_type = ? AND from_kind = ? AND from_id = ?
                   AND to_kind = ? AND to_id = ? AND removed_at IS NULL`,
            )
            .get(
                input.tenantId,
                input.product,
                input.projectId,
                input.relType,
                input.fromKind,
                input.fromId,
                input.toKind,
                input.toId,
            ) as Record<string, unknown> | undefined;
        if (existing) return relFrom(existing);

        const id = `rel_${randomUUID().replace(/-/g, "").slice(0, 20)}`;
        const created = nowIso();
        planeDb(input.product)
            .prepare(
                `INSERT INTO wr_relationships (
                    relationship_id, tenant_id, product, workspace_id, project_id,
                    rel_type, from_kind, from_id, to_kind, to_id, created_at, removed_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)`,
            )
            .run(
                id,
                input.tenantId,
                input.product,
                input.workspaceId,
                input.projectId,
                input.relType,
                input.fromKind,
                input.fromId,
                input.toKind,
                input.toId,
                created,
            );
        return this.listRelationships(input.tenantId, input.product, input.projectId, {
            includeRemoved: true,
        }).find((r) => r.relationship_id === id)!;
    }

    removeRelationship(
        tenantId: string,
        product: Product,
        relationshipId: string,
    ): RelationshipRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_relationships
                 WHERE tenant_id = ? AND product = ? AND relationship_id = ?`,
            )
            .get(tenantId, product, relationshipId) as Record<string, unknown> | undefined;
        if (!raw) return null;
        const row = relFrom(raw);
        if (row.removed_at) return row;
        planeDb(product)
            .prepare(
                `UPDATE wr_relationships SET removed_at = ?
                 WHERE tenant_id = ? AND product = ? AND relationship_id = ?`,
            )
            .run(nowIso(), tenantId, product, relationshipId);
        const updated = planeDb(product)
            .prepare(
                `SELECT * FROM wr_relationships
                 WHERE tenant_id = ? AND product = ? AND relationship_id = ?`,
            )
            .get(tenantId, product, relationshipId) as Record<string, unknown>;
        return relFrom(updated);
    }

    listRelationships(
        tenantId: string,
        product: Product,
        projectId: string,
        opts: { includeRemoved?: boolean } = {},
    ): RelationshipRow[] {
        ensureWorkspaceStore(product);
        const sql = opts.includeRemoved
            ? `SELECT * FROM wr_relationships
               WHERE tenant_id = ? AND product = ? AND project_id = ?
               ORDER BY created_at ASC`
            : `SELECT * FROM wr_relationships
               WHERE tenant_id = ? AND product = ? AND project_id = ?
                 AND removed_at IS NULL
               ORDER BY created_at ASC`;
        const rows = planeDb(product).prepare(sql).all(tenantId, product, projectId) as Record<
            string,
            unknown
        >[];
        return rows.map(relFrom);
    }

    listWorkspaceRelationships(
        tenantId: string,
        product: Product,
        workspaceId: string,
    ): RelationshipRow[] {
        ensureWorkspaceStore(product);
        const rows = planeDb(product)
            .prepare(
                `SELECT * FROM wr_relationships
                 WHERE tenant_id = ? AND product = ? AND workspace_id = ?
                   AND removed_at IS NULL
                 ORDER BY created_at ASC`,
            )
            .all(tenantId, product, workspaceId) as Record<string, unknown>[];
        return rows.map(relFrom);
    }
}

let graphSingleton: WorkspaceGraphStore | null = null;

export function getWorkspaceGraphStore(): WorkspaceGraphStore {
    if (!graphSingleton) graphSingleton = new SqliteWorkspaceGraphStore();
    return graphSingleton;
}

export function _resetWorkspaceGraphForTests(): void {
    graphSingleton = null;
}
