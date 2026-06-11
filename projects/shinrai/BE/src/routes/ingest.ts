/**
 * routes/ingest.ts — FE-facing document ingest (upload → sidecar parse →
 * Node-owned brain indexing — the sidecar NEVER writes the brain).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Contract: POST /agent/ingest?filename=<name>  body = RAW file bytes.
 * The BE constructs the multipart to the sidecar itself, binding tenant/product
 * from the VERIFIED principal (never the request body — files.ts doctrine),
 * then indexes the returned chunks into GBrain under the same ns and registers
 * the file metadata row. Response: { file, chunks_indexed }.
 */
import { randomUUID } from "node:crypto";
import { raw, Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getDb } from "../db/shinraiDb.ts";
import { extOf, putBlob } from "../lib/blobStore.ts";

const MAX_UPLOAD_BYTES = 25 * 1024 * 1024;
const SIDECAR_TIMEOUT_MS = 300_000;
const BRAIN_TIMEOUT_MS = 120_000;
const MAX_INDEX_CHUNKS = 400;

function sidecarUrl(): string {
    return (process.env.SHINRAI_INGEST_URL || "http://127.0.0.1:8209").replace(/\/+$/, "");
}

export function ingestRouter(): Router {
    const router = Router();

    router.post(
        "/ingest",
        requireAuth,
        raw({ type: () => true, limit: MAX_UPLOAD_BYTES }),
        async (req, res) => {
            const product = productOf(req, res);
            if (product === null) return;
            res.setHeader("Cache-Control", "no-store");
            const tenant = tenantOf(res);
            const filename =
                typeof req.query.filename === "string" && req.query.filename.trim()
                    ? req.query.filename.trim().slice(0, 200)
                    : "upload.bin";
            const kind =
                typeof req.query.kind === "string" && req.query.kind.trim()
                    ? req.query.kind.trim().slice(0, 40)
                    : "doc";
            const folder =
                typeof req.query.folder === "string" && req.query.folder.trim()
                    ? req.query.folder.trim().slice(0, 120)
                    : "/";
            const bytes = req.body as Buffer;
            if (!Buffer.isBuffer(bytes) || bytes.length === 0) {
                res.status(400).json({ error: "bad_request", message: "file bytes required" });
                return;
            }

            // 1. sidecar parse (multipart constructed HERE — principal-bound ns)
            const form = new FormData();
            form.set("tenant_id", tenant);
            form.set("product", product);
            form.set("file", new Blob([new Uint8Array(bytes)]), filename);
            let parsed: { chunks?: unknown[]; tables?: unknown[]; regions?: unknown[] };
            try {
                const r = await fetch(`${sidecarUrl()}/ingest`, {
                    method: "POST",
                    body: form,
                    signal: AbortSignal.timeout(SIDECAR_TIMEOUT_MS),
                });
                if (!r.ok) {
                    const detail = await r.text();
                    res.status(502).json({
                        error: "ingest_failed",
                        detail: detail.slice(0, 300),
                    });
                    return;
                }
                parsed = (await r.json()) as { chunks?: unknown[] };
            } catch (err) {
                // eslint-disable-next-line no-console
                console.error("[ingest-proxy] sidecar failed:", err);
                res.status(502).json({ error: "ingest_failed" });
                return;
            }
            const chunks = Array.isArray(parsed.chunks) ? parsed.chunks : [];

            // Deterministic chunk→bbox: union the layout regions (sidecar
            // extractor coordinates — the VLM never draws boxes) whose text
            // head appears inside the chunk on the chunk's start page.
            const norm = (s: string) => s.replace(/\s+/g, "");
            const regions = (Array.isArray(parsed.regions) ? parsed.regions : [])
                .map((r) => (r ?? {}) as Record<string, unknown>)
                .filter(
                    (r) =>
                        typeof r.page_number === "number" &&
                        Array.isArray(r.bbox) &&
                        r.bbox.length === 4 &&
                        typeof r.content === "string" &&
                        norm(r.content).length >= 8,
                );
            const bboxFor = (content: string, page: number): number[] | null => {
                const hay = norm(content);
                let box: number[] | null = null;
                for (const r of regions) {
                    if (r.page_number !== page) continue;
                    if (!hay.includes(norm(r.content as string).slice(0, 30))) continue;
                    const b = (r.bbox as number[]).map(Number);
                    box = box
                        ? [
                              Math.min(box[0], b[0]),
                              Math.min(box[1], b[1]),
                              Math.max(box[2], b[2]),
                              Math.max(box[3], b[3]),
                          ]
                        : b;
                }
                return box;
            };

            // 2. Node-owned brain indexing (honest-skip when grounding is off)
            const fileId = `file_${randomUUID().replace(/-/g, "").slice(0, 20)}`;
            let chunksIndexed = 0;
            const brainBase = process.env.SHINRAI_BRAIN_URL;
            if (brainBase && chunks.length > 0) {
                const idxChunks = chunks
                    .slice(0, MAX_INDEX_CHUNKS)
                    .map((c, i) => {
                        const o = (c ?? {}) as Record<string, unknown>;
                        const content =
                            typeof o.text === "string"
                                ? o.text
                                : typeof o.content === "string"
                                  ? o.content
                                  : "";
                        // GBrain /index reads page_number + bbox (top-left pts,
                        // the coords.py law). Sidecar chunks carry page spans
                        // only — the bbox comes from the region match above.
                        // (Sending page_start under the wrong key was the
                        // 2026-06-11 page=1 wiring bug.)
                        const page = typeof o.page_start === "number" ? o.page_start : 1;
                        return {
                            index: i,
                            content,
                            char_start: typeof o.char_start === "number" ? o.char_start : 0,
                            char_end: typeof o.char_end === "number" ? o.char_end : 0,
                            page_number: page,
                            bbox: content ? bboxFor(content, page) : null,
                        };
                    })
                    .filter((c) => c.content.trim().length > 0);
                if (idxChunks.length > 0) {
                    try {
                        const r = await fetch(`${brainBase.replace(/\/+$/, "")}/index`, {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            signal: AbortSignal.timeout(BRAIN_TIMEOUT_MS),
                            body: JSON.stringify({
                                tenant_id: tenant,
                                product,
                                document_id: fileId,
                                title: filename,
                                chunks: idxChunks,
                            }),
                        });
                        if (r.ok) {
                            const body = (await r.json()) as { chunks_indexed?: number };
                            chunksIndexed =
                                typeof body.chunks_indexed === "number"
                                    ? body.chunks_indexed
                                    : idxChunks.length;
                        } else {
                            // eslint-disable-next-line no-console
                            console.warn(`[ingest-proxy] brain /index HTTP ${r.status} — file kept, unindexed`);
                        }
                    } catch (err) {
                        // eslint-disable-next-line no-console
                        console.warn("[ingest-proxy] brain index failed (file kept):", err);
                    }
                }
            }

            // 3. original bytes → ns-gated blob store (the bbox TRUST substrate)
            const ext = extOf(filename);
            let blobStored = false;
            try {
                putBlob(tenant, product, fileId, ext, bytes);
                blobStored = true;
            } catch (err) {
                // eslint-disable-next-line no-console
                console.warn("[ingest-proxy] blob store failed (file kept):", err);
            }

            // 4. metadata row (ns from the handle, as always)
            const h = getDb().open(tenant, product);
            const file = h.insertFile({
                file_id: fileId,
                name: filename,
                kind,
                folder,
                size_bytes: bytes.length,
                meta: JSON.stringify({
                    ...(chunksIndexed > 0 ? { chunks_indexed: chunksIndexed } : {}),
                    ...(blobStored ? { blob_ext: ext } : {}),
                }),
            });
            res.status(201).json({ file, chunks_indexed: chunksIndexed });
        },
    );

    return router;
}
