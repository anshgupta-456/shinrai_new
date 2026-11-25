/**
 * projects/brainMatch.ts — what the Brain says about a project: which documents match its words, and how well.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Two questions, both one GBrain search each (no model calls): "how well does each of THESE documents match the
 * project" (scored inside a set, GBrain `document_ids`, 200 per call) and "which documents in the whole namespace match
 * it" (Find everything). Fail-soft: the Brain away → empty answers, and the sorter simply has no Brain signal this time.
 */
import { search } from "../gbrainClient.ts";
import type { Product } from "../product.ts";

/** GBrain's /search accepts at most this many document ids (shinrai_gbrain MAX_SEARCH_DOC_IDS). */
export const DOC_IDS_PER_CALL = 200;
/** GBrain's top_k ceiling. */
const TOP_K = 50;
const TIMEOUT_MS = 30_000;

export type BrainPort = {
    scoreDocs(query: string, docIds: string[]): Promise<Map<string, number>>;
    findDocs(query: string, topK?: number): Promise<Map<string, number>>;
};

/** The words a project is searched with: its name, keywords and the start of its description. */
export function projectQuery(p: { name: string; keywords: string[]; description: string }): string {
    return [p.name, p.keywords.join(", "), p.description.slice(0, 300)].filter((s) => s.trim()).join(". ").slice(0, 500);
}

function bestPerDoc(rows: { document_id: string; score: number }[], into = new Map<string, number>()): Map<string, number> {
    for (const r of rows) {
        if (typeof r.score !== "number" || !Number.isFinite(r.score)) continue;
        const cur = into.get(r.document_id);
        if (cur === undefined || r.score > cur) into.set(r.document_id, r.score);
    }
    return into;
}

export function gbrainPort(tenant: string, product: Product): BrainPort {
    return {
        async scoreDocs(query, docIds) {
            const out = new Map<string, number>();
            const ids = [...new Set(docIds)];
            for (let i = 0; i < ids.length; i += DOC_IDS_PER_CALL) {
                const batch = ids.slice(i, i + DOC_IDS_PER_CALL);
                const rows = await search(tenant, product, query, { topK: TOP_K, timeoutMs: TIMEOUT_MS, documentIds: batch });
                bestPerDoc(rows, out);
            }
            return out;
        },
        async findDocs(query, topK = 40) {
            const rows = await search(tenant, product, query, { topK: Math.min(Math.max(topK, 1), TOP_K), timeoutMs: TIMEOUT_MS });
            return bestPerDoc(rows);
        },
    };
}
