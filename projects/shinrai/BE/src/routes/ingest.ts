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
            let parsed: { chunks?: unknown[]; tables?: unknown[] };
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
                        return {
                            index: i,
                            content,
                            char_start: typeof o.char_start === "number" ? o.char_start : 0,
                            char_end: typeof o.char_end === "number" ? o.char_end : 0,
                            page_start: typeof o.page_start === "number" ? o.page_start : 1,
                            page_end: typeof o.page_end === "number" ? o.page_end : 1,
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

            // 3. metadata row (ns from the handle, as always)
            const h = getDb().open(tenant, product);
            const file = h.insertFile({
                file_id: fileId,
                name: filename,
                kind,
                folder,
                size_bytes: bytes.length,
                meta: chunksIndexed > 0 ? JSON.stringify({ chunks_indexed: chunksIndexed }) : "",
            });
            res.status(201).json({ file, chunks_indexed: chunksIndexed });
        },
    );

    return router;
}
