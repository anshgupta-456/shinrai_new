/**
 * GBrain runtime bridge — consume existing BE→GBrain / MemoryPort seams only.
 * Never owns embeddings, never dials Spark/SIL, never creates a second index.
 */

import { randomUUID } from "node:crypto";
import type { Product } from "../product.ts";
import {
    brainAvailable,
    listMemoryFacts,
    recall,
    search,
    type BrainResult,
    type ListedMemoryFact,
    type RecalledFact,
} from "../gbrainClient.ts";
import { groundInBrain, type BrainGrounding } from "../brainClient.ts";
import type {
    BrainCitation,
    KnowledgeCollection,
    KnowledgeFolder,
    KnowledgeItem,
    KnowledgeStatus,
} from "./types.ts";

/** In-process reference registry (presentation only — no vectors). */
const knowledge = new Map<string, KnowledgeItem>();
const collections = new Map<string, KnowledgeCollection>();

export function registerKnowledgeRef(
    input: Omit<KnowledgeItem, "knowledge_id" | "updated_at"> & {
        knowledge_id?: string;
        updated_at?: string;
    },
): KnowledgeItem {
    const id = input.knowledge_id || `kn_${randomUUID().slice(0, 10)}`;
    const item: KnowledgeItem = {
        knowledge_id: id,
        kind: input.kind,
        title: String(input.title || id).slice(0, 300),
        folder: input.folder,
        status: input.status,
        document_id: input.document_id,
        source_ref: input.source_ref,
        product: input.product,
        project_id: input.project_id,
        snippet: String(input.snippet || "").slice(0, 500),
        updated_at: input.updated_at || new Date().toISOString(),
        meta: input.meta,
    };
    knowledge.set(id, item);
    return item;
}

export function getKnowledge(id: string): KnowledgeItem | null {
    return knowledge.get(id) || null;
}

export function listKnowledge(opts: {
    folder?: KnowledgeFolder | "all";
    limit?: number;
} = {}): KnowledgeItem[] {
    const limit = opts.limit ?? 100;
    let items = [...knowledge.values()];
    if (opts.folder && opts.folder !== "all") {
        items = items.filter((k) => k.folder === opts.folder);
    }
    return items
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
        .slice(0, limit);
}

export function createCollection(input: {
    name: string;
    description?: string;
    knowledge_ids?: string[];
}): KnowledgeCollection {
    const c: KnowledgeCollection = {
        collection_id: `col_${randomUUID().slice(0, 8)}`,
        name: String(input.name || "collection").slice(0, 200),
        description: String(input.description || "").slice(0, 500),
        knowledge_ids: [...(input.knowledge_ids || [])].slice(0, 200),
        created_at: new Date().toISOString(),
    };
    collections.set(c.collection_id, c);
    return c;
}

export function listCollections(): KnowledgeCollection[] {
    return [...collections.values()];
}

export function knowledgeStatusSummary(): Record<KnowledgeStatus | "total", number> {
    const out: Record<string, number> = {
        indexed: 0,
        partial: 0,
        missing: 0,
        unknown: 0,
        total: 0,
    };
    for (const k of knowledge.values()) {
        out[k.status] = (out[k.status] || 0) + 1;
        out.total += 1;
    }
    return out as Record<KnowledgeStatus | "total", number>;
}

/** Upsert reference from a GBrain hit (no embedding copy). */
export function upsertFromBrainResult(
    row: BrainResult,
    product: Product,
): KnowledgeItem {
    const existing = [...knowledge.values()].find(
        (k) => k.document_id === row.document_id && k.kind === "document",
    );
    if (existing) {
        existing.snippet = row.content.slice(0, 500);
        existing.title = row.title || existing.title;
        existing.status = "indexed";
        existing.updated_at = new Date().toISOString();
        knowledge.set(existing.knowledge_id, existing);
        return existing;
    }
    return registerKnowledgeRef({
        kind: "document",
        title: row.title || row.document_id,
        folder: "documents",
        status: "indexed",
        document_id: row.document_id,
        source_ref: row.chunk_id,
        product,
        project_id: null,
        snippet: row.content.slice(0, 500),
        meta: {
            chunk_index: row.chunk_index,
            page_start: row.page_start,
            page_end: row.page_end,
            score: row.score,
            // intentionally omit bbox vectors / embeddings
        },
    });
}

export async function gbrainSearch(
    tenant: string,
    product: Product,
    query: string,
    topK = 8,
): Promise<BrainResult[]> {
    if (!brainAvailable(product)) return [];
    return search(tenant, product, query, {
        topK,
        timeoutMs: 8000,
        validate: "lenient",
        warnTag: "brain-intel",
    });
}

export async function gbrainGround(
    tenant: string,
    product: Product,
    query: string,
): Promise<BrainGrounding | null> {
    if (!brainAvailable(product)) return null;
    return groundInBrain(tenant, product, query);
}

export async function gbrainListMemory(
    tenant: string,
    product: Product,
    limit = 50,
): Promise<ListedMemoryFact[]> {
    if (!brainAvailable(product)) return [];
    const facts = await listMemoryFacts(tenant, product, limit);
    return facts || [];
}

export async function gbrainRecall(
    tenant: string,
    product: Product,
    query: string,
    k = 5,
): Promise<RecalledFact[]> {
    if (!brainAvailable(product)) return [];
    const facts = await recall(tenant, product, query, k);
    return facts || [];
}

export function citationsFromGrounding(g: BrainGrounding | null): BrainCitation[] {
    if (!g) return [];
    return g.citations.map((c) => ({
        ref: c.ref,
        document_id: c.document_id,
        title: c.title,
        chunk_id: c.chunk_id,
        chunk_index: c.chunk_index,
        page_start: c.page_start,
        page_end: c.page_end,
        quote: String(c.quote || "").slice(0, 800),
        evidence_type: String(c.evidence_type || "chunk"),
    }));
}

export function isGbrainAvailable(product?: Product): boolean {
    return brainAvailable(product);
}

export function _resetBrainRuntimeForTests(): void {
    knowledge.clear();
    collections.clear();
}
