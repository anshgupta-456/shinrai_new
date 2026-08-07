/**
 * Knowledge Memory — related docs/meetings/factory/code/conversations/workspaces.
 * Assembled from reference registry + GBrain memory recall (via existing client).
 */

import type { Product } from "../product.ts";
import {
    getKnowledge,
    gbrainListMemory,
    gbrainRecall,
    listKnowledge,
    registerKnowledgeRef,
} from "./gbrainRuntime.ts";
import type { BrainMemory, KnowledgeItem } from "./types.ts";

export async function buildBrainMemory(
    tenant: string,
    product: Product,
    seedId: string | null,
    query?: string | null,
): Promise<BrainMemory> {
    const seed = seedId ? getKnowledge(seedId) : null;
    const all = listKnowledge({ limit: 300 });
    const related = seed ? findRelated(seed, all) : all.slice(0, 20);

    const related_documents = related.filter((k) => k.kind === "document").slice(0, 12);
    const related_meetings = related.filter((k) => k.kind === "meeting").slice(0, 12);
    const related_engineering_reports = related
        .filter((k) => k.kind === "factory_report")
        .slice(0, 12);
    const related_code = related.filter((k) => k.kind === "code").slice(0, 12);
    const related_conversations = related
        .filter((k) => k.kind === "conversation")
        .slice(0, 12);
    const related_workspaces = related
        .filter((k) => k.kind === "workspace")
        .slice(0, 12);

    // MemoryPort / GBrain semantic facts — references only (content text, no vectors)
    const facts = query
        ? await gbrainRecall(tenant, product, query, 8)
        : await gbrainListMemory(tenant, product, 20);
    for (const f of facts) {
        registerKnowledgeRef({
            kind: "document",
            title: f.content.slice(0, 80),
            folder: "documents",
            status: "indexed",
            document_id: null,
            source_ref: f.source_ref || f.fact_id,
            product,
            project_id: null,
            snippet: f.content.slice(0, 400),
            meta: { fact_id: f.fact_id, memory: true },
        });
    }

    return {
        seed_id: seedId,
        related_documents,
        related_meetings,
        related_engineering_reports,
        related_code,
        related_conversations,
        related_workspaces,
        workspace_context: {
            product,
            seed_title: seed?.title || null,
            seed_folder: seed?.folder || null,
            knowledge_count: all.length,
            memory_fact_count: facts.length,
            folders: summarizeFolders(all),
        },
    };
}

function findRelated(seed: KnowledgeItem, all: KnowledgeItem[]): KnowledgeItem[] {
    const tokens = tokenize(`${seed.title} ${seed.snippet} ${seed.project_id || ""}`);
    return all
        .filter((k) => k.knowledge_id !== seed.knowledge_id)
        .map((k) => ({
            k,
            score:
                tokenize(`${k.title} ${k.snippet}`).filter((t) => tokens.includes(t)).length +
                (k.project_id && k.project_id === seed.project_id ? 3 : 0) +
                (k.document_id && k.document_id === seed.document_id ? 5 : 0),
        }))
        .filter((x) => x.score > 0)
        .sort((a, b) => b.score - a.score)
        .map((x) => x.k);
}

function tokenize(s: string): string[] {
    return String(s || "")
        .toLowerCase()
        .split(/[^a-z0-9\u3040-\u30ff\u4e00-\u9faf]+/i)
        .filter((t) => t.length >= 2);
}

function summarizeFolders(all: KnowledgeItem[]): Record<string, number> {
    const out: Record<string, number> = {};
    for (const k of all) {
        out[k.folder] = (out[k.folder] || 0) + 1;
    }
    return out;
}
