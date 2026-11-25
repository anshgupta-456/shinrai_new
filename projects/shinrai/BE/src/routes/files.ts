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
import { Readable } from "node:stream";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { openNs } from "../lib/nsDb.ts";
import type { FileRow } from "../types/shinraiDb.d.ts";
import { blobInfo, blobStream, deleteBlob, MIME_BY_EXT, putBlob, readBlob } from "../lib/blobStore.ts";

// Formats worth converting for display. Mirrors ingest/shinrai_ingest/office_pdf.py
// — PDFs are already PDFs and images render natively.
const OFFICE_CONVERTIBLE = new Set([
    ".pptx", ".ppt", ".odp",
    ".docx", ".doc", ".odt", ".rtf",
    ".xlsx", ".xls", ".ods", ".csv", ".tsv",
]);
// LibreOffice is fast on a normal deck (sub-second measured) but a huge
// spreadsheet is not; the sidecar caps the child itself, this caps the wait.
const OFFICE_PDF_TIMEOUT_MS = 240_000;

function sidecarUrl(): string {
    return (process.env.SHINRAI_INGEST_URL || "http://127.0.0.1:8209").replace(/\/+$/, "");
}
import { MEETING_AUDIO_EXT_SET, PLAYBACK_CACHE_EXT } from "../lib/audioFormats.ts";
import { ensurePlaybackMp3 } from "../lib/audioPlayback.ts";
import { rememberDeletedMeetTranscript } from "../lib/google/meetTranscripts.ts";
import { deleteDocument, documentText } from "../lib/gbrainClient.ts";
import {
    isLocalFirst,
    LocalFirstConfigError,
    localFileBytes,
    openLocalChatStore,
    type LocalChatStore,
} from "../lib/localFirst/index.ts";
import { stampExamSourceKnowledgeApproved } from "../lib/knowledgeGate.ts";
import { IN_PROGRESS_STATUSES } from "../lib/interruptedJobs.ts";
import { weakPageVisionBase } from "../lib/weakPageVision.ts";
import { unlockPdfViaSidecar, validPassword } from "../lib/unlockPdf.ts";
import { isSupportedDocumentName, retryDocumentIngest, startUnlockedDocumentIngest } from "./ingest.ts";

const RENDER_TIMEOUT_MS = 60_000;
const PREVIEW_TIMEOUT_MS = 30_000;

function blobExtOf(row: FileRow): string | null {
    try {
        const meta = JSON.parse(row.meta || "{}") as { blob_ext?: string };
        return typeof meta.blob_ext === "string" ? meta.blob_ext : null;
    } catch {
        return null;
    }
}

/** A row's stored transcript blob (meeting transcripts and Files audio, lib/meetingTranscript.ts), or null. */
function transcriptBlobOf(row: FileRow): { id: string; ext: string } | null {
    try {
        const meta = JSON.parse(row.meta || "{}") as { transcript_blob?: unknown; transcript_blob_ext?: unknown };
        if (typeof meta.transcript_blob !== "string" || !meta.transcript_blob) return null;
        // Only a blob of THIS row: never follow a pointer into another file's storage.
        if (meta.transcript_blob !== row.file_id) return null;
        return {
            id: meta.transcript_blob,
            ext: typeof meta.transcript_blob_ext === "string" && meta.transcript_blob_ext ? meta.transcript_blob_ext : ".json",
        };
    } catch {
        return null;
    }
}

export function filesRouter(): Router {
    const router = Router();

    function handleFor(req: Request, res: Response): LocalChatStore | ReturnType<typeof openNs> | null {
        const product = productOf(req, res);
        if (product === null) return null;
        res.setHeader("Cache-Control", "no-store");
        const tenant = tenantOf(res);
        if (isLocalFirst()) {
            try {
                return openLocalChatStore(tenant, product);
            } catch (err) {
                if (err instanceof LocalFirstConfigError) {
                    res.status(503).json({ error: err.code, message: err.message });
                    return null;
                }
                throw err;
            }
        }
        return openNs(tenant, product);
    }

    // GET /agent/files — list all files in this ns (newest first). `weak_page_vision` says whether the vision lane that re-reads
    // pages the OCR distrusts is on, so the Files view only offers "Read again" for a weak page when it can actually help.
    router.get("/", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        res.json({ files: h.listFiles(), weak_page_vision: weakPageVisionBase() !== null });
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

    // POST /agent/files/:file_id/knowledge-approve — retired Brain click.
    // Exam sources index on ingest; this only clears leftover pending flags.
    router.post("/:file_id/knowledge-approve", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const product = productOf(req, res);
        if (product === null) return;
        const row = h.getFile(req.params.file_id);
        if (!row || product !== "education" || row.kind !== "exam_source") {
            res.status(404).json({ error: "not_found" });
            return;
        }
        let meta: Record<string, unknown> = {};
        try {
            meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
        } catch {
            meta = {};
        }
        h.deleteFile(row.file_id);
        const updated = h.insertFile({
            ...row,
            meta: stampExamSourceKnowledgeApproved(JSON.stringify({ ...meta })),
        });
        res.json({ file: updated });
    });

    // GET /agent/files/:file_id/audio — browser-playable audio (transcodes QTA etc. to MP3).
    router.get("/:file_id/audio", requireAuth, async (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getFile(req.params.file_id);
        const sourceExt = row ? blobExtOf(row) : null;
        if (!row || sourceExt === null || !MEETING_AUDIO_EXT_SET.has(sourceExt)) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        // Meeting audio still lands on Core blobStore (ingest audio path is
        // pre-local-first). Local-first catalog rows without Core blobs 404.
        if (isLocalFirst()) {
            const local = localFileBytes(tenantOf(res), row.product, row);
            if (!local) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            // Serve original audio bytes when we have a local CA blob (no ffmpeg
            // cache path under data root yet — honest playback of source).
            const mime =
                local.ext === ".mp3"
                    ? "audio/mpeg"
                    : local.ext === ".wav"
                      ? "audio/wav"
                      : local.ext === ".webm"
                        ? "audio/webm"
                        : local.ext === ".ogg"
                          ? "audio/ogg"
                          : local.ext === ".m4a" || local.ext === ".aac" || local.ext === ".mp4"
                            ? "audio/mp4"
                            : "application/octet-stream";
            res.setHeader("Content-Type", mime);
            res.setHeader("Content-Length", String(local.bytes.length));
            res.setHeader("Content-Disposition", `inline; filename*=UTF-8''${encodeURIComponent(row.name)}`);
            res.setHeader("Accept-Ranges", "bytes");
            Readable.from(local.bytes).pipe(res);
            return;
        }
        const tenant = tenantOf(res);
        try {
            // A recording deleted while its copy is being made gets none: its row says whether it still exists.
            const stillWanted = () => h.getFile(row.file_id) !== null;
            const { ext } = await ensurePlaybackMp3(tenant, row.product, row.file_id, sourceExt, stillWanted);
            const info = blobInfo(tenant, row.product, row.file_id, ext);
            if (!info) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const mime =
                ext === ".mp3"
                    ? "audio/mpeg"
                    : ext === ".wav"
                      ? "audio/wav"
                      : ext === ".webm"
                        ? "audio/webm"
                        : ext === ".ogg"
                          ? "audio/ogg"
                          : ext === ".m4a" || ext === ".aac" || ext === ".mp4"
                            ? "audio/mp4"
                            : "application/octet-stream";
            res.setHeader("Content-Type", mime);
            res.setHeader("Content-Length", String(info.size));
            res.setHeader("Content-Disposition", `inline; filename*=UTF-8''${encodeURIComponent(row.name)}`);
            res.setHeader("Accept-Ranges", "bytes");
            blobStream(tenant, row.product, row.file_id, ext).pipe(res);
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[files] audio playback failed:", err);
            res.status(503).json({ error: "playback_unavailable" });
        }
    });

    // GET /agent/files/:file_id/content — the stored ORIGINAL bytes (ns-gated).
    router.get("/:file_id/content", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getFile(req.params.file_id);
        if (!row) {
            res.status(404).json({ error: "not_found" });
            return;
        }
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
        if (isLocalFirst()) {
            const local = localFileBytes(tenantOf(res), row.product, row);
            if (!local) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            const inline = RENDER_INLINE.has(local.ext);
            res.setHeader(
                "Content-Type",
                inline ? (MIME_BY_EXT[local.ext] ?? "application/octet-stream") : "application/octet-stream",
            );
            res.setHeader("Content-Length", String(local.bytes.length));
            res.setHeader(
                "Content-Disposition",
                `${inline ? "inline" : "attachment"}; filename*=UTF-8''${encodeURIComponent(row.name)}`,
            );
            res.setHeader("Content-Security-Policy", "sandbox; default-src 'none'");
            res.setHeader("X-Content-Type-Options", "nosniff");
            Readable.from(local.bytes).pipe(res);
            return;
        }
        const ext = blobExtOf(row);
        const info = ext !== null ? blobInfo(tenantOf(res), row.product, row.file_id, ext) : null;
        if (ext === null || !info) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        // Stored-XSS guard: ONLY render-safe types are served inline with a
        // real MIME; anything else (html/svg/xml/…) is a forced download as
        // octet-stream so uploaded markup can never execute on this origin.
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

    // GET /agent/files/:file_id/pdf — an office document AS IT LOOKS.
    //
    // Files renders PDFs with pdf.js. Office formats had no visual preview at
    // all, only a reconstruction of headings/tables from the parse — which does
    // not resemble the document. Converting through headless LibreOffice on the
    // ingest sidecar lets the SAME viewer show a .pptx or .xlsx faithfully.
    //
    // The result is CACHED next to the original in the ns-gated blob store, so a
    // deck converts once rather than on every open. Extraction is untouched: this
    // is a display path only, and citation geometry still comes from ingest.
    router.get("/:file_id/pdf", requireAuth, async (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getFile(req.params.file_id);
        if (!row) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const tenant = tenantOf(res);
        const ext = blobExtOf(row);
        if (ext === null) {
            res.status(404).json({ error: "not_found" });
            return;
        }

        const serve = (bytes: Buffer) => {
            res.setHeader("Content-Type", "application/pdf");
            res.setHeader("Content-Length", String(bytes.length));
            res.setHeader("Cache-Control", "no-store");
            res.setHeader("Content-Security-Policy", "sandbox; default-src 'none'");
            res.setHeader("X-Content-Type-Options", "nosniff");
            Readable.from(bytes).pipe(res);
        };

        // Already a PDF — nothing to convert.
        if (ext === ".pdf") {
            const info = blobInfo(tenant, row.product, row.file_id, ext);
            if (!info) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            res.setHeader("Content-Type", "application/pdf");
            res.setHeader("Content-Length", String(info.size));
            res.setHeader("Cache-Control", "no-store");
            res.setHeader("X-Content-Type-Options", "nosniff");
            blobStream(tenant, row.product, row.file_id, ext).pipe(res);
            return;
        }

        if (!OFFICE_CONVERTIBLE.has(ext)) {
            res.status(415).json({ error: "not_convertible" });
            return;
        }

        // Cached render from a previous open (same ns, derived id).
        const cacheId = `${row.file_id}__pdf`;
        const cached = readBlob(tenant, row.product, cacheId, ".pdf");
        if (cached) {
            serve(cached);
            return;
        }

        const source = readBlob(tenant, row.product, row.file_id, ext);
        if (!source) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        try {
            const form = new FormData();
            form.set("file", new Blob([new Uint8Array(source)]), row.name);
            const r = await fetch(`${sidecarUrl()}/convert-pdf`, {
                method: "POST",
                body: form,
                signal: AbortSignal.timeout(OFFICE_PDF_TIMEOUT_MS),
            });
            if (!r.ok) {
                // Honest degrade: the FE falls back to the reconstructed preview
                // rather than showing a broken viewer.
                // eslint-disable-next-line no-console
                console.warn(`[files] office->pdf HTTP ${r.status} for ${row.file_id}`);
                res.status(503).json({ error: "conversion_unavailable" });
                return;
            }
            const pdf = Buffer.from(await r.arrayBuffer());
            if (!pdf.subarray(0, 5).equals(Buffer.from("%PDF-"))) {
                res.status(503).json({ error: "conversion_unavailable" });
                return;
            }
            try {
                putBlob(tenant, row.product, cacheId, ".pdf", pdf);
            } catch (err) {
                // A cache miss is not a failure — serve it anyway.
                // eslint-disable-next-line no-console
                console.warn("[files] could not cache converted pdf:", err);
            }
            serve(pdf);
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[files] office->pdf failed:", err);
            res.status(503).json({ error: "conversion_unavailable" });
        }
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
        // Fail-soft: the client returns "" on brain-off / unreachable / non-200
        // (and warns `[files] brain /document/text …`); the route always 200s.
        const text = await documentText(tenantOf(res), row.product, row.file_id);
        res.json({ text });
    });

    // GET /agent/files/:file_id/pages/:n — page n rendered as PNG via the
    // ingest sidecar (PDF/images). Headers carry the page size in points so
    // the FE can scale citation bboxes onto the real page (the TRUST overlay).
    router.get("/:file_id/pages/:n", requireAuth, async (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getFile(req.params.file_id);
        if (!row) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        let bytes: Buffer | null = null;
        if (isLocalFirst()) {
            const local = localFileBytes(tenantOf(res), row.product, row);
            bytes = local?.bytes ?? null;
        } else {
            const ext = blobExtOf(row);
            const info = ext !== null ? blobInfo(tenantOf(res), row.product, row.file_id, ext) : null;
            if (ext !== null && info) {
                const { readFileSync } = await import("node:fs");
                bytes = readFileSync(info.path);
            }
        }
        if (!bytes) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const page = Number(req.params.n);
        if (!Number.isInteger(page) || page < 1 || page > 2000) {
            res.status(422).json({ error: "bad_page" });
            return;
        }
        try {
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
        let bytes: Buffer | null = null;
        if (isLocalFirst()) {
            bytes = localFileBytes(tenantOf(res), row.product, row)?.bytes ?? null;
        } else {
            const ext = blobExtOf(row);
            const info = ext !== null ? blobInfo(tenantOf(res), row.product, row.file_id, ext) : null;
            if (ext !== null && info) {
                const { readFileSync } = await import("node:fs");
                bytes = readFileSync(info.path);
            }
        }
        if (!bytes) {
            // no original bytes on disk → nothing to preview (fail-soft)
            res.json({ preview_kind: "unsupported", blocks: [] });
            return;
        }
        try {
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
        // Same charset the blob layer enforces — reject ids that could later
        // become an unsafe blob path (defense-in-depth; keeps ids clean).
        if (typeof fileId !== "string" || !/^[a-z0-9_:-]{1,64}$/i.test(fileId)) {
            res.status(400).json({ error: "bad_request", message: "valid file_id required" });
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

    // POST /agent/files/:file_id/reread — "Read again": run the SAME document job an upload runs, from the original the store
    // kept, in the same row (no duplicate). The Files view names the pages that could not be read; this is what a person can
    // do about it short of uploading the file again. 404 if not in this ns; 409 if it is not a document, is being read right
    // now, or its original is gone.
    router.post("/:file_id/reread", requireAuth, (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const row = h.getFile(req.params.file_id);
        if (!row) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        if (isLocalFirst()) {
            // Local-first documents live in the workspace catalog, not in the Core store this re-runs from.
            res.status(409).json({ error: "unsupported", message: "re-reading is not available in local-first mode" });
            return;
        }
        if (row.kind === "recording" || row.kind === "transcript" || !isSupportedDocumentName(row.name)) {
            res.status(409).json({ error: "not_a_document" });
            return;
        }
        let meta: Record<string, unknown> = {};
        try {
            meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
        } catch {
            meta = {};
        }
        if ((IN_PROGRESS_STATUSES as readonly string[]).includes(String(meta.status))) {
            res.status(409).json({ error: "already_processing" });
            return;
        }
        const tenant = tenantOf(res);
        const blobExt = typeof meta.blob_ext === "string" ? meta.blob_ext : "";
        const bytes = blobExt ? readBlob(tenant, row.product, row.file_id, blobExt) : null;
        if (!bytes) {
            res.status(409).json({ error: "original_missing", message: "the stored original is gone — upload the file again" });
            return;
        }
        // Claimed before it runs (the queue may hold it a while), so a second click cannot start a second read.
        h.deleteFile(row.file_id);
        h.insertFile({
            ...row,
            meta: JSON.stringify({ ...meta, status: "processing", retryable: false, ocr_pending: false }),
        });
        retryDocumentIngest({
            tenant,
            product: row.product,
            fileId: row.file_id,
            filename: row.name,
            kind: row.kind,
            folder: row.folder,
            bytes,
            blobExt,
            retryCount: 0,
        });
        res.status(202).json({ file_id: row.file_id, status: "processing" });
    });

    // POST /agent/files/:file_id/unlock {password, also_try_others?} — a password-protected PDF (bank, depository and tax statements
    // arrive locked with the holder's PAN or date of birth) is opened with the password the owner types, and read like any other PDF.
    // The password is sent to the parser for this one request: not logged, not stored, never in a response. The stored original
    // stays encrypted on disk; an unlocked COPY goes through the normal reading job in memory. 404 if not in this ns; 409 if the row
    // is not a PDF that failed for want of a password, is being read, or its original is gone; 422 wrong password (nothing changes).
    // With also_try_others the same password is tried on the other locked PDFs here (statements usually share one); a file it does
    // not open is left exactly as it was.
    router.post("/:file_id/unlock", requireAuth, async (req, res) => {
        const h = handleFor(req, res);
        if (!h) return;
        const body = (req.body ?? {}) as { password?: unknown; also_try_others?: unknown };
        const password: unknown = body.password;
        if (!validPassword(password)) {
            res.status(400).json({ error: "password_required" });
            return;
        }
        const alsoOthers = body.also_try_others === true;
        const row = h.getFile(req.params.file_id);
        if (!row) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        if (isLocalFirst()) {
            res.status(409).json({ error: "unsupported", message: "unlocking is not available in local-first mode" });
            return;
        }
        const tenant = tenantOf(res);

        type Candidate = { row: typeof row; meta: Record<string, unknown>; bytes: Buffer };
        // A row this can act on: a PDF whose reading failed for want of a password, not being read now, original still stored.
        const candidateOf = (r: typeof row): Candidate | "not_locked" | "processing" | "original_missing" => {
            let meta: Record<string, unknown> = {};
            try {
                meta = JSON.parse(r.meta || "{}") as Record<string, unknown>;
            } catch {
                meta = {};
            }
            if ((IN_PROGRESS_STATUSES as readonly string[]).includes(String(meta.status))) return "processing";
            const lockedFailure = meta.status === "failed" && /password/i.test(String(meta.reason ?? ""));
            if (!/\.pdf$/i.test(r.name) || !lockedFailure) return "not_locked";
            const blobExt = typeof meta.blob_ext === "string" ? meta.blob_ext : "";
            const bytes = blobExt ? readBlob(tenant, r.product, r.file_id, blobExt) : null;
            return bytes ? { row: r, meta, bytes } : "original_missing";
        };
        const start = (c: Candidate, unlocked: Buffer) => {
            // Claimed before it runs (the queue may hold it a while), so a second click cannot start a second read.
            h.deleteFile(c.row.file_id);
            h.insertFile({
                ...c.row,
                meta: JSON.stringify({ ...c.meta, status: "processing", retryable: false, ocr_pending: false, reason: undefined }),
            });
            startUnlockedDocumentIngest({
                tenant,
                product: c.row.product,
                fileId: c.row.file_id,
                filename: c.row.name,
                kind: c.row.kind,
                folder: c.row.folder,
                bytes: unlocked,
                blobExt: typeof c.meta.blob_ext === "string" ? c.meta.blob_ext : "",
                displaySizeBytes: c.row.size_bytes,
                retryCount: 0,
            });
        };

        const first = candidateOf(row);
        if (typeof first === "string") {
            res.status(409).json({ error: first });
            return;
        }
        const outcome = await unlockPdfViaSidecar({
            sidecarUrl: sidecarUrl(),
            tenant,
            product: row.product,
            filename: row.name,
            bytes: first.bytes,
            password,
        });
        if (!outcome.ok) {
            const status = outcome.reason === "wrong_password" ? 422 : outcome.reason === "unavailable" ? 503 : 409;
            res.status(status).json({ error: outcome.reason });
            return;
        }
        start(first, outcome.bytes);

        let alsoUnlocked = 0;
        let alsoWrong = 0;
        if (alsoOthers) {
            for (const other of h.listFiles().slice(0, 500)) {
                if (alsoUnlocked + alsoWrong >= 50) break;
                if (other.file_id === row.file_id) continue;
                const c = candidateOf(other);
                if (typeof c === "string") continue;
                const o = await unlockPdfViaSidecar({
                    sidecarUrl: sidecarUrl(),
                    tenant,
                    product: other.product,
                    filename: other.name,
                    bytes: c.bytes,
                    password,
                });
                if (o.ok) {
                    start(c, o.bytes);
                    alsoUnlocked += 1;
                } else if (o.reason === "unavailable") {
                    break;
                } else {
                    alsoWrong += 1;
                }
            }
        }
        res.status(202).json({ file_id: row.file_id, status: "processing", also_unlocked: alsoUnlocked, also_wrong_password: alsoWrong });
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
        if (row) {
            if (!isLocalFirst()) {
                const ext = blobExtOf(row);
                if (ext !== null) deleteBlob(tenantOf(res), row.product, row.file_id, ext);
                // So does the MP3 made to play an audio format the browser cannot (lib/audioPlayback.ts).
                if (ext !== null && ext !== PLAYBACK_CACHE_EXT && MEETING_AUDIO_EXT_SET.has(ext)) {
                    deleteBlob(tenantOf(res), row.product, row.file_id, PLAYBACK_CACHE_EXT);
                }
                // A recording's stored transcript (TranscriptIR) is a blob of its own; it goes with the file.
                const tx = transcriptBlobOf(row);
                if (tx !== null) deleteBlob(tenantOf(res), row.product, tx.id, tx.ext);
            }
            // A deleted Google Meet transcript stays deleted: the import would bring it back otherwise.
            rememberDeletedMeetTranscript(tenantOf(res), row.product, row);
            // ...and the transcript the extension made of that meeting, set aside when Google's arrived, is the meeting's
            // transcript again (routes/meetings.ts); the meeting would otherwise show none at all.
            let meet: { source?: unknown; meeting_id?: unknown } = {};
            try {
                meet = JSON.parse(row.meta || "{}") as typeof meet;
            } catch {
                /* not a transcript of ours */
            }
            // A transcript built from live captions is the captions themselves: deleting it deletes them, or the next
            // caption session of the meeting would build it again with everything the person deleted.
            if (row.kind === "transcript" && meet.source === "live_captions" && typeof meet.meeting_id === "string") {
                try {
                    openNs(tenantOf(res), row.product).deleteTranscriptSegments(meet.meeting_id);
                } catch (err) {
                    // eslint-disable-next-line no-console
                    console.warn(`[files] could not delete the live captions of ${meet.meeting_id}:`, err);
                }
            }
            // Any other transcript of a meeting going (Google's, a recording's) may leave an earlier one to show again: the
            // extension's that Google's had replaced, or the one built from live captions.
            if (row.kind === "transcript" && meet.source !== "live_captions" && typeof meet.meeting_id === "string") {
                const tenant = tenantOf(res);
                const meetingId = meet.meeting_id;
                void import("./meetings.ts")
                    .then((m) => m.restoreExtensionTranscripts(tenant, row.product, meetingId))
                    .catch((err) => {
                        // eslint-disable-next-line no-console
                        console.warn(`[files] could not restore the extension's transcript of ${meetingId}:`, err);
                    });
            }
            // un-index from GBrain / local index (best-effort)
            deleteDocument(tenantOf(res), row.product, row.file_id);
        }
        res.status(204).end();
    });

    return router;
}
