/**
 * routes/files.ts — the ns-gated files store route (6-pt pattern; mirror of
 * chats.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Same guarantees as chats: requireAuth (tenant = verified principal), product
 * from the header only (default-DENY), handle locked to (tenant, product),
 * Cache-Control: no-store, 404-as-separation. The body never carries a tenant or
 * product.
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getDb } from "../db/shinraiDb.ts";
import type { FileRow } from "../types/shinraiDb.d.ts";
import { blobInfo, blobStream, deleteBlob, MIME_BY_EXT } from "../lib/blobStore.ts";

const RENDER_TIMEOUT_MS = 60_000;
const TEXT_TIMEOUT_MS = 15_000;
const PREVIEW_TIMEOUT_MS = 30_000;

function blobExtOf(row: FileRow): string | null {
    try {
        const meta = JSON.parse(row.meta || "{}") as { blob_ext?: string };
        return typeof meta.blob_ext === "string" ? meta.blob_ext : null;
    } catch {
        return null;
    }
}

export function filesRouter(): Router {
    const router = Router();

    function handleFor(req: Request, res: Response) {
        const product = productOf(req, res);
        if (product === null) return null;
        res.setHeader("Cache-Control", "no-store");
        return getDb().open(tenantOf(res), product);
    }

    // GET /agent/files — list all files in this ns (newest first).
    router.get("/", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        res.json({ files: h.listFiles() });
    });

    // GET /agent/files/:file_id — one file, or 404 (cross-ns id == missing id).
    router.get("/:file_id", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getFile(req.params.file_id);
        if (row === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ file: row });
    });

    // GET /agent/files/:file_id/content — the stored ORIGINAL bytes (ns-gated).
    router.get("/:file_id/content", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getFile(req.params.file_id);
        const ext = row ? blobExtOf(row) : null;
        const info = row && ext !== null ? blobInfo(tenantOf(res), row.product, row.file_id, ext) : null;
        if (!row || ext === null || !info) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        // Stored-XSS guard: ONLY render-safe types are served inline with a
        // real MIME; anything else (html/svg/xml/…) is a forced download as
        // octet-stream so uploaded markup can never execute on this origin.
        const RENDER_INLINE = new Set([
            ".pdf",
            ".png",
            ".jpg",
            ".jpeg",
            ".gif",
            ".webp",
            ".tif",
            ".tiff",
            ".csv",
            ".txt",
            ".md",
            ".json",
            ".log",
        ]);
        const inline = RENDER_INLINE.has(ext);
        res.setHeader(
            "Content-Type",
            inline ? (MIME_BY_EXT[ext] ?? "application/octet-stream") : "application/octet-stream",
        );
        res.setHeader("Content-Length", String(info.size));
        res.setHeader(
            "Content-Disposition",
            `${inline ? "inline" : "attachment"}; filename*=UTF-8''${encodeURIComponent(row.name)}`,
        );
        res.setHeader("Content-Security-Policy", "sandbox; default-src 'none'");
        res.setHeader("X-Content-Type-Options", "nosniff");
        blobStream(tenantOf(res), row.product, row.file_id, ext).pipe(res);
    });

    // GET /agent/files/:file_id/text — the extracted text for non-rendered docs
    // (office formats etc.) reassembled from the GBrain chunks (ordered by
    // char_start). The file's GBrain document_id IS row.file_id (see ingest.ts).
    // Fail-soft: brain off / unreachable / non-200 → 200 { text: "" } (never 500).
    router.get("/:file_id/text", requireAuth, async (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getFile(req.params.file_id);
        if (row === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const brainBase = process.env.SHINRAI_BRAIN_URL;
        if (!brainBase) {
            res.json({ text: "" });
            return;
        }
        try {
            const r = await fetch(`${brainBase.replace(/\/+$/, "")}/document/text`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                signal: AbortSignal.timeout(TEXT_TIMEOUT_MS),
                body: JSON.stringify({
                    tenant_id: tenantOf(res),
                    product: row.product,
                    document_id: row.file_id,
                }),
            });
            if (!r.ok) {
                // eslint-disable-next-line no-console
                console.warn(`[files] brain /document/text HTTP ${r.status} — returning empty`);
                res.json({ text: "" });
                return;
            }
            const body = (await r.json()) as { text?: unknown };
            res.json({ text: typeof body.text === "string" ? body.text : "" });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[files] brain /document/text failed (returning empty):", err);
            res.json({ text: "" });
        }
    });

    // GET /agent/files/:file_id/pages/:n — page n rendered as PNG via the
    // ingest sidecar (PDF/images). Headers carry the page size in points so
    // the FE can scale citation bboxes onto the real page (the TRUST overlay).
    router.get("/:file_id/pages/:n", requireAuth, async (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getFile(req.params.file_id);
        const ext = row ? blobExtOf(row) : null;
        const info = row && ext !== null ? blobInfo(tenantOf(res), row.product, row.file_id, ext) : null;
        if (!row || ext === null || !info) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const page = Number(req.params.n);
        if (!Number.isInteger(page) || page < 1 || page > 2000) {
            res.status(422).json({ error: "bad_page" });
            return;
        }
        try {
            const { readFileSync } = await import("node:fs");
            const bytes = readFileSync(info.path);
            const form = new FormData();
            form.set("file", new Blob([new Uint8Array(bytes)]), row.name);
            form.set("page", String(page));
            const base = (process.env.SHINRAI_INGEST_URL || "http://127.0.0.1:8209").replace(/\/+$/, "");
            const r = await fetch(`${base}/render`, {
                method: "POST",
                body: form,
                signal: AbortSignal.timeout(RENDER_TIMEOUT_MS),
            });
            if (!r.ok) {
                res.status(r.status === 422 ? 422 : 502).json({ error: "render_failed" });
                return;
            }
            res.setHeader("Content-Type", "image/png");
            for (const hdr of ["x-page-width-pts", "x-page-height-pts", "x-page-count"]) {
                const v = r.headers.get(hdr);
                if (v) res.setHeader(hdr, v);
            }
            res.send(Buffer.from(await r.arrayBuffer()));
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[files] render failed:", err);
            res.status(502).json({ error: "render_failed" });
        }
    });

    // GET /agent/files/:file_id/preview — a FAITHFUL structured "original"
    // preview of an office/text doc (docx/xlsx/csv/txt/md): paragraphs + real
    // tables, not just flat text. Streams the stored ORIGINAL bytes into a
    // multipart POST to the ingest sidecar's /preview (python-docx/openpyxl/
    // csv/plain; NO LibreOffice). Mirrors the /pages multipart pattern.
    // Fail-soft: no blob / non-office / sidecar down → 200
    // { preview_kind: "unsupported", blocks: [] } (never 500).
    router.get("/:file_id/preview", requireAuth, async (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getFile(req.params.file_id);
        if (row === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const ext = blobExtOf(row);
        const info = ext !== null ? blobInfo(tenantOf(res), row.product, row.file_id, ext) : null;
        if (ext === null || !info) {
            // no original bytes on disk → nothing to preview (fail-soft)
            res.json({ preview_kind: "unsupported", blocks: [] });
            return;
        }
        try {
            const { readFileSync } = await import("node:fs");
            const bytes = readFileSync(info.path);
            const form = new FormData();
            form.set("file", new Blob([new Uint8Array(bytes)]), row.name);
            const base = (process.env.SHINRAI_INGEST_URL || "http://127.0.0.1:8209").replace(/\/+$/, "");
            const r = await fetch(`${base}/preview`, {
                method: "POST",
                body: form,
                signal: AbortSignal.timeout(PREVIEW_TIMEOUT_MS),
            });
            if (!r.ok) {
                // eslint-disable-next-line no-console
                console.warn(`[files] sidecar /preview HTTP ${r.status} — returning unsupported`);
                res.json({ preview_kind: "unsupported", blocks: [] });
                return;
            }
            const body = (await r.json()) as { preview_kind?: unknown; blocks?: unknown };
            res.json({
                preview_kind: typeof body.preview_kind === "string" ? body.preview_kind : "unsupported",
                blocks: Array.isArray(body.blocks) ? body.blocks : [],
            });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[files] sidecar /preview failed (returning unsupported):", err);
            res.json({ preview_kind: "unsupported", blocks: [] });
        }
    });

    // POST /agent/files — insert a file record in this ns.
    router.post("/", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const body = (req.body ?? {}) as Record<string, unknown>;
        const fileId = body.file_id;
        const name = body.name;
        if (typeof fileId !== "string" || fileId.length === 0) {
            res.status(400).json({ error: "bad_request", message: "file_id required" });
            return;
        }
        if (typeof name !== "string" || name.length === 0) {
            res.status(400).json({ error: "bad_request", message: "name required" });
            return;
        }
        const row = h.insertFile({
            file_id: fileId,
            name,
            kind: typeof body.kind === "string" ? body.kind : "doc",
            folder: typeof body.folder === "string" ? body.folder : undefined,
            size_bytes: typeof body.size_bytes === "number" ? body.size_bytes : 0,
        });
        res.status(201).json({ file: row });
    });

    // DELETE /agent/files/:file_id — delete; 404 if not in this ns (0 rows).
    router.delete("/:file_id", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getFile(req.params.file_id);
        const removed = h.deleteFile(req.params.file_id);
        if (removed === 0) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const ext = row ? blobExtOf(row) : null;
        if (row && ext !== null) deleteBlob(tenantOf(res), row.product, row.file_id, ext);
        // un-index from GBrain (best-effort) — deleted files must stop
        // surfacing in brain search (the 2026-06-11 orphan-chunk finding)
        const brainBase = process.env.SHINRAI_BRAIN_URL;
        if (row && brainBase) {
            void fetch(`${brainBase.replace(/\/+$/, "")}/documents/delete`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                signal: AbortSignal.timeout(15_000),
                body: JSON.stringify({
                    tenant_id: tenantOf(res),
                    product: row.product,
                    document_id: row.file_id,
                }),
                // eslint-disable-next-line no-console
            }).catch((err) => console.warn("[files] brain un-index failed:", err));
        }
        res.status(204).end();
    });

    return router;
}
