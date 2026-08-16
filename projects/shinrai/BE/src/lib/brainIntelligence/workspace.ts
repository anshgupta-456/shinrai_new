/**
 * Knowledge Workspace — collections, browser, folders, status, cross-project nav.
 */

import type { Product } from "../product.ts";
import {
    createCollection,
    getKnowledge,
    knowledgeStatusSummary,
    listCollections,
    listKnowledge,
    registerKnowledgeRef,
} from "./gbrainRuntime.ts";
import type {
    KnowledgeCollection,
    KnowledgeFolder,
    KnowledgeItem,
} from "./types.ts";

export type KnowledgeWorkspaceView = {
    folders: Array<{ folder: KnowledgeFolder; count: number }>;
    items: KnowledgeItem[];
    collections: KnowledgeCollection[];
    status: ReturnType<typeof knowledgeStatusSummary>;
    products: string[];
};

export function listKnowledgeWorkspace(
    _tenant: string,
    product: Product,
    opts: { folder?: KnowledgeFolder | "all"; limit?: number } = {},
): KnowledgeWorkspaceView {
    const items = listKnowledge({ folder: opts.folder, limit: opts.limit ?? 100 });
    const folders: KnowledgeFolder[] = [
        "documents",
        "meetings",
        "factory",
        "conversations",
        "code",
        "workspace",
        "inbox",
        "recent",
    ];
    const folderCounts = folders.map((folder) => ({
        folder,
        count: listKnowledge({ folder, limit: 1000 }).length,
    }));
    const products = [
        ...new Set(items.map((i) => i.product).filter(Boolean) as string[]),
    ];
    if (!products.includes(product)) products.unshift(product);

    return {
        folders: folderCounts,
        items,
        collections: listCollections(),
        status: knowledgeStatusSummary(),
        products,
    };
}

export function getKnowledgeDetail(knowledgeId: string): KnowledgeItem | null {
    return getKnowledge(knowledgeId);
}

export function ensureSeedWorkspaceRefs(product: Product): void {
    if (listKnowledge({ limit: 1 }).length > 0) return;
    registerKnowledgeRef({
        kind: "workspace",
        title: `${product} knowledge workspace`,
        folder: "workspace",
        status: "partial",
        document_id: null,
        source_ref: `workspace:${product}`,
        product,
        project_id: null,
        snippet: "Brain Intelligence reference workspace (no embeddings stored here).",
    });
}

export function addKnowledgeCollection(
    name: string,
    description?: string,
    knowledgeIds?: string[],
): KnowledgeCollection {
    return createCollection({ name, description, knowledge_ids: knowledgeIds });
}
