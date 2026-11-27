/**
 * brainReconcile.ts — a document Files calls indexed is in the Brain, or it is read again.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A file row says `done` with `chunks_indexed` once the Brain accepted it, and nothing ever looked again. On 2026-11-27
 * 26 such documents were in no index at all — the user's own uploads from August (résumé, job descriptions, reports, the
 * Japanese test PDFs) indexed into the Brain of an earlier deployment, before this one's index existed. The Assistant
 * could not find them, and the Files preview still showed their text (it falls back to the row's own copy), so nothing
 * said they were missing.
 *
 * This asks the Brain, document by document, whether it holds each `done` document that had text (gbrainClient
 * documentInBrain), and runs a missing one again from its stored original through the normal reading job. "Cannot tell"
 * (Brain away, any error) stops the pass: an outage must never look like every document vanished. A document taken out
 * because the email it came with was judged spam is not read back in; its row now says so instead of "done".
 */
import type { FileRow } from "../types/shinraiDb.d.ts";
import type { Product } from "./product.ts";

/** Kinds that are not documents in Files (their Brain copies are kept by their own jobs). */
const NOT_DOCUMENTS = new Set(["recording", "transcript", "minutes", "submission"]);
/** A document found in the Brain is not asked about again for this long (per process). */
export const RECHECK_AFTER_MS = 24 * 3600_000;
/** How often the pass runs, after the first one shortly after start (a document found is not asked about again for a day). */
export const RECONCILE_EVERY_MS = 30 * 60_000;
/**
 * Documents sent back to be read in one pass. Live 2026-11-27 the first pass sent 24 at once: the reading queue runs up to
 * four, each sends its pages to OCR two at a time, the box's three OCR processes fell behind, pages timed out, and those
 * documents were read without their image pages (read again later, but the burst was ours). A few per pass, every 30 min.
 */
export const MAX_REREADS_PER_PASS = 8;

export const SPAM_REASON = "not kept in the Brain: the email it came with was judged spam";

export interface ReconcileDeps {
    /** true / false, or null when the Brain cannot say. */
    inBrain(tenant: string, product: Product, documentId: string): Promise<boolean | null>;
    hasBrain(product: Product): boolean;
    hasOriginal(row: FileRow, blobExt: string): boolean;
    isSpam(row: FileRow): boolean;
    supported(name: string): boolean;
    patchMeta(row: FileRow, patch: Record<string, unknown>): void;
    reread(row: FileRow, blobExt: string): void;
    now(): number;
}

export interface ReconcileReport {
    checked: number;
    present: number;
    reread: number;
    spam: number;
    no_original: number;
    /** The pass stopped because the Brain could not answer. */
    stopped: boolean;
}

/** When each document was last found in the Brain (process memory: a restart asks again, once). */
const lastSeen = new Map<string, number>();

export function forgetReconcileMemory(): void {
    lastSeen.clear();
}

function metaOf(row: FileRow): Record<string, unknown> {
    try {
        const m = JSON.parse(row.meta || "{}") as unknown;
        return m && typeof m === "object" && !Array.isArray(m) ? (m as Record<string, unknown>) : {};
    } catch {
        return {};
    }
}

/** A row this pass looks at: a document, read, that held text, with an original to read again. Pure. */
export function reconcilable(row: FileRow, meta: Record<string, unknown>, supported: (name: string) => boolean): string | null {
    if (NOT_DOCUMENTS.has(row.kind)) return null;
    if (meta.status !== "done") return null;
    if (!(typeof meta.chunks_indexed === "number" && meta.chunks_indexed > 0)) return null;
    if (typeof meta.blob_ext !== "string" || meta.blob_ext === "") return null;
    if (!supported(row.name)) return null;
    return meta.blob_ext;
}

/**
 * One pass over `rows` (newest first). Never throws; returns what it did.
 */
export async function reconcileBrainDocuments(rows: readonly FileRow[], deps: ReconcileDeps): Promise<ReconcileReport> {
    const report: ReconcileReport = { checked: 0, present: 0, reread: 0, spam: 0, no_original: 0, stopped: false };
    const now = deps.now();
    const ordered = [...rows].sort((a, b) => b.created_at.localeCompare(a.created_at));
    for (const row of ordered) {
        if (report.reread >= MAX_REREADS_PER_PASS) break;
        const meta = metaOf(row);
        const blobExt = reconcilable(row, meta, deps.supported);
        if (blobExt === null || !deps.hasBrain(row.product)) continue;
        const key = `${row.tenant_id}\u0000${row.product}\u0000${row.file_id}`;
        const seen = lastSeen.get(key);
        if (seen !== undefined && now - seen < RECHECK_AFTER_MS) continue;
        let held: boolean | null;
        try {
            held = await deps.inBrain(row.tenant_id, row.product, row.file_id);
        } catch {
            held = null;
        }
        report.checked += 1;
        if (held === null) {
            report.stopped = true;
            break;
        }
        if (held) {
            report.present += 1;
            lastSeen.set(key, now);
            continue;
        }
        if (deps.isSpam(row)) {
            deps.patchMeta(row, { status: "failed", retryable: false, reason: SPAM_REASON });
            report.spam += 1;
            continue;
        }
        if (!deps.hasOriginal(row, blobExt)) {
            deps.patchMeta(row, { status: "failed", retryable: false, reason: "not in the Brain, and the stored original is gone — upload it again" });
            report.no_original += 1;
            continue;
        }
        // Claimed before it runs, as the retry sweep claims its rows, so the next pass cannot send it twice.
        deps.patchMeta(row, { status: "processing", retryable: false, ocr_pending: false, reread_reason: "not found in the Brain" });
        deps.reread(row, blobExt);
        report.reread += 1;
    }
    return report;
}
