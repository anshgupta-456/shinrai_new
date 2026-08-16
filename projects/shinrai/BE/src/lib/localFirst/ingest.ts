/**
 * localFirst/ingest.ts — local blob → product OCR → chunks → Spark embed → local vectors.
 * Skips GBrain write and Core server blobStore; Core files table may keep a pointer only.
 */
import fs from "node:fs";
import path from "node:path";
import { randomUUID } from "node:crypto";
import type { Product } from "../product.ts";
import { putBlob, contentHash } from "./blobStore.ts";
import { localExtract } from "./extract.ts";
import { localEmbed, SPARK_EMBED_DIM } from "./embed.ts";
import { openIndexDb, wakatiStub } from "./indexDb.ts";
import { ensureWorkspace, type WorkspacePaths } from "./workspace.ts";

export type LocalIngestResult = {
    doc_id: string;
    workspace_id: string;
    content_hash: string;
    blob_hash: string;
    chunks_indexed: number;
    vectors_dim: number;
    vectors_path: string;
    extract: { backend: string; stub: boolean; not_spark_ocr: true };
    embed: { backend: string; stub: boolean; dim: number };
    local_first: true;
    gbrain_written: false;
    server_blob_written: false;
};

export type LocalIngestOpts = {
    tenant: string;
    product: Product | string;
    bytes: Buffer;
    filename?: string;
    docId?: string;
    fetchImpl?: typeof fetch;
    forceStub?: boolean;
    env?: NodeJS.ProcessEnv;
};

/**
 * Run full local-first ingest for one document.
 * Permanent state lands only under SHINRAI_DATA_ROOT/workspaces/<id>/.
 */
export async function localIngest(opts: LocalIngestOpts): Promise<LocalIngestResult> {
    const env = opts.env || process.env;
    const ws = ensureWorkspace(opts.tenant, opts.product, env);
    const filename = opts.filename || "upload.bin";
    const docId =
        opts.docId || `file_${randomUUID().replace(/-/g, "").slice(0, 20)}`;

    const blob = putBlob(ws.blobs, opts.bytes);
    const cHash = contentHash(opts.bytes);

    const extracted = await localExtract(opts.bytes, {
        filename,
        fetchImpl: opts.fetchImpl,
        forceStub: opts.forceStub,
        env,
    });
    if (!extracted.not_spark_ocr) {
        throw new Error("product OCR must set not_spark_ocr");
    }

    let pagePlan = extracted.chunks.map((c, i) => ({
        page: c.page ?? i,
        text: c.text,
        char_start: c.char_start,
        char_end: c.char_end,
        bbox: extracted.regions?.[i]?.bbox || c.bbox || null,
    }));
    if (!pagePlan.length) {
        pagePlan = [
            {
                page: 0,
                text: extracted.markdown || "(empty)",
                char_start: 0,
                char_end: 0,
                bbox: null,
            },
        ];
    }

    const db = openIndexDb(ws.index);
    try {
        // Replace prior chunks for this doc_id (re-ingest).
        const old = db.prepare(`SELECT rowid FROM chunks WHERE doc_id = ?`).all(docId) as {
            rowid: number;
        }[];
        for (const row of old) {
            db.prepare(`DELETE FROM chunks_fts WHERE rowid = ?`).run(row.rowid);
        }
        db.prepare(`DELETE FROM chunks WHERE doc_id = ?`).run(docId);

        const insert = db.prepare(
            `INSERT INTO chunks(chunk_id, doc_id, doc_version, chunk_index, content,
              primary_content, wakati, char_start, char_end, page_start, page_end, bbox_json, embed_state)
             VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')`,
        );
        const ftsInsert = db.prepare(`INSERT INTO chunks_fts(rowid, wakati) VALUES (?, ?)`);

        const chunkIds: string[] = [];
        for (let i = 0; i < pagePlan.length; i += 1) {
            const p = pagePlan[i];
            const chunkId = `${docId}-p${p.page}`;
            const wakati = wakatiStub(p.text);
            const info = insert.run(
                chunkId,
                docId,
                p.page,
                p.text,
                p.text,
                wakati,
                p.char_start ?? null,
                p.char_end ?? null,
                p.page,
                p.page,
                p.bbox ? JSON.stringify(p.bbox) : null,
            );
            ftsInsert.run(Number(info.lastInsertRowid), wakati);
            chunkIds.push(chunkId);
        }

        const rows = db
            .prepare(`SELECT chunk_id, content FROM chunks WHERE doc_id = ? ORDER BY chunk_index`)
            .all(docId) as { chunk_id: string; content: string }[];

        const emb = await localEmbed(
            rows.map((r) => r.content),
            {
                fetchImpl: opts.fetchImpl,
                forceStub: opts.forceStub,
                env,
            },
        );
        if (emb.dim !== SPARK_EMBED_DIM && !emb.stub) {
            // Live path must be 1024; stubs always are.
            throw new Error(`embed dim mismatch: got ${emb.dim} expected ${SPARK_EMBED_DIM}`);
        }

        fs.mkdirSync(ws.vectors, { recursive: true, mode: 0o700 });
        const vectorsPath = path.join(ws.vectors, `vectors.f32.${emb.dim}.bin`);
        const metaPath = path.join(ws.vectors, "embed-meta.json");

        // Append-or-rewrite: for wedge simplicity, rewrite full workspace vector file
        // keyed by chunk order of ALL docs would be complex; store per-doc sidecar +
        // also a workspace-wide scan file rebuilt from all embedded chunks.
        const allRows = db
            .prepare(
                `SELECT chunk_id, content FROM chunks WHERE embed_state IN ('pending','embedded') ORDER BY rowid`,
            )
            .all() as { chunk_id: string; content: string }[];

        // Embed only this doc's vectors into a per-doc file; rebuild workspace dense from meta map.
        const docVecPath = path.join(ws.vectors, `doc.${docId}.f32.${emb.dim}.bin`);
        const buf = Buffer.alloc(rows.length * emb.dim * 4);
        for (let i = 0; i < emb.vectors.length; i += 1) {
            const v = emb.vectors[i];
            for (let d = 0; d < emb.dim; d += 1) {
                buf.writeFloatLE(v[d], (i * emb.dim + d) * 4);
            }
        }
        fs.writeFileSync(docVecPath, buf);

        // Rebuild workspace-wide vectors.f32 from all per-doc files present in meta.
        rebuildWorkspaceVectors(ws, emb.dim, db);

        fs.writeFileSync(
            metaPath,
            JSON.stringify(
                {
                    dim: emb.dim,
                    backend: emb.backend,
                    stub: emb.stub,
                    expected_dim: SPARK_EMBED_DIM,
                    last_doc_id: docId,
                    chunk_ids: allRows.map((r) => r.chunk_id),
                },
                null,
                2,
            ) + "\n",
        );

        db.prepare(`UPDATE chunks SET embed_state = 'embedded' WHERE doc_id = ?`).run(docId);

        return {
            doc_id: docId,
            workspace_id: ws.workspaceId,
            content_hash: cHash,
            blob_hash: blob.hash,
            chunks_indexed: rows.length,
            vectors_dim: emb.dim,
            vectors_path: vectorsPath,
            extract: {
                backend: extracted.backend,
                stub: extracted.stub,
                not_spark_ocr: true,
            },
            embed: {
                backend: emb.backend,
                stub: emb.stub,
                dim: emb.dim,
            },
            local_first: true,
            gbrain_written: false,
            server_blob_written: false,
        };
    } finally {
        db.close();
    }
}

function rebuildWorkspaceVectors(
    ws: WorkspacePaths,
    dim: number,
    db: ReturnType<typeof openIndexDb>,
): void {
    const rows = db
        .prepare(`SELECT chunk_id, doc_id, chunk_index FROM chunks ORDER BY rowid`)
        .all() as { chunk_id: string; doc_id: string; chunk_index: number }[];
    const parts: Buffer[] = [];
    const orderedIds: string[] = [];
    // Group by doc and load per-doc vector files
    const byDoc = new Map<string, { chunk_id: string; chunk_index: number }[]>();
    for (const r of rows) {
        const list = byDoc.get(r.doc_id) || [];
        list.push({ chunk_id: r.chunk_id, chunk_index: r.chunk_index });
        byDoc.set(r.doc_id, list);
    }
    for (const [docId, chunks] of byDoc) {
        chunks.sort((a, b) => a.chunk_index - b.chunk_index);
        const docPath = path.join(ws.vectors, `doc.${docId}.f32.${dim}.bin`);
        if (!fs.existsSync(docPath)) continue;
        const file = fs.readFileSync(docPath);
        const expected = chunks.length * dim * 4;
        if (file.length < expected) continue;
        for (let i = 0; i < chunks.length; i += 1) {
            parts.push(file.subarray(i * dim * 4, (i + 1) * dim * 4));
            orderedIds.push(chunks[i].chunk_id);
        }
    }
    const outPath = path.join(ws.vectors, `vectors.f32.${dim}.bin`);
    const orderPath = path.join(ws.vectors, "vector-order.json");
    fs.writeFileSync(outPath, parts.length ? Buffer.concat(parts) : Buffer.alloc(0));
    fs.writeFileSync(
        orderPath,
        JSON.stringify({ dim, chunk_ids: orderedIds }, null, 2) + "\n",
    );
}
