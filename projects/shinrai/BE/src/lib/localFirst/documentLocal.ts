/**
 * localFirst/documentLocal.ts — document text + un-index against local index.db.
 */
import type { Product } from "../product.ts";
import { openIndexDb } from "./indexDb.ts";
import { ensureWorkspace } from "./workspace.ts";

/** Reassemble extracted text from local chunks (ordered by chunk_index). */
export function localDocumentText(
    tenant: string,
    product: Product,
    documentId: string,
    env: NodeJS.ProcessEnv = process.env,
): string {
    const ws = ensureWorkspace(tenant, product, env);
    const db = openIndexDb(ws.index);
    try {
        const rows = db
            .prepare(
                `SELECT content FROM chunks WHERE doc_id = ? ORDER BY chunk_index ASC`,
            )
            .all(documentId) as { content: string }[];
        return rows.map((r) => r.content).join("\n\n");
    } finally {
        db.close();
    }
}

/** Remove local chunks (+ FTS) for a deleted file. Best-effort; never throws. */
export function localDeleteDocument(
    tenant: string,
    product: Product,
    documentId: string,
    env: NodeJS.ProcessEnv = process.env,
): void {
    try {
        const ws = ensureWorkspace(tenant, product, env);
        const db = openIndexDb(ws.index);
        try {
            const old = db
                .prepare(`SELECT rowid FROM chunks WHERE doc_id = ?`)
                .all(documentId) as { rowid: number }[];
            for (const row of old) {
                db.prepare(`DELETE FROM chunks_fts WHERE rowid = ?`).run(row.rowid);
            }
            db.prepare(`DELETE FROM chunks WHERE doc_id = ?`).run(documentId);
        } finally {
            db.close();
        }
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[files] local un-index failed:", err);
    }
}
