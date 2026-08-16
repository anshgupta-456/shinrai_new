/**
 * Knowledge Graph View — read-only relationship visualization from references.
 * Never mutates GBrain; never stores embeddings.
 */

import { getKnowledge, listKnowledge } from "./gbrainRuntime.ts";
import type {
    BrainCitation,
    BrainGraph,
    BrainGraphNodeKind,
    BrainRelation,
    KnowledgeItem,
} from "./types.ts";

export function buildKnowledgeGraph(opts: {
    seed_id?: string | null;
    citations?: BrainCitation[];
    limit?: number;
} = {}): BrainGraph {
    const limit = opts.limit ?? 80;
    const all = listKnowledge({ limit: 300 });
    const seed = opts.seed_id ? getKnowledge(opts.seed_id) : null;
    const focus = seed ? [seed, ...relatedByTokens(seed, all)].slice(0, 40) : all.slice(0, 40);

    const nodes: Array<{ id: string; kind: BrainGraphNodeKind; title: string }> = focus.map(
        (k) => ({
            id: k.knowledge_id,
            kind: k.kind,
            title: k.title,
        }),
    );

    // Workspace / project aggregate nodes
    const products = [...new Set(focus.map((k) => k.product).filter(Boolean))] as string[];
    for (const p of products) {
        nodes.push({ id: `ws:${p}`, kind: "workspace", title: `workspace:${p}` });
    }
    const projects = [...new Set(focus.map((k) => k.project_id).filter(Boolean))] as string[];
    for (const p of projects) {
        nodes.push({ id: `proj:${p}`, kind: "project", title: `project:${p}` });
    }

    const edges: BrainRelation[] = [];
    for (const k of focus) {
        if (k.product) {
            edges.push({
                from_id: k.knowledge_id,
                to_id: `ws:${k.product}`,
                relation: "in_workspace",
                label: "workspace",
            });
        }
        if (k.project_id) {
            edges.push({
                from_id: k.knowledge_id,
                to_id: `proj:${k.project_id}`,
                relation: "same_project",
                label: "project",
            });
        }
        for (const other of focus) {
            if (other.knowledge_id === k.knowledge_id) continue;
            const rel = relate(k, other);
            if (rel) edges.push(rel);
        }
    }

    for (const c of opts.citations || []) {
        const doc = focus.find((k) => k.document_id === c.document_id);
        if (!doc) continue;
        const citeId = `cite:${c.chunk_id || c.ref}`;
        nodes.push({
            id: citeId,
            kind: "citation",
            title: `[${c.ref}] ${c.title}`.slice(0, 120),
        });
        edges.push({
            from_id: citeId,
            to_id: doc.knowledge_id,
            relation: "cites",
            label: `ref ${c.ref}`,
        });
    }

    // Dedup edges
    const seen = new Set<string>();
    const uniqEdges: BrainRelation[] = [];
    for (const e of edges) {
        const key = `${e.from_id}->${e.to_id}:${e.relation}`;
        if (seen.has(key)) continue;
        seen.add(key);
        uniqEdges.push(e);
        if (uniqEdges.length >= limit) break;
    }

    const nodeSeen = new Set<string>();
    const uniqNodes = [];
    for (const n of nodes) {
        if (nodeSeen.has(n.id)) continue;
        nodeSeen.add(n.id);
        uniqNodes.push(n);
        if (uniqNodes.length >= limit) break;
    }

    return { nodes: uniqNodes, edges: uniqEdges };
}

function relate(a: KnowledgeItem, b: KnowledgeItem): BrainRelation | null {
    if (a.document_id && a.document_id === b.document_id) {
        return {
            from_id: a.knowledge_id,
            to_id: b.knowledge_id,
            relation: "related_doc",
            label: "same document",
        };
    }
    if (a.kind === "meeting" && b.kind === "meeting" && a.source_ref === b.source_ref) {
        return {
            from_id: a.knowledge_id,
            to_id: b.knowledge_id,
            relation: "related_meeting",
            label: "meeting",
        };
    }
    if (a.kind === "factory_report" && b.kind === "factory_report" && a.project_id && a.project_id === b.project_id) {
        return {
            from_id: a.knowledge_id,
            to_id: b.knowledge_id,
            relation: "related_factory",
            label: "factory case",
        };
    }
    if (a.kind === "code" && b.kind === "code") {
        return {
            from_id: a.knowledge_id,
            to_id: b.knowledge_id,
            relation: "related_code",
            label: "code",
        };
    }
    if (a.kind === "conversation" && b.kind === "conversation") {
        return {
            from_id: a.knowledge_id,
            to_id: b.knowledge_id,
            relation: "related_conversation",
            label: "conversation",
        };
    }
    const ta = tokenize(`${a.title} ${a.snippet}`);
    const tb = tokenize(`${b.title} ${b.snippet}`);
    const overlap = ta.filter((t) => tb.includes(t)).length;
    if (overlap >= 2) {
        return {
            from_id: a.knowledge_id,
            to_id: b.knowledge_id,
            relation: "related_doc",
            label: "lexical",
        };
    }
    return null;
}

function relatedByTokens(seed: KnowledgeItem, all: KnowledgeItem[]): KnowledgeItem[] {
    const tokens = tokenize(`${seed.title} ${seed.snippet}`);
    return all
        .filter((k) => k.knowledge_id !== seed.knowledge_id)
        .map((k) => ({
            k,
            score: tokenize(`${k.title} ${k.snippet}`).filter((t) => tokens.includes(t)).length,
        }))
        .filter((x) => x.score > 0)
        .sort((a, b) => b.score - a.score)
        .map((x) => x.k)
        .slice(0, 30);
}

function tokenize(s: string): string[] {
    return String(s || "")
        .toLowerCase()
        .split(/[^a-z0-9\u3040-\u30ff\u4e00-\u9faf]+/i)
        .filter((t) => t.length >= 2);
}
