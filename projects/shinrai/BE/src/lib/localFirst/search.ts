/**
 * localFirst/search.ts — local FTS5 BM25 + dense float32 scan (dim=1024).
 * Prefer TS reimplementation over packaging desktop ESM into Core Docker.
 */
import fs from "node:fs";
import path from "node:path";
import type { Product } from "../product.ts";
import { localEmbed, SPARK_EMBED_DIM } from "./embed.ts";
import { openIndexDb, wakatiStub } from "./indexDb.ts";
import { ensureWorkspace } from "./workspace.ts";

const RRF_K = 60;
const W_DENSE = 0.7;
const W_BM25 = 0.3;

function rrfFuse(
    dense: { id: string; rank: number }[],
    bm25: { id: string; rank: number }[],
): { id: string; score: number }[] {
    const scores = new Map<string, number>();
    for (const hit of dense) {
        scores.set(hit.id, (scores.get(hit.id) || 0) + W_DENSE * (1 / (RRF_K + hit.rank + 1)));
    }
    for (const hit of bm25) {
        scores.set(hit.id, (scores.get(hit.id) || 0) + W_BM25 * (1 / (RRF_K + hit.rank + 1)));
    }
    return [...scores.entries()]
        .map(([id, score]) => ({ id, score }))
        .sort((a, b) => b.score - a.score);
}

function f32Dot(a: Float32Array, b: Float32Array): number {
    let s = 0;
    for (let i = 0; i < a.length; i += 1) s += a[i] * b[i];
    return s;
}

export type LocalSearchHit = {
    chunk_id: string;
    document_id: string;
    content: string;
    score: number;
    chunk_index?: number;
    page_start?: number | null;
    page_end?: number | null;
    bbox?: unknown;
    evidence_type: "chunk";
};

export type LocalSearchResult = {
    results: LocalSearchHit[];
    local_first: true;
    embed_backend: string;
    vectors_dim: number;
    abstained: boolean;
};

/**
 * Search local workspace index for (tenant, product).
 * Uses Spark embed for the query vector when SHINRAI_SPARK_URL is set; else stub.
 */
export async function localSearch(
    tenant: string,
    product: Product | string,
    query: string,
    opts: {
        topK?: number;
        fetchImpl?: typeof fetch;
        forceStub?: boolean;
        env?: NodeJS.ProcessEnv;
    } = {},
): Promise<LocalSearchResult> {
    const env = opts.env || process.env;
    const topK = opts.topK ?? 8;
    const ws = ensureWorkspace(tenant, product, env);
    const db = openIndexDb(ws.index);
    try {
        const wakatiQ = wakatiStub(query);
        const qTerms = wakatiQ
            .split(/\s+/)
            .filter(Boolean)
            .map((t) => `"${t.replace(/"/g, "")}"`)
            .join(" ");

        type Row = {
            rowid: number;
            chunk_id: string;
            doc_id: string;
            content: string;
            chunk_index: number;
            page_start: number | null;
            page_end: number | null;
            bbox_json: string | null;
            score?: number;
        };

        let bm25Hits: { id: string; rank: number; row: Row }[] = [];
        if (qTerms) {
            try {
                const rows = db
                    .prepare(
                        `SELECT c.rowid AS rowid, c.chunk_id AS chunk_id, c.doc_id AS doc_id,
                            c.content AS content, c.chunk_index AS chunk_index,
                            c.page_start AS page_start, c.page_end AS page_end,
                            c.bbox_json AS bbox_json, bm25(chunks_fts) AS score
                     FROM chunks_fts
                     JOIN chunks c ON c.rowid = chunks_fts.rowid
                     WHERE chunks_fts MATCH ?
                     ORDER BY score
                     LIMIT ?`,
                    )
                    .all(qTerms, Math.max(topK * 5, 40)) as Row[];
                bm25Hits = rows.map((r, i) => ({ id: r.chunk_id, rank: i, row: r }));
            } catch {
                // FTS syntax edge — fall through to LIKE
                const like = db
                    .prepare(
                        `SELECT rowid, chunk_id, doc_id, content, chunk_index, page_start, page_end, bbox_json
                     FROM chunks WHERE content LIKE ? LIMIT ?`,
                    )
                    .all(`%${query.trim().slice(0, 80)}%`, Math.max(topK * 5, 40)) as Row[];
                bm25Hits = like.map((r, i) => ({ id: r.chunk_id, rank: i, row: r }));
            }
        }

        const orderPath = path.join(ws.vectors, "vector-order.json");
        const dim = SPARK_EMBED_DIM;
        const vecPath = path.join(ws.vectors, `vectors.f32.${dim}.bin`);
        let denseHits: { id: string; rank: number; row: Row }[] = [];
        let embedBackend = "none";

        if (fs.existsSync(vecPath) && fs.existsSync(orderPath)) {
            const order = JSON.parse(fs.readFileSync(orderPath, "utf8")) as {
                dim?: number;
                chunk_ids?: string[];
            };
            const chunkIds = Array.isArray(order.chunk_ids) ? order.chunk_ids : [];
            const file = fs.readFileSync(vecPath);
            const rowCount = Math.floor(file.length / (dim * 4));
            if (rowCount > 0 && chunkIds.length >= rowCount) {
                const emb = await localEmbed([wakatiQ || query], {
                    fetchImpl: opts.fetchImpl,
                    forceStub: opts.forceStub,
                    env,
                });
                embedBackend = emb.backend;
                const qv = emb.vectors[0];
                const scored: { id: string; score: number; idx: number }[] = [];
                for (let i = 0; i < rowCount; i += 1) {
                    const vec = new Float32Array(dim);
                    for (let d = 0; d < dim; d += 1) {
                        vec[d] = file.readFloatLE((i * dim + d) * 4);
                    }
                    scored.push({ id: chunkIds[i], score: f32Dot(qv, vec), idx: i });
                }
                scored.sort((a, b) => b.score - a.score);
                const top = scored.slice(0, Math.max(topK * 5, 40));
                const get = db.prepare(
                    `SELECT rowid, chunk_id, doc_id, content, chunk_index, page_start, page_end, bbox_json
                     FROM chunks WHERE chunk_id = ?`,
                );
                denseHits = top
                    .map((s, rank) => {
                        const row = get.get(s.id) as Row | undefined;
                        if (!row) return null;
                        return { id: s.id, rank, row };
                    })
                    .filter(Boolean) as { id: string; rank: number; row: Row }[];
            }
        }

        const fused = rrfFuse(
            denseHits.map((h) => ({ id: h.id, rank: h.rank })),
            bm25Hits.map((h) => ({ id: h.id, rank: h.rank })),
        ).slice(0, topK);

        const byId = new Map<string, Row>();
        for (const h of [...bm25Hits, ...denseHits]) byId.set(h.id, h.row);

        const results: LocalSearchHit[] = fused
            .map((f) => {
                const row = byId.get(f.id);
                if (!row) return null;
                let bbox: unknown = null;
                if (row.bbox_json) {
                    try {
                        bbox = JSON.parse(row.bbox_json);
                    } catch {
                        bbox = null;
                    }
                }
                return {
                    chunk_id: row.chunk_id,
                    document_id: row.doc_id,
                    content: row.content,
                    score: f.score,
                    chunk_index: row.chunk_index,
                    page_start: row.page_start,
                    page_end: row.page_end,
                    bbox,
                    evidence_type: "chunk" as const,
                };
            })
            .filter(Boolean) as LocalSearchHit[];

        return {
            results,
            local_first: true,
            embed_backend: embedBackend,
            vectors_dim: dim,
            abstained: results.length === 0,
        };
    } finally {
        db.close();
    }
}
