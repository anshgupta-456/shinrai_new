/**
 * interruptedJobs.ts — run again the uploads and transcriptions a restart cut off.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Parsing a document and transcribing a recording run as in-memory jobs after the upload has answered; the
 * file row says `processing` / `parsing` / `embedding` / `transcribing` until the job writes `done` or
 * `failed`. A restart ends the job and not the status, so the row spins for good and the document never
 * reaches the Brain (2026-10-06: after a reboot a recording stayed `transcribing` with nothing running).
 *
 * At startup each such row created BEFORE this process started is run again from its stored original,
 * through the same job an upload gets. A row created later belongs to a job this process is running and
 * is left alone. A row that cannot run again is failed with the reason: its original was never stored or
 * is gone, or it was already resumed MAX_RESUMES times — a job that takes the process down with it must
 * not do so on every start.
 *
 * Each lane first waits, up to 15 min, for the service its job calls first (the ingest sidecar, the
 * transcriber) to answer /health: at logon Core can be up before them. After that the job runs anyway and
 * fails the way an upload would, with the real error. Recordings go one at a time — the transcriber takes
 * one and answers a second with 503 — and each job waits out a busy answer (asrTranscribe.ts): after a
 * Core-only restart the transcriber can still be finishing what the dead process sent.
 *
 * Not covered: local-first Corporate/Education rows (they live in the workspace catalog).
 * Off switch: SHINRAI_RESUME_INTERRUPTED=0.
 */
import type { Product } from "./product.ts";
import type { FileRow } from "../types/shinraiDb.d.ts";
import { listAllFilesWithStatus, listAllRetryableFailedFiles } from "./nsDb.ts";
import { openMirrorStore } from "./localFirst/index.ts";
import { blobInfo, readBlob } from "./blobStore.ts";
import { MAX_DOCUMENT_RETRIES } from "./jobRetry.ts";
import { RECONCILE_EVERY_MS, reconcileBrainDocuments, type ReconcileReport } from "./brainReconcile.ts";
import { brainBaseUrl, documentInBrain } from "./gbrainClient.ts";

/** What a parse or transcription job writes while it works (routes/ingest.ts, routes/meetings.ts). */
export const IN_PROGRESS_STATUSES = ["processing", "parsing", "embedding", "transcribing"] as const;
/** Times one row is run again; the next interruption fails it instead. */
export const MAX_RESUMES = 2;
/** Times a document that failed on an unavailable service is retried (the waits double up to 6 h: ~2 days). */
export const MAX_RETRIES = MAX_DOCUMENT_RETRIES;

const START_DELAY_MS = 5_000;
const RETRY_SWEEP_MS = 5 * 60_000;
const READY_TIMEOUT_MS = 15 * 60_000;
const READY_POLL_MS = 5_000;

const NOT_STORED = "interrupted by a restart; the original was not stored, so upload it again";
const GONE = "interrupted by a restart; the stored original is missing, so upload it again";

export type InterruptedRow = Pick<
    FileRow,
    "tenant_id" | "product" | "file_id" | "name" | "kind" | "folder" | "created_at" | "meta"
>;

export type ResumePlan =
    | { lane: "document"; blobExt: string; resumeCount: number; retryCount?: number }
    | { lane: "audio"; blobExt: string; resumeCount: number }
    | { lane: "meeting"; meetingId: string; language?: "ja" | "en"; blobExt: string; resumeCount: number }
    | { lane: "fail"; reason: string }
    | { lane: "leave" };

/** What to do with one row. Pure: no db, blobs or network. */
export function planResume(row: InterruptedRow, startedAt: string): ResumePlan {
    let meta: Record<string, unknown>;
    try {
        meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
    } catch {
        return { lane: "leave" };
    }
    const status = meta.status;
    if (typeof status !== "string" || !(IN_PROGRESS_STATUSES as readonly string[]).includes(status)) {
        return { lane: "leave" };
    }
    // Not "is it old": a row from before this process has no job anywhere, a later one has one running here.
    if (!(Date.parse(row.created_at) < Date.parse(startedAt))) return { lane: "leave" };
    const resumed = typeof meta.resume_count === "number" ? meta.resume_count : 0;
    if (resumed >= MAX_RESUMES) {
        return {
            lane: "fail",
            reason: `interrupted by a restart ${resumed + 1} times, so it is not run again; upload it again to retry`,
        };
    }
    const blobExt = typeof meta.blob_ext === "string" ? meta.blob_ext : "";
    if (!blobExt) return { lane: "fail", reason: NOT_STORED };
    const resumeCount = resumed + 1;
    if (status === "transcribing") {
        if (typeof meta.meeting_id === "string" && meta.meeting_id) {
            const language = meta.asr_language === "ja" || meta.asr_language === "en" ? meta.asr_language : undefined;
            return { lane: "meeting", meetingId: meta.meeting_id, ...(language ? { language } : {}), blobExt, resumeCount };
        }
        return { lane: "audio", blobExt, resumeCount };
    }
    // A retry that a restart cut off keeps its place in the retry budget.
    const retryCount = typeof meta.retry_count === "number" ? meta.retry_count : undefined;
    return { lane: "document", blobExt, resumeCount, ...(retryCount ? { retryCount } : {}) };
}

type DocumentJob = {
    tenant: string;
    product: Product;
    fileId: string;
    filename: string;
    kind: string;
    folder: string;
    /** Absent: the job reads the stored original when it runs (routes/ingest.ts QueuedDocumentJob). */
    bytes?: Buffer;
    blobExt: string;
};

/** The jobs themselves; routes/ owns them. */
export type ResumeLanes = {
    document(job: DocumentJob & { resumeCount: number; retryCount?: number }): void;
    retryDocument(job: DocumentJob & { retryCount: number }): void;
    audio(job: {
        tenant: string;
        product: Product;
        fileId: string;
        filename: string;
        bytes: Buffer;
        /** Set by the retry sweep: which try this is (the job restates it in the row). */
        retryCount?: number;
    }): Promise<void>;
    meeting(job: {
        tenant: string;
        product: Product;
        meetingId: string;
        recordingId: string;
        filename: string;
        bytes: Buffer;
        language?: "ja" | "en";
        retryCount?: number;
    }): Promise<void>;
};

export type ResumeReport = { found: number; resumed: number; failed: number; left: number };

// Imported lazily so lib/ never forms a load-time cycle with the route layer.
async function routeLanes(): Promise<ResumeLanes> {
    const [ingest, meetings] = await Promise.all([import("../routes/ingest.ts"), import("../routes/meetings.ts")]);
    return {
        document: ingest.resumeDocumentIngest,
        retryDocument: ingest.retryDocumentIngest,
        audio: ingest.resumeAudioIngest,
        meeting: meetings.resumeMeetingTranscription,
    };
}

/** The base URLs routes/ingest.ts and routes/meetings.ts call, with the same defaults. */
function serviceBase(service: "ingest" | "asr"): string {
    const url =
        service === "ingest"
            ? process.env.SHINRAI_INGEST_URL || "http://127.0.0.1:8209"
            : process.env.SHINRAI_ASR_URL || "http://127.0.0.1:8211";
    return url.replace(/\/+$/, "");
}

async function waitUntilAnswering(base: string, timeoutMs: number, pollMs: number): Promise<boolean> {
    const deadline = Date.now() + timeoutMs;
    let said = false;
    for (;;) {
        try {
            const r = await fetch(`${base}/health`, { signal: AbortSignal.timeout(3_000) });
            if (r.ok) return true;
        } catch {
            /* not up yet */
        }
        if (Date.now() >= deadline) {
            // eslint-disable-next-line no-console
            console.warn(`[resume] ${base} did not answer within ${Math.round(timeoutMs / 1000)}s; running the jobs anyway`);
            return false;
        }
        if (!said) {
            // eslint-disable-next-line no-console
            console.log(`[resume] waiting for ${base}/health before running interrupted jobs`);
            said = true;
        }
        await new Promise((r) => setTimeout(r, pollMs));
    }
}

/** Merge into a row's meta. The files table has no update; delete + insert keeps created_at. */
function patchMeta(row: InterruptedRow, patch: Record<string, unknown>): void {
    try {
        const h = openMirrorStore(row.tenant_id, row.product);
        const current = h.getFile(row.file_id);
        if (!current) return;
        let meta: Record<string, unknown> = {};
        try {
            meta = JSON.parse(current.meta || "{}") as Record<string, unknown>;
        } catch {
            meta = {};
        }
        h.deleteFile(row.file_id);
        h.insertFile({ ...current, meta: JSON.stringify({ ...meta, ...patch }) });
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[resume] could not update ${row.file_id}:`, err);
    }
}

const errorReason = (err: unknown) =>
    `interrupted by a restart; running it again failed: ${err instanceof Error ? err.message.slice(0, 150) : "unknown"}`;

type Runnable = { row: InterruptedRow; plan: Extract<ResumePlan, { blobExt: string }> };

/**
 * Find every row a restart left mid-job and deal with it. Resolves once the documents are queued and the
 * recordings have been transcribed (the documents finish in the queue afterwards).
 */
export async function resumeInterruptedJobs(opts: {
    /** When this process started: a row created after it has a job running here. */
    startedAt: string;
    lanes?: ResumeLanes;
    readyTimeoutMs?: number;
    readyPollMs?: number;
}): Promise<ResumeReport> {
    const report: ResumeReport = { found: 0, resumed: 0, failed: 0, left: 0 };
    let rows: InterruptedRow[];
    try {
        rows = listAllFilesWithStatus(IN_PROGRESS_STATUSES);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[resume] could not look for interrupted jobs:", err);
        return report;
    }
    report.found = rows.length;
    if (rows.length === 0) {
        // eslint-disable-next-line no-console
        console.log("[resume] no interrupted jobs");
        return report;
    }

    const documents: Runnable[] = [];
    const recordings: Runnable[] = [];
    for (const row of rows) {
        const plan = planResume(row, opts.startedAt);
        if (plan.lane === "leave") {
            report.left += 1;
        } else if (plan.lane === "fail") {
            patchMeta(row, { status: "failed", reason: plan.reason });
            report.failed += 1;
        } else if (!blobInfo(row.tenant_id, row.product, row.file_id, plan.blobExt)) {
            patchMeta(row, { status: "failed", reason: GONE });
            report.failed += 1;
        } else {
            (plan.lane === "document" ? documents : recordings).push({ row, plan });
            report.resumed += 1;
        }
    }
    // eslint-disable-next-line no-console
    console.log(
        `[resume] ${report.found} interrupted job(s): running ${documents.length} document(s) and ` +
            `${recordings.length} recording(s) again, ${report.failed} failed, ${report.left} still running`,
    );
    if (documents.length + recordings.length === 0) return report;

    const lanes = opts.lanes ?? (await routeLanes());
    const timeoutMs = opts.readyTimeoutMs ?? READY_TIMEOUT_MS;
    const pollMs = opts.readyPollMs ?? READY_POLL_MS;
    const bytesOf = ({ row, plan }: Runnable): Buffer | null => {
        const bytes = readBlob(row.tenant_id, row.product, row.file_id, plan.blobExt);
        if (bytes) return bytes;
        patchMeta(row, { status: "failed", reason: GONE }); // removed since the check above
        report.resumed -= 1;
        report.failed += 1;
        return null;
    };

    const runDocuments = async () => {
        if (documents.length === 0) return;
        await waitUntilAnswering(serviceBase("ingest"), timeoutMs, pollMs);
        for (const item of documents) {
            const { row, plan } = item;
            const bytes = bytesOf(item);
            if (!bytes) continue;
            // Queued again, not stuck at the stage the restart froze; the job restates the count as it goes.
            patchMeta(row, { status: "processing", resume_count: plan.resumeCount });
            try {
                lanes.document({
                    tenant: row.tenant_id,
                    product: row.product,
                    fileId: row.file_id,
                    filename: row.name,
                    kind: row.kind,
                    folder: row.folder,
                    bytes,
                    blobExt: plan.blobExt,
                    resumeCount: plan.resumeCount,
                    ...(plan.lane === "document" && plan.retryCount ? { retryCount: plan.retryCount } : {}),
                });
            } catch (err) {
                patchMeta(row, { status: "failed", reason: errorReason(err) });
            }
        }
    };

    const runRecordings = async () => {
        if (recordings.length === 0) return;
        await waitUntilAnswering(serviceBase("asr"), timeoutMs, pollMs);
        // One at a time: the transcriber takes one recording and answers a second with 503.
        for (const item of recordings) {
            const { row, plan } = item;
            const bytes = bytesOf(item);
            if (!bytes) continue;
            // Counted before it runs: a transcription that takes the process down must still be counted.
            patchMeta(row, { resume_count: plan.resumeCount });
            try {
                if (plan.lane === "meeting") {
                    await lanes.meeting({
                        tenant: row.tenant_id,
                        product: row.product,
                        meetingId: plan.meetingId,
                        recordingId: row.file_id,
                        filename: row.name,
                        bytes,
                        ...(plan.language ? { language: plan.language } : {}),
                    });
                } else {
                    await lanes.audio({
                        tenant: row.tenant_id,
                        product: row.product,
                        fileId: row.file_id,
                        filename: row.name,
                        bytes,
                    });
                }
            } catch (err) {
                patchMeta(row, { status: "failed", reason: errorReason(err) });
            }
        }
    };

    await Promise.all([runDocuments(), runRecordings()]);
    return report;
}

// Recordings go one at a time: the transcriber takes one and answers a second with 503, and a sweep that finds three due
// must not start three hour-long jobs at once. The sweep does not wait for them (a transcription takes minutes).
let recordingChain: Promise<void> = Promise.resolve();

function queueRecordingRetry(row: InterruptedRow, run: () => Promise<void>): void {
    recordingChain = recordingChain.then(run).catch((err) => {
        // The jobs record their own failures; this is a crash in the job itself.
        patchMeta(row, { status: "failed", retryable: false, reason: errorReason(err) });
    });
}

/**
 * The retry sweep. A document OR a recording that failed because a service was DOWN (the ingest job marks it `retryable`, with a
 * `retry_at`) is run again from its stored original once `retry_at` has passed; if it fails again the job sets the
 * next, longer wait. After MAX_RETRIES the row stays failed and its reason says it gave up. A file the parser could
 * not read is never retryable, so it is never retried.
 */
export async function retryFailedJobs(
    opts: { now?: number; lanes?: ResumeLanes } = {},
): Promise<{ retried: number; gave_up: number }> {
    const report = { retried: 0, gave_up: 0 };
    let rows: InterruptedRow[];
    try {
        rows = listAllRetryableFailedFiles();
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[retry] could not look for retryable documents:", err);
        return report;
    }
    const now = opts.now ?? Date.now();
    let lanes = opts.lanes ?? null;
    for (const row of rows) {
        let meta: Record<string, unknown>;
        try {
            meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
        } catch {
            continue;
        }
        if (typeof meta.retry_at === "string" && Date.parse(meta.retry_at) > now) continue;
        const tries = typeof meta.retry_count === "number" ? meta.retry_count : 0;
        const said = typeof meta.reason === "string" ? meta.reason.replace(/; retrying automatically$/, "") : "a service was unavailable";
        if (tries >= MAX_RETRIES) {
            patchMeta(row, {
                retryable: false,
                ocr_pending: false,
                reason: `${said}; gave up after ${tries} attempts, upload it again`,
            });
            report.gave_up += 1;
            continue;
        }
        const blobExt = typeof meta.blob_ext === "string" ? meta.blob_ext : "";
        const bytes = blobExt ? readBlob(row.tenant_id, row.product, row.file_id, blobExt) : null;
        if (!bytes) {
            patchMeta(row, { retryable: false, reason: `${said}; the stored original is missing, so upload it again` });
            report.gave_up += 1;
            continue;
        }
        lanes ??= await routeLanes();
        if (row.kind === "recording") {
            // A recording is run through ITS job — a meeting's or a Files audio file's — not the document queue.
            // Claimed before it runs, so the next sweep cannot start the same retry twice.
            patchMeta(row, { status: "transcribing", retryable: false, retry_count: tries + 1 });
            const language = meta.asr_language === "ja" || meta.asr_language === "en" ? meta.asr_language : undefined;
            const meetingId = typeof meta.meeting_id === "string" ? meta.meeting_id : "";
            const run = meetingId
                ? () =>
                      lanes!.meeting({
                          tenant: row.tenant_id,
                          product: row.product,
                          meetingId,
                          recordingId: row.file_id,
                          filename: row.name,
                          bytes,
                          ...(language ? { language } : {}),
                          retryCount: tries + 1,
                      })
                : () =>
                      lanes!.audio({
                          tenant: row.tenant_id,
                          product: row.product,
                          fileId: row.file_id,
                          filename: row.name,
                          bytes,
                          retryCount: tries + 1,
                      });
            queueRecordingRetry(row, run);
            report.retried += 1;
            continue;
        }
        // Claimed before it runs, so the next sweep cannot start the same retry twice.
        patchMeta(row, { status: "processing", retryable: false, ocr_pending: false, retry_count: tries + 1 });
        try {
            lanes.retryDocument({
                tenant: row.tenant_id,
                product: row.product,
                fileId: row.file_id,
                filename: row.name,
                kind: row.kind,
                folder: row.folder,
                bytes,
                blobExt,
                retryCount: tries + 1,
            });
            report.retried += 1;
        } catch (err) {
            patchMeta(row, { status: "failed", retryable: false, reason: errorReason(err) });
        }
    }
    if (report.retried + report.gave_up > 0) {
        // eslint-disable-next-line no-console
        console.log(`[retry] ${report.retried} job(s) retried (documents and recordings), ${report.gave_up} given up`);
    }
    return report;
}

/**
 * Startup hook (server.ts): resume what a restart cut off, shortly after start, then run the retry sweep every
 * five minutes. `startedAt` must be taken when the process starts, before anything can create a row. Returns
 * false when switched off (SHINRAI_RESUME_INTERRUPTED=0 turns off both).
 */
export function scheduleInterruptedJobRecovery(startedAt: string, env: NodeJS.ProcessEnv = process.env): boolean {
    if (env.SHINRAI_RESUME_INTERRUPTED === "0") {
        // eslint-disable-next-line no-console
        console.log("[resume] off (SHINRAI_RESUME_INTERRUPTED=0): interrupted and failed jobs are not run again");
        return false;
    }
    const timer = setTimeout(() => {
        resumeInterruptedJobs({ startedAt }).catch((err) => {
            // eslint-disable-next-line no-console
            console.warn("[resume] recovery failed:", err);
        });
    }, START_DELAY_MS);
    timer.unref?.();
    const sweep = setInterval(() => {
        retryFailedJobs().catch((err) => {
            // eslint-disable-next-line no-console
            console.warn("[retry] sweep failed:", err);
        });
    }, RETRY_SWEEP_MS);
    sweep.unref?.();
    // The Brain holds every document Files calls indexed (lib/brainReconcile.ts): a little after start, then every 30 min.
    const reconcile = () =>
        reconcileBrainOnce().catch((err) => {
            // eslint-disable-next-line no-console
            console.warn("[brain-check] pass failed:", err);
        });
    const first = setTimeout(reconcile, BRAIN_CHECK_DELAY_MS);
    first.unref?.();
    const again = setInterval(reconcile, RECONCILE_EVERY_MS);
    again.unref?.();
    return true;
}

const BRAIN_CHECK_DELAY_MS = 120_000;

/**
 * One reconcile pass over every `done` file of both planes, wired to the real Brain, store and reading queue. A missing
 * document is sent through the retry lane — the same job "Read again" starts.
 */
export async function reconcileBrainOnce(): Promise<ReconcileReport> {
    const [ingest, lanes] = await Promise.all([import("../routes/ingest.ts"), routeLanes()]);
    const report = await reconcileBrainDocuments(listAllFilesWithStatus(["done"]), {
        inBrain: documentInBrain,
        hasBrain: (product) => brainBaseUrl(product) !== null,
        hasOriginal: (row, ext) => blobInfo(row.tenant_id, row.product, row.file_id, ext) !== null,
        isSpam: (row) => ingest.fromSpamMail(openMirrorStore(row.tenant_id, row.product), row.file_id),
        supported: ingest.isSupportedDocumentName,
        patchMeta: (row, patch) => patchMeta(row, patch),
        reread: (row, blobExt) =>
            lanes.retryDocument({
                tenant: row.tenant_id,
                product: row.product,
                fileId: row.file_id,
                filename: row.name,
                kind: row.kind,
                folder: row.folder,
                blobExt,
                retryCount: 0,
            }),
        now: () => Date.now(),
    });
    if (report.reread + report.spam + report.no_original > 0 || report.stopped) {
        // eslint-disable-next-line no-console
        console.log(
            `[brain-check] ${report.checked} checked, ${report.present} in the Brain, ${report.reread} sent to be read again, ` +
                `${report.spam} spam, ${report.no_original} without an original${report.stopped ? " — stopped: the Brain did not answer" : ""}`,
        );
    }
    return report;
}
