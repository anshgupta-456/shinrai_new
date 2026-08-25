/**
 * knowledgeGate.ts — ingested exam sources stay out of retrieval until a
 * teacher approves them (P10·C3 / E6). Not a mint kind: a flag on the file.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Absent `knowledge_status` is treated as approved so pre-gate rows stay
 * searchable. Corporate is never gated. Vectors may already exist in GBrain;
 * grounding withholds the hits until the flag flips.
 */
import type { Product } from "./product.ts";

export type KnowledgeStatus = "pending" | "approved";

const GATED_KIND = "exam_source";

export function needsKnowledgeApproval(product: Product, kind: string): boolean {
    return product === "education" && kind === GATED_KIND;
}

export function knowledgeIngestMeta(
    product: Product,
    kind: string,
): { knowledge_status: "pending" } | Record<string, never> {
    return needsKnowledgeApproval(product, kind) ? { knowledge_status: "pending" } : {};
}

export function knowledgeStatusOf(metaRaw: string | undefined): KnowledgeStatus {
    try {
        const meta = JSON.parse(metaRaw || "{}") as { knowledge_status?: unknown };
        return meta.knowledge_status === "pending" ? "pending" : "approved";
    } catch {
        return "approved";
    }
}

export function pendingKnowledgeIds(
    files: readonly { file_id: string; meta?: string }[],
): Set<string> {
    const ids = new Set<string>();
    for (const f of files) {
        if (knowledgeStatusOf(f.meta) === "pending") ids.add(f.file_id);
    }
    return ids;
}

export function withholdPendingHits<T extends { document_id: string }>(
    hits: readonly T[],
    pendingIds: ReadonlySet<string>,
): T[] {
    if (pendingIds.size === 0) return [...hits];
    return hits.filter((h) => !pendingIds.has(h.document_id));
}

/** Keep an already-approved flag across ingest status rewrites. */
export function mergeKnowledgeMeta(
    product: Product,
    kind: string,
    previousMetaRaw: string | undefined,
    next: Record<string, unknown>,
): Record<string, unknown> {
    const prev = knowledgeStatusOf(previousMetaRaw);
    if (prev === "approved" && !needsKnowledgeApproval(product, kind)) {
        return next;
    }
    if (prev === "approved") {
        return { ...next, knowledge_status: "approved" };
    }
    return { ...knowledgeIngestMeta(product, kind), ...next };
}
