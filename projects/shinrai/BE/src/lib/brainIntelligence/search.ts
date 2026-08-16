/**
 * Knowledge Search — federated over GBrain + optional MI/FI/Dev facades.
 * Retrieval always goes through existing GBrain client (or product search APIs).
 * Never embeds here; never exposes vectors.
 */

import type { Product } from "../product.ts";
import { isMeetingIntelligenceEnabled } from "../meetingIntelligence/flag.ts";
import { isFactoryIntelligenceEnabled } from "../factoryIntelligence/flag.ts";
import { isDevIntelligenceEnabled } from "../devIntelligence/flag.ts";
import {
    gbrainGround,
    gbrainSearch,
    listKnowledge,
    registerKnowledgeRef,
    upsertFromBrainResult,
    citationsFromGrounding,
} from "./gbrainRuntime.ts";
import type { BrainCitation, BrainSearchHit, KnowledgeItem } from "./types.ts";
import { isLocalFirst, openLocalChatStore } from "../localFirst/index.ts";

export async function searchBrainIntelligence(
    tenant: string,
    product: Product,
    query: string,
    opts: { limit?: number; knowledge_id?: string | null } = {},
): Promise<{
    hits: BrainSearchHit[];
    citations: BrainCitation[];
}> {
    const q = String(query || "").trim();
    const limit = opts.limit ?? 40;
    if (!q) return { hits: [], citations: [] };

    const hits: BrainSearchHit[] = [];
    const lower = q.toLowerCase();

    // 1) GBrain / local-first retrieval (THE owner of embeddings)
    const rows = await gbrainSearch(tenant, product, q, Math.min(limit, 12));
    for (const row of rows) {
        const kn = upsertFromBrainResult(row, product);
        hits.push({
            kind: "document",
            score: Number(row.score) || 1,
            snippet: row.content.slice(0, 240),
            knowledge_id: kn.knowledge_id,
            document_id: row.document_id,
            product,
            meta: {
                chunk_id: row.chunk_id,
                page_start: row.page_start,
                page_end: row.page_end,
                title: row.title,
            },
        });
        hits.push({
            kind: "citation",
            score: (Number(row.score) || 1) + 0.1,
            snippet: row.content.slice(0, 180),
            knowledge_id: kn.knowledge_id,
            document_id: row.document_id,
            product,
            meta: { chunk_id: row.chunk_id, evidence_type: row.evidence_type },
        });
        hits.push({
            kind: "artifact",
            score: Number(row.score) || 1,
            snippet: `${row.title} · p.${row.page_start}`,
            knowledge_id: kn.knowledge_id,
            document_id: row.document_id,
            product,
        });
    }

    const grounding = await gbrainGround(tenant, product, q);
    const citations = citationsFromGrounding(grounding);

    // 2) Reference registry lexical (presentation index only)
    for (const kn of listKnowledge({ limit: 200 })) {
        if (opts.knowledge_id && kn.knowledge_id !== opts.knowledge_id) continue;
        const hay = `${kn.title} ${kn.snippet} ${kn.document_id || ""}`.toLowerCase();
        if (!hay.includes(lower)) continue;
        hits.push({
            kind: mapKind(kn),
            score: 2,
            snippet: kn.snippet.slice(0, 200),
            knowledge_id: kn.knowledge_id,
            document_id: kn.document_id,
            product: kn.product,
        });
    }

    // 3) Conversation search (local-first chat catalogue — not a new vector DB)
    if (isLocalFirst()) {
        try {
            const store = openLocalChatStore(tenant, product);
            for (const c of store.searchChats(q, Math.min(limit, 8))) {
                const kn = registerKnowledgeRef({
                    kind: "conversation",
                    title: c.title || c.chat_id,
                    folder: "conversations",
                    status: "indexed",
                    document_id: null,
                    source_ref: `chat:${c.chat_id}`,
                    product,
                    project_id: null,
                    snippet: c.snippet || "",
                    meta: { chat_id: c.chat_id },
                });
                hits.push({
                    kind: "conversation",
                    score: 3,
                    snippet: (c.snippet || c.title || "").slice(0, 200),
                    knowledge_id: kn.knowledge_id,
                    document_id: null,
                    product,
                    meta: { chat_id: c.chat_id },
                });
            }
        } catch {
            /* fail-soft */
        }
    }

    // 4) Meeting search — consume Meeting Intelligence when enabled
    if (isMeetingIntelligenceEnabled()) {
        try {
            const { searchMeetingsIntelligence } = await import(
                "../meetingIntelligence/search.ts"
            );
            for (const h of searchMeetingsIntelligence(tenant, product, q, { limit: 8 })) {
                const kn = registerKnowledgeRef({
                    kind: "meeting",
                    title: h.snippet.slice(0, 120),
                    folder: "meetings",
                    status: "indexed",
                    document_id: null,
                    source_ref: `meeting:${h.meeting_id}`,
                    product,
                    project_id: null,
                    snippet: h.snippet,
                    meta: { meeting_id: h.meeting_id, hit_kind: h.kind },
                });
                hits.push({
                    kind: "meeting",
                    score: h.score,
                    snippet: h.snippet.slice(0, 200),
                    knowledge_id: kn.knowledge_id,
                    document_id: null,
                    product,
                    meta: { meeting_id: h.meeting_id },
                });
            }
        } catch {
            /* fail-soft */
        }
    }

    // 5) Factory report search — consume Factory Intelligence when enabled
    if (isFactoryIntelligenceEnabled()) {
        try {
            const { searchFactoryIntelligence } = await import(
                "../factoryIntelligence/search.ts"
            );
            for (const h of searchFactoryIntelligence(tenant, product, q, { limit: 8 })) {
                const kn = registerKnowledgeRef({
                    kind: "factory_report",
                    title: h.snippet.slice(0, 120),
                    folder: "factory",
                    status: "indexed",
                    document_id: null,
                    source_ref: `factory:${h.case_id || h.job_id || "hit"}`,
                    product: "factory",
                    project_id: h.case_id,
                    snippet: h.snippet,
                    meta: { case_id: h.case_id, job_id: h.job_id, hit_kind: h.kind },
                });
                hits.push({
                    kind: "factory_report",
                    score: h.score,
                    snippet: h.snippet.slice(0, 200),
                    knowledge_id: kn.knowledge_id,
                    document_id: null,
                    product: "factory",
                    meta: { case_id: h.case_id, job_id: h.job_id },
                });
            }
        } catch {
            /* fail-soft */
        }
    }

    // 6) Developer catalogue lexical (intent metadata only — never executes)
    if (isDevIntelligenceEnabled()) {
        try {
            const { listIntents } = await import("../devIntelligence/intentRegistry.ts");
            for (const intent of listIntents()) {
                const hay =
                    `${intent.intent_id} ${intent.display_name || ""} ${intent.description || ""}`.toLowerCase();
                if (!hay.includes(lower) && !/\b(dev|code|intent)\b/i.test(q)) continue;
                hits.push({
                    kind: "developer",
                    score: 2,
                    snippet: `${intent.display_name || intent.intent_id}: ${intent.description || ""}`.slice(
                        0,
                        200,
                    ),
                    knowledge_id: null,
                    document_id: null,
                    product,
                    meta: { intent_id: intent.intent_id },
                });
            }
        } catch {
            /* fail-soft */
        }
    }

    const seen = new Set<string>();
    const uniq: BrainSearchHit[] = [];
    for (const h of hits.sort((a, b) => b.score - a.score)) {
        const k = `${h.kind}:${h.document_id}:${h.knowledge_id}:${h.snippet.slice(0, 40)}`;
        if (seen.has(k)) continue;
        seen.add(k);
        uniq.push(h);
        if (uniq.length >= limit) break;
    }
    return { hits: uniq, citations };
}

function mapKind(kn: KnowledgeItem): BrainSearchHit["kind"] {
    if (kn.kind === "meeting") return "meeting";
    if (kn.kind === "factory_report") return "factory_report";
    if (kn.kind === "conversation") return "conversation";
    if (kn.kind === "code") return "developer";
    if (kn.kind === "citation") return "citation";
    if (kn.kind === "artifact") return "artifact";
    if (kn.kind === "workspace") return "project";
    return "document";
}
