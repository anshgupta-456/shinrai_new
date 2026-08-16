/**
 * WR-1 Workspace Session Manager — attach / TTL / invalidate.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { randomUUID } from "node:crypto";
import type Database from "better-sqlite3";
import { getDb, getFactoryDb } from "../../db/shinraiDb.ts";
import type { Product } from "../product.ts";
import { ensureWorkspaceStore } from "./registry.ts";
import type { WorkspaceSessionRow } from "./types.ts";

function planeDb(product: Product): Database.Database {
    const plane = product === "factory" ? getFactoryDb() : getDb();
    return (plane as unknown as { db: Database.Database }).db;
}

function nowIso(): string {
    return new Date().toISOString();
}

/** Default session TTL (seconds). Override via SHINRAI_WORKSPACE_SESSION_TTL_SEC. */
export function sessionTtlSec(): number {
    const raw = process.env.SHINRAI_WORKSPACE_SESSION_TTL_SEC;
    const n = raw ? Number(raw) : 86_400;
    return Number.isFinite(n) && n > 0 ? Math.floor(n) : 86_400;
}

export interface WorkspaceSessionManager {
    attach(
        tenantId: string,
        product: Product,
        workspaceId: string,
        principalId: string,
    ): WorkspaceSessionRow;
    invalidateAll(tenantId: string, product: Product, workspaceId: string): number;
    invalidate(tenantId: string, product: Product, sessionId: string): boolean;
    countActive(tenantId: string, product: Product, workspaceId: string): number;
    getActive(
        tenantId: string,
        product: Product,
        sessionId: string,
    ): WorkspaceSessionRow | null;
    /** Drop expired sessions; returns number invalidated. */
    reapExpired(tenantId: string, product: Product, workspaceId?: string): number;
}

class SqliteWorkspaceSessionManager implements WorkspaceSessionManager {
    attach(
        tenantId: string,
        product: Product,
        workspaceId: string,
        principalId: string,
    ): WorkspaceSessionRow {
        ensureWorkspaceStore(product);
        const sessionId = `wss_${randomUUID().replace(/-/g, "").slice(0, 24)}`;
        const created = nowIso();
        const expires = new Date(Date.now() + sessionTtlSec() * 1000).toISOString();
        planeDb(product)
            .prepare(
                `INSERT INTO wr_sessions (
                    session_id, workspace_id, tenant_id, product, principal_id,
                    created_at, expires_at, invalidated_at
                 ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)`,
            )
            .run(sessionId, workspaceId, tenantId, product, principalId, created, expires);
        return {
            session_id: sessionId,
            workspace_id: workspaceId,
            tenant_id: tenantId,
            product,
            principal_id: principalId,
            created_at: created,
            expires_at: expires,
            invalidated_at: null,
        };
    }

    invalidateAll(tenantId: string, product: Product, workspaceId: string): number {
        ensureWorkspaceStore(product);
        const now = nowIso();
        return planeDb(product)
            .prepare(
                `UPDATE wr_sessions SET invalidated_at = ?
                 WHERE tenant_id = ? AND product = ? AND workspace_id = ?
                   AND invalidated_at IS NULL`,
            )
            .run(now, tenantId, product, workspaceId).changes;
    }

    invalidate(tenantId: string, product: Product, sessionId: string): boolean {
        ensureWorkspaceStore(product);
        const n = planeDb(product)
            .prepare(
                `UPDATE wr_sessions SET invalidated_at = ?
                 WHERE tenant_id = ? AND product = ? AND session_id = ?
                   AND invalidated_at IS NULL`,
            )
            .run(nowIso(), tenantId, product, sessionId).changes;
        return n > 0;
    }

    countActive(tenantId: string, product: Product, workspaceId: string): number {
        ensureWorkspaceStore(product);
        this.reapExpired(tenantId, product, workspaceId);
        const row = planeDb(product)
            .prepare(
                `SELECT COUNT(*) AS n FROM wr_sessions
                 WHERE tenant_id = ? AND product = ? AND workspace_id = ?
                   AND invalidated_at IS NULL AND expires_at > ?`,
            )
            .get(tenantId, product, workspaceId, nowIso()) as { n: number };
        return Number(row?.n ?? 0);
    }

    getActive(
        tenantId: string,
        product: Product,
        sessionId: string,
    ): WorkspaceSessionRow | null {
        ensureWorkspaceStore(product);
        const raw = planeDb(product)
            .prepare(
                `SELECT * FROM wr_sessions
                 WHERE tenant_id = ? AND product = ? AND session_id = ?
                   AND invalidated_at IS NULL AND expires_at > ?`,
            )
            .get(tenantId, product, sessionId, nowIso()) as WorkspaceSessionRow | undefined;
        return raw ?? null;
    }

    reapExpired(tenantId: string, product: Product, workspaceId?: string): number {
        ensureWorkspaceStore(product);
        const now = nowIso();
        if (workspaceId) {
            return planeDb(product)
                .prepare(
                    `UPDATE wr_sessions SET invalidated_at = ?
                     WHERE tenant_id = ? AND product = ? AND workspace_id = ?
                       AND invalidated_at IS NULL AND expires_at <= ?`,
                )
                .run(now, tenantId, product, workspaceId, now).changes;
        }
        return planeDb(product)
            .prepare(
                `UPDATE wr_sessions SET invalidated_at = ?
                 WHERE tenant_id = ? AND product = ?
                   AND invalidated_at IS NULL AND expires_at <= ?`,
            )
            .run(now, tenantId, product, now).changes;
    }
}

let sessionSingleton: WorkspaceSessionManager | null = null;

export function getWorkspaceSessionManager(): WorkspaceSessionManager {
    if (!sessionSingleton) sessionSingleton = new SqliteWorkspaceSessionManager();
    return sessionSingleton;
}

export function _resetWorkspaceSessionsForTests(): void {
    sessionSingleton = null;
}
