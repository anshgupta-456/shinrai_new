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
import { openMirrorStore } from "../lib/localFirst/index.ts";
import { extOf, putBlob, readBlob } from "../lib/blobStore.ts";
import { MEETING_AUDIO_EXT_SET } from "../lib/audioFormats.ts";
import { warmPlaybackCache } from "../lib/audioPlayback.ts";
import { brainBaseUrl, deleteDocument, documentText, index, type IndexArgs } from "../lib/gbrainClient.ts";
import { toBrainIndexChunk } from "../lib/brainIndexChunk.ts";
import { withContextualIndexArgs } from "../lib/contextualPrefix.ts";
import { identityExcerptFromChunks, withIdentityIndexArgs } from "../lib/identityLlm.ts";
import { buildTranscriptIR, persistTranscriptBlob } from "../lib/meetingTranscript.ts";
import { indexTranscriptRow } from "../lib/transcriptBrainIndex.ts";
import { postTranscription } from "../lib/asrTranscribe.ts";
import {
    MAX_DOCUMENT_RETRIES,
    describeTransportError,
    isTransientStatus,
    retryDelayMs,
    retryableFailureMeta,
} from "../lib/jobRetry.ts";
import { postLongForm } from "../lib/longPost.ts";
import { MAX_INDEX_CHUNKS, brainIndexTimeoutMs, partialIndexNote } from "../lib/brainIndexLimit.ts";
import { qwen9bDocChunks } from "../lib/qwen9bDoc.ts";
import { pixelragDocChunks } from "../lib/pixelragDoc.ts";
import {
    chunkTextLength,
    enrichedTextIsSafeToReplace,
    shouldVisionEnrich,
} from "../lib/visionEnrichment.ts";
import type { Product } from "../lib/product.ts";
import { knowledgeIngestMeta, mergeKnowledgeMeta } from "../lib/knowledgeGate.ts";
import { agentParallelism } from "../lib/agentParallelism.ts";
import { maybeQueueExamDraft, maybeQueueSubmissionGrade } from "../lib/educationRoutines.ts";
import { extractedTextFromChunks } from "../lib/extractedText.ts";
import { maxUploadBytes } from "../lib/uploadLimit.ts";
import { createLaneBreaker } from "../lib/laneBreaker.ts";
import {
    chunksForExtract,
    mergeVisionIntoQuality,
    readWeakPages,
    weakPagesOf,
    weakPageVisionBase,
    weakPageVisionLimits,
} from "../lib/weakPageVision.ts";
import {
    isLocalFirst,
    LocalFirstConfigError,
    localDocumentText,
    localIngest,
    openLocalChatStore,
    productOcrBaseUrl,
} from "../lib/localFirst/index.ts";

// How long one document may take in the parser. OCR reads a page in ~10 s on the GPU box and the OCR server takes one page at
// a time, so a 100-page scan is ~17 min; the old 5 minutes (which fetch would not have honoured past 300 s anyway) turned
// every long document into "the document parser could not be reached". Read when used, so SHINRAI_INGEST_TIMEOUT_MS from
// BE/.env applies.
function sidecarTimeoutMs(): number {
    const n = Number(process.env.SHINRAI_INGEST_TIMEOUT_MS);
    return Number.isFinite(n) && n > 0 ? n : 20 * 60_000;
}
const SUPPORTED_DOCUMENT_EXTS = new Set([
    ".bmp",
    ".csv",
    ".doc",
    ".docx",
    ".gif",
    ".htm",
    ".html",
    ".jpeg",
    ".jpg",
    ".json",
    ".md",
    ".pdf",
    ".png",
    ".ppt",
    ".pptx",
    ".tif", // a fax is a multi-page TIFF; the parser reads every page
    ".tiff",
    ".txt",
    ".webp",
    ".xls",
    ".xlsx",
    ".xml",
    ".yaml",
    ".yml",
]);
const DOCUMENT_INGEST_CONCURRENCY = Math.max(
    1,
    Math.min(Number(process.env.SHINRAI_DOCUMENT_INGEST_CONCURRENCY) || agentParallelism(), 4),
);

function mapBrainIndexChunks(
    chunks: unknown[],
    bboxFor?: (content: string, page: number) => number[] | null,
): NonNullable<ReturnType<typeof toBrainIndexChunk>>[] {
    const out: NonNullable<ReturnType<typeof toBrainIndexChunk>>[] = [];
    for (const [i, chunk] of chunks.slice(0, MAX_INDEX_CHUNKS).entries()) {
        const o = (chunk ?? {}) as Record<string, unknown>;
        const content =
            typeof o.text === "string" ? o.text : typeof o.content === "string" ? o.content : "";
        const page = typeof o.page_start === "number" ? o.page_start : 1;
        const bbox = bboxFor ? (content ? bboxFor(content, page) : null) : null;
        const row = toBrainIndexChunk(o, i, bbox);
        if (row) out.push(row);
    }
    return out;
}

// ONE ingest entry across modalities (the OmniParse pattern, natively):
// audio routes to the on-prem ASR sidecar instead of the doc sidecar.
const AUDIO_EXTS = MEETING_AUDIO_EXT_SET;
const ASR_TIMEOUT_MS = 30 * 60 * 1000;

type QueuedDocumentJob = {
    tenant: string;
    product: Product;
    fileId: string;
    filename: string;
    kind: string;
    folder: string;
    /**
     * The file itself, or absent when it is already in the blob store: then it is read when the job runs, so a backlog of queued
     * jobs (a burst of mail attachments) costs only these few fields each, not every file held in memory at once.
     */
    bytes?: Buffer;
    blobExt: string;
    /** Set when a restart cut this job off and it is being run again (lib/interruptedJobs.ts). */
    resumeCount?: number;
    /** Set when the job failed on an unavailable service and is being retried (lib/interruptedJobs.ts). */
    retryCount?: number;
    /** The size to show in Files when `bytes` is not the stored original (an unlocked copy of a password-protected PDF). */
    displaySizeBytes?: number;
};

const documentQueue: QueuedDocumentJob[] = [];
let documentJobsRunning = 0;
let unlimitedOcrChain: Promise<void> = Promise.resolve();

function enqueueDocumentIngestJob(job: QueuedDocumentJob): void {
    documentQueue.push(job);
    drainDocumentIngestQueue();
}

function drainDocumentIngestQueue(): void {
    while (documentJobsRunning < DOCUMENT_INGEST_CONCURRENCY) {
        const job = documentQueue.shift();
        if (!job) return;
        documentJobsRunning += 1;
        void runQueuedDocument(job).finally(() => {
            documentJobsRunning = Math.max(0, documentJobsRunning - 1);
            drainDocumentIngestQueue();
        });
    }
}

/** Run a queued job, reading its file from the blob store first when the job was queued without it. */
async function runQueuedDocument(job: QueuedDocumentJob): Promise<void> {
    const bytes = job.bytes ?? readBlob(job.tenant, job.product, job.fileId, job.blobExt);
    if (bytes) {
        await documentIngestJob({ ...job, bytes });
        return;
    }
    // The stored original is gone (deleted meanwhile, or the disk failed): say so on the row rather than leaving it "processing".
    try {
        const h = openMirrorStore(job.tenant, job.product);
        const row = h.getFile(job.fileId);
        if (!row) return;
        let meta: Record<string, unknown> = {};
        try {
            meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
        } catch {
            meta = {};
        }
        h.deleteFile(row.file_id);
        h.insertFile({ ...row, meta: JSON.stringify({ ...meta, status: "failed", reason: "the stored file could not be read" }) });
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[ingest] could not mark ${job.fileId} failed:`, err);
    }
}

/** Same type gate the upload route applies — lets callers skip a download they'd only discard. */
export function isSupportedDocumentName(filename: string): boolean {
    return SUPPORTED_DOCUMENT_EXTS.has(extOf(filename));
}

/**
 * Run again a document job a restart cut off (lib/interruptedJobs.ts): the same queue and pipeline an
 * upload gets. The job writes `resumeCount` into the row at every stage, so one that takes the process
 * down with it is still counted, and stops being retried.
 */
export function resumeDocumentIngest(job: QueuedDocumentJob & { resumeCount: number }): void {
    enqueueDocumentIngestJob(job);
}

/**
 * Read a password-protected PDF the owner has just unlocked: the normal job, on the unlocked copy in memory. The stored original
 * is not touched (still encrypted on disk); the row keeps the original's size so later copies of the same file still match it.
 */
export function startUnlockedDocumentIngest(job: QueuedDocumentJob & { displaySizeBytes: number }): void {
    enqueueDocumentIngestJob(job);
}

/** Run again a document job that failed on an unavailable service (lib/interruptedJobs.ts retry sweep). */
export function retryDocumentIngest(job: QueuedDocumentJob & { retryCount: number }): void {
    enqueueDocumentIngestJob(job);
}

/** Run again the transcription of an audio file uploaded to Files that a restart cut off. Ends with the job. */
export function resumeAudioIngest(opts: {
    tenant: string;
    product: Product;
    fileId: string;
    filename: string;
    bytes: Buffer;
    /** Set by the retry sweep (lib/interruptedJobs.ts): which try this is. */
    retryCount?: number;
}): Promise<void> {
    return audioIngestJob({ ...opts, blobOk: true });
}

/**
 * Ingest a document that arrives as bytes with no HTTP upload (an email attachment).
 * Mirrors `POST /agent/ingest?async=1`: blob -> `processing` file row -> the document
 * queue (OCR, bbox chunks, GBrain index — the identical pipeline a Files upload gets).
 *
 * IDEMPOTENT per caller-chosen `fileId`: an existing row means "already ingested", so a
 * re-synced thread never re-ingests. Never throws; null = skipped (unsupported/oversized/
 * duplicate/local-first). Local-first is skipped on purpose: that mode owns its own index
 * under DATA_ROOT and is not wired for mail.
 */
export function ingestDocumentBytes(opts: {
    tenant: string;
    product: Product;
    fileId: string;
    filename: string;
    bytes: Buffer;
    folder?: string;
    /**
     * Where the document came from, kept on the file row (`origin`, `origin_from`, `origin_message`): an email attachment
     * is what its SENDER wrote, and the Assistant is told so when it is retrieved (brainClient.ts) — never shown it as
     * company knowledge under the document's own title. Mail judged spam is not kept in the Brain (fromSpamMail).
     */
    origin?: DocumentOrigin;
}): { file_id: string } | null {
    const { tenant, product, fileId, bytes } = opts;
    const filename = opts.filename.slice(0, 200);
    const ext = extOf(filename);
    if (!SUPPORTED_DOCUMENT_EXTS.has(ext) || bytes.length === 0 || bytes.length > maxUploadBytes()) return null;
    if (isLocalFirst()) return null;
    try {
        const h = openMirrorStore(tenant, product);
        if (h.getFile(fileId)) return null;
        const kind = "doc";
        const folder = (opts.folder ?? "/").slice(0, 120);
        let blobStored = false;
        try {
            putBlob(tenant, product, fileId, ext, bytes);
            blobStored = true;
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[ingest-email] blob store failed before async parse:", err);
        }
        h.insertFile({
            file_id: fileId,
            name: filename,
            kind,
            folder,
            size_bytes: bytes.length,
            meta: JSON.stringify({
                status: "processing",
                ...knowledgeIngestMeta(product, kind),
                ...(blobStored ? { blob_ext: ext } : {}),
                ...originMeta(opts.origin),
            }),
        });
        // Stored: the queue keeps only the job's description and reads the file when its turn comes (runQueuedDocument).
        enqueueDocumentIngestJob({ tenant, product, fileId, filename, kind, folder, ...(blobStored ? {} : { bytes }), blobExt: ext });
        return { file_id: fileId };
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[ingest-email] attachment ingest failed (${filename}):`, err);
        return null;
    }
}

/** Where a document came from: an email attachment, with the address that sent it and the message it came with. */
/** `thread`: the email thread it arrived in (Projects file an attachment with its thread; lib/projects/catalog.ts). */
export type DocumentOrigin = { kind: "email_attachment"; from?: string; message?: string; thread?: string };

// A sender kept as provenance is an address and nothing more: whoever sent the mail chose it.
const ORIGIN_SENDER = /^[^\s@<>"'`()[\]]{1,100}@[^\s@<>"'`()[\]]{1,100}$/;
const ORIGIN_MESSAGE = /^[^\u0000-\u001f\u007f]{1,998}$/;

/** The file-row fields that say where a document came from (ingestDocumentBytes `origin`). */
function originMeta(origin: DocumentOrigin | undefined): Record<string, string> {
    if (origin?.kind !== "email_attachment") return {};
    const from = (origin.from ?? "").trim();
    const message = origin.message ?? "";
    const thread = origin.thread ?? "";
    return {
        origin: "email_attachment",
        ...(ORIGIN_SENDER.test(from) ? { origin_from: from } : {}),
        ...(ORIGIN_MESSAGE.test(message) ? { origin_message: message } : {}),
        ...(ORIGIN_MESSAGE.test(thread) ? { origin_thread: thread } : {}),
    };
}

/** The provenance fields of a stored row, to restate: every update of a document job replaces the whole meta. */
function keptOrigin(metaRaw: string | undefined): Record<string, string> {
    try {
        const meta = JSON.parse(metaRaw || "{}") as { origin?: unknown; origin_from?: unknown; origin_message?: unknown; origin_thread?: unknown };
        if (meta.origin !== "email_attachment") return {};
        return originMeta({
            kind: "email_attachment",
            ...(typeof meta.origin_from === "string" ? { from: meta.origin_from } : {}),
            ...(typeof meta.origin_message === "string" ? { message: meta.origin_message } : {}),
            ...(typeof meta.origin_thread === "string" ? { thread: meta.origin_thread } : {}),
        });
    } catch {
        return {};
    }
}

/**
 * True when the document is an email attachment whose message triage has judged spam. Spam is nobody's knowledge, and
 * the verdict often lands while the attachment is still being read: emailBrainIndex.ts dropSpamFromBrain takes out what
 * was indexed before it, and the jobs below check again once they have indexed.
 */
export function fromSpamMail(h: ReturnType<typeof openMirrorStore>, fileId: string): boolean {
    try {
        const meta = JSON.parse(h.getFile(fileId)?.meta || "{}") as { origin?: unknown; origin_message?: unknown };
        if (meta.origin !== "email_attachment" || typeof meta.origin_message !== "string") return false;
        return h.getEmailAiCache(meta.origin_message)?.is_spam === 1;
    } catch {
        return false;
    }
}

function enqueueUnlimitedOcrEnrichment(job: QueuedDocumentJob & { bytes: Buffer }, sourceKind?: string | null): void {
    if (!shouldVisionEnrich(job.filename, sourceKind)) return;
    unlimitedOcrChain = unlimitedOcrChain
        .catch(() => {
            /* keep the enrichment queue alive */
        })
        .then(() => enrichDocumentWithUnlimitedOcr(job));
}

function asrUrl(): string {
    // Host-side default (:8211). Compose overrides to http://asr:8211 on shinrai-net.
    return (process.env.SHINRAI_ASR_URL || "http://127.0.0.1:8211").replace(/\/+$/, "");
}

function sidecarUrl(): string {
    return (process.env.SHINRAI_INGEST_URL || "http://127.0.0.1:8209").replace(/\/+$/, "");
}

/** On-prem Unlimited-OCR MCP (baidu/Unlimited-OCR) — structured markdown lane.
 *  Opt-in: unset → deterministic-only. The BE owns this HTTP call (the ingest
 *  sidecar is no-egress by doctrine D1). */
function unlimitedOcrUrl(): string | null {
    return productOcrBaseUrl();
}

/** When the Unlimited-OCR lane is configured, fetch structured markdown and
 *  re-chunk it via the sidecar's pure /chunk-markdown endpoint. Returns
 *  replacement chunks (page-spanned) or null to keep the deterministic chunks.
 *  Fail-soft: any error → null (deterministic chunks stand). */
async function hybridDocChunks(
    bytes: Buffer,
    filename: string,
): Promise<unknown[] | null> {
    if (!shouldVisionEnrich(filename)) return null;
    const side = sidecarUrl();
    const lane = (process.env.SHINRAI_DOC_LANE || "pixelrag").trim().toLowerCase();
    if (lane === "pixelrag") {
        const px = await pixelragDocChunks(bytes, filename, side);
        if (px?.length) return px;
    }
    if (lane === "unlimited-ocr") {
        return unlimitedOcrChunks(bytes, filename);
    }
    const visionChunks = await qwen9bDocChunks(bytes, filename, side);
    if (visionChunks?.length) return visionChunks;
    return unlimitedOcrChunks(bytes, filename);
}

const unlimitedOcrBreaker = createLaneBreaker();

async function unlimitedOcrChunks(
    bytes: Buffer,
    filename: string,
): Promise<unknown[] | null> {
    const base = unlimitedOcrUrl();
    if (!base) return null;
    // An unreachable optional lane is skipped for a few minutes, not tried (and logged with a stack trace) for every document.
    if (!unlimitedOcrBreaker.allow()) return null;
    try {
        const form = new FormData();
        form.set("file", new Blob([new Uint8Array(bytes)]), filename);
        const pr = await fetch(`${base}/v1/parse?filename=${encodeURIComponent(filename)}`, {
            method: "POST",
            body: form,
            signal: AbortSignal.timeout(180_000),
        });
        if (unlimitedOcrBreaker.ok()) {
            // eslint-disable-next-line no-console
            console.log("[ingest] unlimited-ocr lane is reachable again");
        }
        if (!pr.ok) {
            // eslint-disable-next-line no-console
            console.warn(`[ingest] unlimited-ocr /v1/parse non-200 ${pr.status} (deterministic fallback)`);
            return null;
        }
        const pbody = (await pr.json()) as { markdown?: string };
        const md = (pbody?.markdown || "").trim().replace(/\[Non-Text\]/gi, "").replace(/\n{3,}/g, "\n\n").trim();
        if (!md) return null;
        const cr = await fetch(`${sidecarUrl()}/chunk-markdown`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ markdown: md }),
            signal: AbortSignal.timeout(60_000),
        });
        if (!cr.ok) return null;
        const cbody = (await cr.json()) as { chunks?: unknown[] };
        const chunks = Array.isArray(cbody?.chunks) ? cbody.chunks : [];
        // eslint-disable-next-line no-console
        console.log(`[ingest] unlimited-ocr lane: ${chunks.length} chunks from ${md.length} chars`);
        return chunks.length ? chunks : null;
    } catch (err) {
        if (unlimitedOcrBreaker.failed()) {
            // one line when it opens, none while it is skipped (the normal reader did the work either way)
            // eslint-disable-next-line no-console
            console.warn(
                `[ingest] unlimited-ocr lane unreachable (${(err as { cause?: { code?: string } }).cause?.code ?? (err as Error).message}); skipping it for a few minutes, deterministic reader in use`,
            );
        }
        return null;
    }
}

/** GBrain documents.source_kind for later query-time OCR vision. PixelRAG
 *  re-index must not drop this or search hits default to `text`. */
function brainIndexSourceKind(parsed: {
    source_kind?: unknown;
    ocr_used?: unknown;
}): string | undefined {
    const kind =
        typeof parsed.source_kind === "string" && parsed.source_kind.trim()
            ? parsed.source_kind.trim().slice(0, 64)
            : "";
    if (parsed.ocr_used === true) {
        const k = kind.toLowerCase();
        if (k === "office" || k === "meeting_transcript") return kind;
        if (k === "image" || k === "image_ocr" || k === "pdf_ocr" || k === "ocr") return kind;
        return "ocr";
    }
    return kind || undefined;
}

function sidecarIdentity(parsed: { identity?: unknown }): unknown | undefined {
    const v = parsed.identity;
    if (v && typeof v === "object" && !Array.isArray(v)) return v;
    return undefined;
}

/**
 * Pages the OCR distrusts (`quality.low_confidence_pages` — handwriting, a poor scan) are read by the vision model and ADDED to the
 * deterministic chunks (lib/weakPageVision.ts). Nothing is replaced: the deterministic chunks keep their boxes, a model that is down
 * costs the extra reading and never the document, and a page is recorded in `quality.vision_read_pages` only if it was read AND fits
 * under the index's chunk cap. Off unless SHINRAI_WEAK_PAGE_VISION_URL is set.
 */
async function withWeakPageVision<T extends { chunks?: unknown[]; quality?: unknown }>(
    parsed: T,
    bytes: Buffer,
    filename: string,
): Promise<T> {
    const visionBase = weakPageVisionBase();
    if (!visionBase) return parsed;
    const pages = weakPagesOf(parsed.quality);
    if (pages.length === 0) return parsed;
    const chunks = Array.isArray(parsed.chunks) ? parsed.chunks : [];
    const room = MAX_INDEX_CHUNKS - chunks.length;
    if (room <= 0) return parsed;
    const endOf = (c: unknown): number => {
        const end = (c as { char_end?: unknown } | null)?.char_end;
        return typeof end === "number" && Number.isFinite(end) ? end : 0;
    };
    const startOffset = chunks.reduce<number>((m, c) => Math.max(m, endOf(c)), 0) + 2;
    try {
        const { maxPages, budgetMs, pageTimeoutMs } = weakPageVisionLimits();
        const out = await readWeakPages({ bytes, filename, sidecarUrl: sidecarUrl(), visionBase, pages, startOffset, maxPages, budgetMs, perPageTimeoutMs: pageTimeoutMs });
        const added = out.chunks.slice(0, room);
        const readPages = [...new Set(added.map((c) => c.page_start as number))];
        // eslint-disable-next-line no-console
        console.log(
            `[ingest] weak-page vision ${filename}: read ${readPages.length}/${pages.length} page(s)` +
                `${out.unreachable ? " — the vision model was unreachable" : ""}${out.truncated ? " — cut short by the page cap or time budget" : ""}`,
        );
        if (readPages.length === 0) return parsed;
        return { ...parsed, chunks: [...chunks, ...added], quality: mergeVisionIntoQuality(parsed.quality, readPages) };
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[ingest] weak-page vision failed (document kept as parsed):", err);
        return parsed;
    }
}

function sidecarQuality(parsed: { quality?: unknown }): unknown | undefined {
    const v = parsed.quality;
    if (v && typeof v === "object" && !Array.isArray(v)) return v;
    return undefined;
}

function withBrainSourceKind(
    args: IndexArgs,
    parsed: { source_kind?: unknown; ocr_used?: unknown },
): IndexArgs {
    const source_kind = brainIndexSourceKind(parsed);
    return source_kind ? { ...args, source_kind } : args;
}

function withBrainIndexFields(
    args: IndexArgs,
    parsed: { source_kind?: unknown; ocr_used?: unknown; identity?: unknown; quality?: unknown },
): IndexArgs {
    const identity = sidecarIdentity(parsed);
    const quality = sidecarQuality(parsed);
    let next = args;
    if (identity !== undefined) next = { ...next, identity };
    if (quality !== undefined) next = { ...next, quality };
    return withBrainSourceKind(next, parsed);
}

async function prepareIndexArgs(args: IndexArgs, filename: string): Promise<IndexArgs> {
    const excerpt = identityExcerptFromChunks(args.chunks ?? []);
    const withId = await withIdentityIndexArgs(args, excerpt, filename);
    return withContextualIndexArgs(withId);
}

async function audioIngestJob(opts: {
    tenant: string;
    product: string;
    fileId: string;
    filename: string;
    bytes: Buffer;
    blobOk: boolean;
    retryCount?: number;
}): Promise<void> {
    const { tenant, product, fileId, filename, bytes, blobOk, retryCount } = opts;
    const h = openMirrorStore(tenant, product as never);
    const setMeta = (meta: Record<string, unknown>) => {
        try {
            const row = h.getFile(fileId);
            if (row) {
                h.deleteFile(fileId);
                h.insertFile({ ...row, meta: JSON.stringify(meta) });
            }
        } catch {
            /* status best-effort */
        }
    };
    // Each update replaces the whole meta, so a retried job restates its count every time.
    const counts = retryCount ? { retry_count: retryCount } : {};
    const blobMeta = { ...(blobOk ? { blob_ext: extOf(filename) } : {}), ...counts };
    // A transcriber that was DOWN, BUSY or TIMED OUT says nothing about the recording: fail it as retryable and the
    // sweep (lib/interruptedJobs.ts) runs this job again from the stored original. One the transcriber READ and refused
    // (a 4xx) is final. Before 2026-10-10 every failure here was final, so one dropped connection lost the recording.
    const failRetryable = (reason: string) => setMeta({ ...blobMeta, ...retryableFailureMeta(reason, retryCount) });
    try {
        let r: Response;
        try {
            r = await postTranscription(
                `${asrUrl()}/transcribe`,
                () => {
                    const form = new FormData();
                    form.set("tenant_id", tenant);
                    form.set("product", product);
                    form.set("language", "auto");
                    form.set("diarize", "1");
                    form.set("file", new Blob([new Uint8Array(bytes)]), filename);
                    return form;
                },
                ASR_TIMEOUT_MS,
            );
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[ingest-audio] transcriber unreachable:", err);
            failRetryable(describeTransportError(err));
            return;
        }
        if (!r.ok) {
            const reason = `asr ${r.status}`;
            if (isTransientStatus(r.status)) failRetryable(reason);
            else setMeta({ ...blobMeta, status: "failed", reason });
            return;
        }
        const out = (await r.json()) as {
            language: string;
            duration_s: number;
            diarization: string;
            speakers: string[];
            text: string;
            segments: { start: number; end: number; text: string; speaker: string }[];
        };
        // The whole transcript is stored (a TranscriptIR blob, like a meeting recording's), so the Brain can be given
        // it again after an outage; meta.segments keeps a preview. `done` means transcribed and stored. What the Brain
        // holds is meta.brain: this row used to say `done` BEFORE its one index attempt, so a Brain outage left a
        // "done" recording the Assistant could never find (lib/transcriptBrainIndex.ts keeps trying now).
        let transcriptPointer: Record<string, unknown> = {};
        try {
            const stored = persistTranscriptBlob(
                tenant,
                product as Product,
                fileId,
                buildTranscriptIR({
                    meetingId: "",
                    language: out.language,
                    duration_s: out.duration_s,
                    diarization: out.diarization,
                    asr_model: "",
                    speakers: Array.isArray(out.speakers) ? out.speakers : [],
                    segments: out.segments,
                    full_text: out.text || "",
                }),
            );
            transcriptPointer = {
                transcript_blob: stored.transcript_blob,
                transcript_blob_ext: stored.transcript_blob_ext,
                transcript_content_hash: stored.transcript_content_hash,
                segment_count: stored.segment_count,
            };
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn(`[ingest-audio] transcript not stored for ${fileId}; the Brain gets the preview only:`, err);
        }
        setMeta({
            ...blobMeta,
            status: "done",
            language: out.language,
            duration_s: out.duration_s,
            diarization: out.diarization,
            speakers: out.speakers,
            segments: out.segments.slice(0, 500),
            ...transcriptPointer,
            brain: "pending",
        });
        await indexTranscriptRow(tenant, product as Product, fileId);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.error("[ingest-audio] job failed:", err);
        setMeta({ ...blobMeta, status: "failed", reason: err instanceof Error ? err.message.slice(0, 150) : "unknown" });
    }
}

/** Wait before the n-th retry (n = retries so far): 5 min, doubling, capped at 6 h (lib/interruptedJobs.ts runs them). */
export const documentRetryDelayMs = retryDelayMs;

async function documentIngestJob(opts: QueuedDocumentJob & { bytes: Buffer }): Promise<void> {
    const { tenant, product, fileId, filename, kind, folder, bytes, blobExt, resumeCount, retryCount } = opts;
    const h = openMirrorStore(tenant, product);
    // Each update replaces the whole meta, so a resumed or retried job restates its counts every time — and where the
    // file came from (an email attachment: ingestDocumentBytes), read back from the row it wrote.
    const counts = {
        ...keptOrigin(h.getFile(fileId)?.meta),
        ...(resumeCount ? { resume_count: resumeCount } : {}),
        ...(retryCount ? { retry_count: retryCount } : {}),
    };
    const updateRow = (meta: Record<string, unknown>) => {
        const row = h.getFile(fileId);
        if (!row) return;
        h.deleteFile(fileId);
        h.insertFile({
            ...row,
            name: filename,
            kind,
            folder,
            size_bytes: opts.displaySizeBytes ?? bytes.length,
            meta: JSON.stringify(mergeKnowledgeMeta(product, kind, row.meta, { ...meta, ...counts })),
        });
    };
    // A service that was DOWN is not a verdict on the document: fail it as retryable, and the retry sweep
    // (lib/interruptedJobs.ts) runs the job again from the stored original when `retry_at` comes.
    const failRetryable = (reason: string) => {
        const now = Date.now();
        updateRow({
            status: "failed",
            blob_ext: blobExt,
            reason: `${reason}; retrying automatically`,
            retryable: true,
            failed_at: new Date(now).toISOString(),
            retry_at: new Date(now + documentRetryDelayMs(retryCount ?? 0)).toISOString(),
        });
    };
    try {
        // Report the REAL stage as it happens. The Files banner used to rotate
        // "Extracting / OCR / Chunking / Embedding" on a 1.4s timer regardless
        // of what was running, so it never actually said what was happening.
        updateRow({ status: "parsing", blob_ext: blobExt });
        const form = new FormData();
        form.set("tenant_id", tenant);
        form.set("product", product);
        form.set("file", new Blob([new Uint8Array(bytes)]), filename);
        let r: Response;
        try {
            // NOT global fetch: it gives up on a response that takes over 300 s whatever the signal says (lib/longPost.ts).
            r = await postLongForm(`${sidecarUrl()}/ingest`, form, sidecarTimeoutMs(), "document parsing");
        } catch {
            failRetryable("the document parser could not be reached");
            return;
        }
        if (r.status === 502 || r.status === 503 || r.status === 504) {
            failRetryable(`the document parser was unavailable (ingest ${r.status})`);
            return;
        }
        if (!r.ok) {
            // The parser's own words ("OCR could not process this document's pages") say more than the status.
            const said = await r
                .json()
                .then((b: { error?: { en?: unknown } }) => (typeof b?.error?.en === "string" ? b.error.en : ""))
                .catch(() => "");
            updateRow({ status: "failed", blob_ext: blobExt, reason: `ingest ${r.status}${said ? `: ${said.slice(0, 160)}` : ""}` });
            return;
        }
        const parsedByParser = (await r.json()) as {
            chunks?: unknown[];
            regions?: unknown[];
            page_count?: unknown;
            ocr_used?: unknown;
            source_kind?: unknown;
            identity?: unknown;
            quality?: unknown;
        };
        // Handwriting and poor scans: the vision model reads the pages the OCR distrusts, ADDED to what the parser read.
        const parsed = await withWeakPageVision(parsedByParser, bytes, filename);
        const chunks = Array.isArray(parsed.chunks) ? parsed.chunks : [];

        const norm = (s: string) => s.replace(/\s+/g, "");
        const regions = (Array.isArray(parsed.regions) ? parsed.regions : [])
            .map((region) => (region ?? {}) as Record<string, unknown>)
            .filter(
                (region) =>
                    typeof region.page_number === "number" &&
                    Array.isArray(region.bbox) &&
                    region.bbox.length === 4 &&
                    typeof region.content === "string" &&
                    norm(region.content).length >= 8,
            );
        const bboxFor = (content: string, page: number): number[] | null => {
            const hay = norm(content);
            let box: number[] | null = null;
            for (const region of regions) {
                if (region.page_number !== page) continue;
                if (!hay.includes(norm(region.content as string).slice(0, 30))) continue;
                const b = (region.bbox as number[]).map(Number);
                box = box
                    ? [
                          Math.min(box[0], b[0]),
                          Math.min(box[1], b[1]),
                          Math.max(box[2], b[2]),
                          Math.max(box[3], b[3]),
                      ]
                    : b;
            }
            if (box) return box;
            let pageBox: number[] | null = null;
            for (const region of regions) {
                if (region.page_number !== page) continue;
                const b = (region.bbox as number[]).map(Number);
                pageBox = pageBox
                    ? [
                          Math.min(pageBox[0], b[0]),
                          Math.min(pageBox[1], b[1]),
                          Math.max(pageBox[2], b[2]),
                          Math.max(pageBox[3], b[3]),
                      ]
                    : b;
            }
            return pageBox;
        };

        let chunksIndexed = 0;
        let identityForMeta = sidecarIdentity(parsed);
        if (brainBaseUrl(product) !== null && chunks.length > 0) {
            // Embedding + indexing is the long pole on a big document.
            updateRow({ status: "embedding", blob_ext: blobExt });
            const idxChunks = mapBrainIndexChunks(chunks, bboxFor);
            if (idxChunks.length > 0) {
                const indexArgs = await prepareIndexArgs(
                    withBrainIndexFields(
                        { document_id: fileId, title: filename, chunks: idxChunks },
                        parsed,
                    ),
                    filename,
                );
                identityForMeta = indexArgs.identity ?? identityForMeta;
                const indexed = await index(
                    tenant,
                    product,
                    indexArgs,
                    { warnTag: "ingest-proxy", warnOnNon200: true, timeoutMs: brainIndexTimeoutMs(idxChunks.length) },
                );
                if (!indexed) {
                    // Parsed but not in the Brain is not done: the Assistant could never find it, and "done" would
                    // say it can. GBrain refuses while its embedder is down; the retry runs the job again later.
                    failRetryable("parsed, but the Brain was unavailable to index it");
                    return;
                }
                chunksIndexed = indexed.chunks_indexed;
            }
        }
        // Checked after the index, not before: a verdict that lands while the Brain is still embedding is caught too.
        if (fromSpamMail(h, fileId)) {
            deleteDocument(tenant, product, fileId);
            updateRow({ status: "failed", blob_ext: blobExt, reason: "not kept in the Brain: the email it came with was judged spam" });
            return;
        }
        const extracted = extractedTextFromChunks(chunksForExtract(chunks));
        // The parser ANSWERED, but its OCR server could not be reached: what the text layer held is indexed and searchable now,
        // while the pages that are only images (charts, scans) were never read. That says nothing about the document, so it
        // is read again when `retry_at` comes (the sweep, lib/interruptedJobs.ts) — up to the same limit as any retry.
        const ocrDown = (sidecarQuality(parsed) as { ocr_unavailable?: unknown } | undefined)?.ocr_unavailable === true;
        const ocrAgain = ocrDown && (retryCount ?? 0) < MAX_DOCUMENT_RETRIES;
        const ocrNote = !ocrDown
            ? {}
            : ocrAgain
              ? {
                    ocr_pending: true,
                    reason: "OCR was unavailable, so pages that are images were not read; reading them again automatically",
                    retry_at: new Date(Date.now() + documentRetryDelayMs(retryCount ?? 0)).toISOString(),
                }
              : {
                    reason: `OCR never became available after ${retryCount ?? 0} readings; the image pages of this document were not read — upload it again once OCR is running`,
                };
        // Longer than the Brain takes per document: the first part is searchable, and the row says so (lib/brainIndexLimit.ts).
        const partial =
            chunksIndexed > 0 && chunks.length > MAX_INDEX_CHUNKS
                ? { index_partial: { indexed: chunksIndexed, total: chunks.length } }
                : {};
        const notes = [(ocrNote as { reason?: string }).reason, partial.index_partial ? partialIndexNote(chunksIndexed, chunks.length) : undefined]
            .filter((s): s is string => typeof s === "string" && s.length > 0);
        updateRow({
            status: "done",
            ...ocrNote,
            ...partial,
            ...(notes.length ? { reason: notes.join("; ") } : {}),
            ...(chunksIndexed > 0 ? { chunks_indexed: chunksIndexed } : {}),
            ...(extracted ? { extracted_text: extracted } : {}),
            blob_ext: blobExt,
            ...(typeof parsed.page_count === "number" ? { page_count: parsed.page_count } : {}),
            ...(typeof parsed.ocr_used === "boolean" ? { ocr_used: parsed.ocr_used } : {}),
            ...(typeof parsed.source_kind === "string" ? { source_kind: parsed.source_kind } : {}),
            ...(identityForMeta ? { identity: identityForMeta } : {}),
            ...(sidecarQuality(parsed) ? { quality: sidecarQuality(parsed) } : {}),
        });
        maybeQueueSubmissionGrade(tenant, product, kind, fileId);
        maybeQueueExamDraft(tenant, product, kind, fileId);
        enqueueUnlimitedOcrEnrichment(opts, typeof parsed.source_kind === "string" ? parsed.source_kind : null);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.error("[ingest-proxy] async document job failed:", err);
        updateRow({
            status: "failed",
            blob_ext: blobExt,
            reason: err instanceof Error ? err.message.slice(0, 200) : "processing error",
        });
    }
}

async function enrichDocumentWithUnlimitedOcr(opts: QueuedDocumentJob & { bytes: Buffer }): Promise<void> {
    // tenant/product/fileId are read by the `stamp` closure below. They were
    // once dropped from this destructure while stamp still referenced them, so
    // every stamp threw ReferenceError into its own swallowing catch and the
    // progress hint silently never appeared. Keep them bound.
    const { tenant, product, fileId, filename } = opts;
    if (!shouldVisionEnrich(filename)) return;

    // Enrichment runs AFTER the row reaches "done" and can take longer than the
    // first pass, so the UI claims to have finished while the document is still
    // changing. Surface it as a TIMESTAMP, never as a status:
    //
    //   status is terminal once set. Re-opening it to "enriching" strands the
    //   row on any restart — the clearing `finally` simply never runs, and the
    //   row spins forever. (Observed: a dev reload mid-enrichment left a file
    //   stuck at "enriching" with no way back.) A timestamp needs no cleanup to
    //   stay correct: a stranded one just ages out.
    const stamp = (value: string | null) => {
        try {
            const h = openMirrorStore(tenant, product);
            const row = h.getFile(fileId);
            if (!row) return;
            const meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
            if (value) meta.enriching_since = value;
            else delete meta.enriching_since;
            h.deleteFile(fileId);
            h.insertFile({ ...row, meta: JSON.stringify(meta) });
        } catch {
            /* a progress hint is never worth failing the enrichment for */
        }
    };
    stamp(new Date().toISOString());
    try {
        await enrichInner(opts);
    } finally {
        stamp(null);
    }
}

async function enrichInner(opts: QueuedDocumentJob & { bytes: Buffer }): Promise<void> {
    const { tenant, product, fileId, filename, bytes } = opts;
    const chunks = await hybridDocChunks(bytes, filename);
    if (!chunks?.length) return;
    const idxChunks = mapBrainIndexChunks(chunks);
    if (!idxChunks.length) return;
    let prior: Record<string, unknown> = {};
    try {
        // Branched: the row lives in the catalog under local-first.
        const existing = openMirrorStore(tenant, product).getFile(fileId);
        if (existing) prior = JSON.parse(existing.meta || "{}") as Record<string, unknown>;
    } catch {
        prior = {};
    }
    if (!shouldVisionEnrich(filename, typeof prior.source_kind === "string" ? prior.source_kind : null)) {
        return;
    }
    // Volume guard on the TEXT, not the chunk count — see visionEnrichment.ts.
    const priorChars = (await documentText(tenant, product, fileId)).length;
    const nextChars = chunkTextLength(idxChunks);
    if (!enrichedTextIsSafeToReplace(priorChars, nextChars)) {
        // eslint-disable-next-line no-console
        console.warn(
            `[ingest] skip vision enrich ${filename}: ${nextChars}c would replace ${priorChars}c`,
        );
        return;
    }
    const indexArgs = await prepareIndexArgs(
        withBrainIndexFields(
            { document_id: fileId, title: filename, chunks: idxChunks },
            { source_kind: prior.source_kind, ocr_used: prior.ocr_used, identity: prior.identity, quality: prior.quality },
        ),
        filename,
    );
    const indexed =
        brainBaseUrl(product) === null
            ? null
            : await index(
                  tenant,
                  product,
                  indexArgs,
                  { warnTag: "ingest-unlimited-ocr", warnOnNon200: true, timeoutMs: brainIndexTimeoutMs(idxChunks.length) },
              );
    const extracted = extractedTextFromChunks(idxChunks);
    const h = openMirrorStore(tenant, product);
    // A re-index must not bring back an attachment taken out of the Brain as spam (fromSpamMail).
    if (fromSpamMail(h, fileId)) {
        deleteDocument(tenant, product, fileId);
        return;
    }
    const row = h.getFile(fileId);
    if (!row) return;
    let meta: Record<string, unknown> = {};
    try {
        meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
    } catch {
        meta = {};
    }
    h.deleteFile(fileId);
    h.insertFile({
        ...row,
        meta: JSON.stringify({
            ...meta,
            ...(indexed ? { chunks_indexed: indexed.chunks_indexed } : {}),
            ...(extracted ? { extracted_text: extracted } : {}),
            unlimited_ocr_enriched: true,
        }),
    });
}

export function ingestRouter(): Router {
    const router = Router();

    router.post(
        "/ingest",
        requireAuth,
        // Built per request: the cap is read when used (lib/uploadLimit.ts), so it is the setting in force now.
        (req, res, next) => raw({ type: () => true, limit: maxUploadBytes() })(req, res, next),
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

            // audio lane: file row now (202-style), ASR + brain in background
            const earlyExt = extOf(filename);
            if (AUDIO_EXTS.has(earlyExt)) {
                const fileId = `file_${randomUUID().replace(/-/g, "").slice(0, 20)}`;
                let blobOk = false;
                try {
                    putBlob(tenant, product, fileId, earlyExt, bytes);
                    blobOk = true;
                    // Asked once the copy is made, long after the row below exists: a file deleted meanwhile gets no copy.
                    const stillWanted = () => openMirrorStore(tenant, product).getFile(fileId) !== null;
                    warmPlaybackCache(tenant, product, fileId, earlyExt, stillWanted);
                } catch {
                    /* transcript still lands; original just won't be replayable */
                }
                const h = openMirrorStore(tenant, product);
                const file = h.insertFile({
                    file_id: fileId,
                    name: filename,
                    kind: "recording",
                    folder,
                    size_bytes: bytes.length,
                    meta: JSON.stringify({
                        status: "transcribing",
                        ...(blobOk ? { blob_ext: earlyExt } : {}),
                    }),
                });
                void audioIngestJob({ tenant, product, fileId, filename, bytes, blobOk });
                res.status(201).json({ file, chunks_indexed: 0, transcribing: true });
                return;
            }
            if (!SUPPORTED_DOCUMENT_EXTS.has(earlyExt)) {
                res.status(415).json({
                    error: "unsupported_file_type",
                    message: `${earlyExt || "extensionless"} uploads are not supported`,
                });
                return;
            }

            // Local-first wedge: laptop owns blobs/index/vectors; OCR+embed are
            // compute-only. Skip GBrain write and Core server blobStore put.
            if (isLocalFirst()) {
                const fileId = `file_${randomUUID().replace(/-/g, "").slice(0, 20)}`;
                try {
                    const result = await localIngest({
                        tenant,
                        product,
                        bytes,
                        filename,
                        docId: fileId,
                    });
                    let extracted = "";
                    try {
                        extracted = localDocumentText(tenant, product, fileId).slice(0, 100_000);
                    } catch {
                        extracted = "";
                    }
                    // File metadata SoR = workspace catalog.db (no Core dual-write).
                    const h = openLocalChatStore(tenant, product);
                    const file = h.insertFile({
                        file_id: fileId,
                        name: filename,
                        kind,
                        folder,
                        size_bytes: bytes.length,
                        meta: JSON.stringify({
                            status: "done",
                            local_first: true,
                            local_workspace_id: result.workspace_id,
                            content_hash: result.content_hash,
                            blob_hash: result.blob_hash,
                            blob_ext: earlyExt,
                            chunks_indexed: result.chunks_indexed,
                            ...(extracted.trim() ? { extracted_text: extracted.trim() } : {}),
                            vectors_dim: result.vectors_dim,
                            extract_backend: result.extract.backend,
                            embed_backend: result.embed.backend,
                            not_spark_ocr: true,
                            gbrain_written: false,
                            server_blob_written: false,
                            ...knowledgeIngestMeta(product, kind),
                        }),
                    });
                    res.status(201).json({
                        file,
                        chunks_indexed: result.chunks_indexed,
                        local_first: true,
                        workspace_id: result.workspace_id,
                    });
                    maybeQueueSubmissionGrade(tenant, product, kind, fileId);
                    maybeQueueExamDraft(tenant, product, kind, fileId);
                    return;
                } catch (err) {
                    if (err instanceof LocalFirstConfigError) {
                        res.status(503).json({
                            error: "local_first_misconfigured",
                            message: err.message,
                        });
                        return;
                    }
                    // eslint-disable-next-line no-console
                    console.error("[ingest] local-first failed:", err);
                    res.status(502).json({
                        error: "local_first_ingest_failed",
                        detail: err instanceof Error ? err.message.slice(0, 200) : "ingest error",
                    });
                    return;
                }
            }

            if (req.query.async === "1") {
                const fileId = `file_${randomUUID().replace(/-/g, "").slice(0, 20)}`;
                const ext = earlyExt;
                let blobStored = false;
                try {
                    putBlob(tenant, product, fileId, ext, bytes);
                    blobStored = true;
                } catch (err) {
                    // eslint-disable-next-line no-console
                    console.warn("[ingest-proxy] blob store failed before async parse:", err);
                }
                const h = openMirrorStore(tenant, product);
                const file = h.insertFile({
                    file_id: fileId,
                    name: filename,
                    kind,
                    folder,
                    size_bytes: bytes.length,
                    meta: JSON.stringify({
                        status: "processing",
                        ...knowledgeIngestMeta(product, kind),
                        ...(blobStored ? { blob_ext: ext } : {}),
                    }),
                });
                enqueueDocumentIngestJob({ tenant, product, fileId, filename, kind, folder, bytes, blobExt: ext });
                res.status(202).json({ file, chunks_indexed: 0, processing: true });
                return;
            }

            // 1. sidecar parse (multipart constructed HERE — principal-bound ns)
            const form = new FormData();
            form.set("tenant_id", tenant);
            form.set("product", product);
            form.set("file", new Blob([new Uint8Array(bytes)]), filename);
            let parsed: {
                chunks?: unknown[];
                tables?: unknown[];
                regions?: unknown[];
                page_count?: unknown;
                ocr_used?: unknown;
                source_kind?: unknown;
                identity?: unknown;
            quality?: unknown;
            };
            try {
                const r = await postLongForm(`${sidecarUrl()}/ingest`, form, sidecarTimeoutMs(), "document parsing");
                if (!r.ok) {
                    const detail = await r.text();
                    res.status(502).json({
                        error: "ingest_failed",
                        detail: detail.slice(0, 300),
                    });
                    return;
                }
                parsed = (await r.json()) as typeof parsed;
            } catch (err) {
                // eslint-disable-next-line no-console
                console.error("[ingest-proxy] sidecar failed:", err);
                res.status(502).json({ error: "ingest_failed" });
                return;
            }
            // Hybrid Unlimited-OCR lane: when configured, swap the deterministic
            // chunks for the VLM's structured-markdown chunks (clean headings,
            // bullets, tables, reading order). The deterministic regions/tables
            // are kept — the BE anchors citations to those bboxes by page
            // (page-level fallback when the VLM wording doesn't text-match).
            const docChunks = await hybridDocChunks(bytes, filename);
            if (docChunks) parsed = { ...parsed, chunks: docChunks };
            // …otherwise the pages the OCR distrusts are read by the vision model and ADDED (the lane above already
            // re-read every page, so it is not asked twice).
            else parsed = await withWeakPageVision(parsed, bytes, filename);
            const chunks = Array.isArray(parsed.chunks) ? parsed.chunks : [];

            // Deterministic chunk→bbox + indexing + store + metadata.
            // Everything after a successful sidecar response is wrapped so that
            // parser quirks, GBrain hiccups, or FS issues never produce a raw 500.
            const fileId = `file_${randomUUID().replace(/-/g, "").slice(0, 20)}`;
            let chunksIndexed = 0;
            let blobStored = false;
            try {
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
                    if (box) return box;
                    // Hybrid fallback: when the chunk text comes from the
                    // Unlimited-OCR VLM lane it won't text-match the deterministic
                    // regions (different wording/order). Anchor the citation to a
                    // real rectangle anyway — the union of all deterministic
                    // regions on the chunk's start page (page-level highlight, the
                    // TRUST rectangle on the source). The VLM never drew this box;
                    // the deterministic extractor did.
                    let pageBox: number[] | null = null;
                    for (const r of regions) {
                        if (r.page_number !== page) continue;
                        const b = (r.bbox as number[]).map(Number);
                        pageBox = pageBox
                            ? [
                                  Math.min(pageBox[0], b[0]),
                                  Math.min(pageBox[1], b[1]),
                                  Math.max(pageBox[2], b[2]),
                                  Math.max(pageBox[3], b[3]),
                              ]
                            : b;
                    }
                    return pageBox;
                };

                // 2. Node-owned brain indexing (honest-skip when grounding is off)
                // pre-flight gate (index() also no-ops when grounding is off).
                let identityForMeta = sidecarIdentity(parsed);
                if (brainBaseUrl(product) !== null && chunks.length > 0) {
                    const idxChunks = mapBrainIndexChunks(chunks, bboxFor);
                    if (idxChunks.length > 0) {
                        const indexArgs = await prepareIndexArgs(
                            withBrainIndexFields(
                                { document_id: fileId, title: filename, chunks: idxChunks },
                                parsed,
                            ),
                            filename,
                        );
                        identityForMeta = indexArgs.identity ?? identityForMeta;
                        const r = await index(
                            tenant,
                            product,
                            indexArgs,
                            { warnTag: "ingest-proxy", warnOnNon200: true, timeoutMs: brainIndexTimeoutMs(idxChunks.length) },
                        );
                        if (r) chunksIndexed = r.chunks_indexed;
                    }
                }

                // 3. original bytes → ns-gated blob store (the bbox TRUST substrate)
                const ext = extOf(filename);
                try {
                    putBlob(tenant, product, fileId, ext, bytes);
                    blobStored = true;
                } catch (err) {
                    // eslint-disable-next-line no-console
                    console.warn("[ingest-proxy] blob store failed (file kept):", err);
                }

                // 4. metadata row (ns from the handle, as always)
                const extracted = extractedTextFromChunks(chunksForExtract(chunks));
                const h = openMirrorStore(tenant, product);
                const file = h.insertFile({
                    file_id: fileId,
                    name: filename,
                    kind,
                    folder,
                    size_bytes: bytes.length,
                    meta: JSON.stringify({
                        ...knowledgeIngestMeta(product, kind),
                        ...(chunksIndexed > 0 ? { chunks_indexed: chunksIndexed } : {}),
                        ...(chunksIndexed > 0 && chunks.length > MAX_INDEX_CHUNKS
                            ? {
                                  index_partial: { indexed: chunksIndexed, total: chunks.length },
                                  reason: partialIndexNote(chunksIndexed, chunks.length),
                              }
                            : {}),
                        ...(extracted ? { extracted_text: extracted } : {}),
                        ...(blobStored ? { blob_ext: ext } : {}),
                        ...(typeof parsed.page_count === "number" ? { page_count: parsed.page_count } : {}),
                        ...(typeof parsed.ocr_used === "boolean" ? { ocr_used: parsed.ocr_used } : {}),
                        ...(typeof parsed.source_kind === "string" ? { source_kind: parsed.source_kind } : {}),
                        ...(identityForMeta ? { identity: identityForMeta } : {}),
                        ...(sidecarQuality(parsed) ? { quality: sidecarQuality(parsed) } : {}),
                    }),
                });
                res.status(201).json({ file, chunks_indexed: chunksIndexed });
                maybeQueueSubmissionGrade(tenant, product, kind, fileId);
                maybeQueueExamDraft(tenant, product, kind, fileId);
                return;
            } catch (err) {
                // eslint-disable-next-line no-console
                console.error("[ingest-proxy] processing failed after sidecar parse:", err);
                res.status(502).json({
                    error: "ingest_failed",
                    detail: err instanceof Error ? err.message.slice(0, 200) : "processing error",
                });
                return;
            }
        },
    );

    return router;
}
