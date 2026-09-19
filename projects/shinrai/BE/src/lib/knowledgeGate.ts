/**
 * knowledgeGate.ts — exam sources index into Brain on ingest (no Brain-page click).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Teachers seal exam_publish on the Exams tab. Brain indexing is automatic so
 * the Brain menu can later be hidden without blocking exam authoring.
 * Leftover `knowledge_status=pending` rows are treated as approved.
 */
import type { Product } from "./product.ts";

export type KnowledgeStatus = "pending" | "approved";

export function needsKnowledgeApproval(_product: Product, _kind: string): boolean {
    return false;
}

/** Stamp approved so ingest never leaves a Brain-gate flag on exam sources. */
export function knowledgeIngestMeta(
    product: Product,
    kind: string,
): { knowledge_status: "approved" } | Record<string, never> {
    if (product === "education" && kind === "exam_source") {
        return { knowledge_status: "approved" };
    }
    return {};
}

/** Leftover pending flags are searchable — the Brain click is gone. */
export function knowledgeStatusOf(_metaRaw: string | undefined): KnowledgeStatus {
    return "approved";
}

export function pendingKnowledgeIds(
    _files: readonly { file_id: string; meta?: string }[],
): Set<string> {
    return new Set();
}

export function withholdPendingHits<T extends { document_id: string }>(
    hits: readonly T[],
    pendingIds: ReadonlySet<string>,
): T[] {
    if (pendingIds.size === 0) return [...hits];
    return hits.filter((h) => !pendingIds.has(h.document_id));
}

/** Rewrite a leftover pending flag so disk matches retrieval. */
export function stampExamSourceKnowledgeApproved(metaRaw: string | undefined): string {
    let meta: Record<string, unknown> = {};
    try {
        const p = JSON.parse(metaRaw || "{}") as unknown;
        if (p && typeof p === "object" && !Array.isArray(p)) meta = p as Record<string, unknown>;
    } catch {
        meta = {};
    }
    if (meta.knowledge_status === "approved") return JSON.stringify(meta);
    return JSON.stringify({ ...meta, knowledge_status: "approved" });
}

/** Keep Brain-auto-approved across ingest status rewrites. */
export function mergeKnowledgeMeta(
    product: Product,
    kind: string,
    previousMetaRaw: string | undefined,
    next: Record<string, unknown>,
): Record<string, unknown> {
    const stamped = knowledgeIngestMeta(product, kind);
    if (previousMetaRaw) {
        try {
            const prev = JSON.parse(previousMetaRaw) as { knowledge_status?: unknown };
            if (prev.knowledge_status === "pending") {
                return { ...next, ...stamped, knowledge_status: "approved" };
            }
        } catch {
            /* ignore */
        }
    }
    return { ...next, ...stamped };
}
