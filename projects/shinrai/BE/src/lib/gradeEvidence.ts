/**
 * gradeEvidence.ts — verify a grade draft's evidence against the actual submission (E1.2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * When a `grading_commit` draft is minted, this fetches the text of the
 * submission it claims to grade and checks every per-question quote LITERALLY
 * OCCURS in it. The verdict rides the draft's advisory meta so the teacher sees,
 * at the seal, which items are evidenced and which are the model's word alone.
 *
 * WHY HERE AND NOT IN THE AGENT: the agent wrote the quotes. A writer cannot be
 * its own auditor — "the model may direct attention, it may never supply facts"
 * (docs/ACTION-LAYER.md §4). Verification is deterministic, ours, and runs on
 * the stored document, not on anything the model said about it.
 *
 * Indexed GBrain text is preferred. When that is empty (handwritten scans often
 * index zero chunks), re-parse the original blob through the ingest sidecar and
 * verify against that OCR. Still empty → `unreadable`. Never send quotes back
 * to the genius that wrote them.
 *
 * ADVISORY, NEVER A GATE: an unverified item is surfaced, never auto-rejected.
 * The human gate stays the only authority (ADR-0004) — same doctrine as the
 * self-consistency check next door in consistency.ts.
 */
import { getDb } from "../db/shinraiDb.ts";
import { mergeApprovalMeta } from "./approvalMeta.ts";
import { toBrainIndexChunk } from "./brainIndexChunk.ts";
import { readBlob } from "./blobStore.ts";
import { moatSecret, verifyApprovalToken } from "./moat.ts";
import { documentText } from "./gbrainClient.ts";
import { parseGradesheet, verifyGradesheet, type GradesheetVerdict } from "./gradesheet.ts";
import { isLocalFirst } from "./localFirst/config.ts";
import { localFileBytes, openLocalChatStore, openMirrorStore } from "./localFirst/index.ts";
import type { Product } from "./product.ts";

const SIDECAR_TIMEOUT_MS = Number(process.env.SHINRAI_GRADE_EVIDENCE_INGEST_TIMEOUT_MS) || 180_000;

/** What lands in the draft's meta under `evidence`. */
export interface GradeEvidenceMeta {
    /** "ok" — every item evidenced verbatim · "ok_near" — every item evidenced,
     *  some only within the OCR-divergence budget (§3.1 tolerant tier; the
     *  teacher inspects those spans) · "review" — some item was NOT evidenced ·
     *  "unreadable" — the submission itself could not be read. */
    state: "ok" | "ok_near" | "review" | "unreadable";
    submission_id: string;
    items?: number;
    verified?: number;
    /** Items that matched within the OCR-divergence budget (§3.1). */
    near?: number;
    /** question_ids whose evidence did not check out, with the reason.
     *  `near` rows also carry the best-matching submission span. */
    flagged?: { question_id: string; evidence: string; near_span?: string }[];
    awarded_total?: number;
    max_total?: number;
    bounds_ok?: boolean;
    score_matches_items?: boolean | null;
    clarify_codes?: string[];
    /**
     * Another PENDING grade draft already exists for this same submission.
     *
     * Approval drafts are BE-persisted, so a long session compressing an
     * approval frame out of the model's context loses nothing real — the draft
     * still exists and still lands. What it CAN cause is the model forgetting
     * it already graded a sheet and minting a second time, which in a 30-sheet
     * batch means one student silently gets two grades and the teacher seals
     * whichever they happen to read. Detecting it here is deterministic and
     * needs no model.
     */
    duplicate_of?: string[];
}

function handleFor(tenant: string, product: Product) {
    return isLocalFirst() ? openLocalChatStore(tenant, product) : getDb().open(tenant, product);
}

/**
 * submission_id of a pending grading draft, from its VERIFIED body.
 *
 * Not from the title. The title happens to contain it today, but deriving a
 * fact by scraping a display string is exactly what made the consistency check
 * silently no-op when title_of changed (E1.6). Verifying is a read here — it
 * never authorizes anything, and landing re-verifies independently.
 */
function submissionIdOf(token: string, secret: string): string | null {
    const verdict = verifyApprovalToken(token, secret);
    if (!verdict.ok || verdict.payload === undefined) return null;
    const raw = verdict.payload["body"];
    if (typeof raw !== "string") return null;
    try {
        const parsed = JSON.parse(raw) as Record<string, unknown>;
        const id = parsed.submission_id;
        return typeof id === "string" && id.trim() !== "" ? id.trim() : null;
    } catch {
        return null;
    }
}

function sidecarUrl(): string {
    return (process.env.SHINRAI_INGEST_URL || "http://127.0.0.1:8209").replace(/\/+$/, "");
}

function blobExtFromMeta(metaRaw: string | undefined, name: string): string | null {
    try {
        const meta = JSON.parse(metaRaw || "{}") as { blob_ext?: string };
        if (typeof meta.blob_ext === "string" && meta.blob_ext) return meta.blob_ext;
    } catch {
        /* ignore */
    }
    const m = /(\.[a-z0-9]{1,8})$/i.exec(name);
    return m ? m[1].toLowerCase() : null;
}

/** Concatenate ingest sidecar chunks the same way GBrain indexing reads them. */
export function plainTextFromIngestChunks(chunks: unknown[]): string {
    const parts: string[] = [];
    for (const [i, chunk] of chunks.entries()) {
        const o = (chunk ?? {}) as Record<string, unknown>;
        const row = toBrainIndexChunk(o, i, null);
        if (row?.content.trim()) parts.push(row.content);
    }
    return parts.join("\n");
}

/** Indexed Brain text wins; sidecar OCR is only the empty-index fallback. */
export function resolveSubmissionText(indexed: string, sidecar: string): string {
    const a = indexed.trim();
    if (a) return a;
    return sidecar.trim();
}

/**
 * Evidence verdict from already-loaded submission text.
 *
 * Empty text → `unreadable` (cannot stand behind any item). Non-empty text
 * always runs `verifyGradesheet` so a missing quote is `review`, not unread.
 */
export function evidenceMetaFromText(
    submissionId: string,
    text: string,
    body: Record<string, string>,
): GradeEvidenceMeta {
    if (!text.trim()) {
        return { state: "unreadable", submission_id: submissionId };
    }
    const items = parseGradesheet(body.per_question_json);
    const headline = Number(body.score);
    return metaFrom(
        submissionId,
        verifyGradesheet(items, text, Number.isFinite(headline) ? headline : null),
    );
}

function loadSubmissionBlob(
    tenant: string,
    product: Product,
    documentId: string,
): { bytes: Buffer; filename: string } | null {
    try {
        const handle = openMirrorStore(tenant, product);
        const row = handle.getFile(documentId);
        if (!row) return null;
        const filename = row.name || `${documentId}.bin`;
        let bytes: Buffer | null = null;
        if (isLocalFirst()) {
            bytes = localFileBytes(tenant, product, row)?.bytes ?? null;
        } else {
            const ext = blobExtFromMeta(row.meta, row.name);
            bytes = ext ? readBlob(tenant, product, documentId, ext) : null;
        }
        if (!bytes?.length) return null;
        return { bytes, filename };
    } catch {
        return null;
    }
}

async function sidecarParseText(
    tenant: string,
    product: Product,
    bytes: Buffer,
    filename: string,
): Promise<string> {
    try {
        const form = new FormData();
        form.set("tenant_id", tenant);
        form.set("product", product);
        form.set("file", new Blob([new Uint8Array(bytes)]), filename);
        const r = await fetch(`${sidecarUrl()}/ingest`, {
            method: "POST",
            body: form,
            signal: AbortSignal.timeout(SIDECAR_TIMEOUT_MS),
        });
        if (!r.ok) return "";
        const parsed = (await r.json()) as { chunks?: unknown[] };
        return plainTextFromIngestChunks(Array.isArray(parsed.chunks) ? parsed.chunks : []);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[grade-evidence] sidecar parse failed:", err);
        return "";
    }
}

function metaFrom(submissionId: string, verdict: GradesheetVerdict): GradeEvidenceMeta {
    // ok       — every item verbatim.
    // ok_near  — every flag is the tolerant tier (§3.1): nothing unevidenced,
    //            but the teacher should inspect the divergent spans.
    // review   — at least one item is genuinely unevidenced (or the sheet is
    //            empty — a score with no showable working).
    const state: GradeEvidenceMeta["state"] =
        verdict.items > 0 && verdict.flagged.length === 0
            ? "ok"
            : verdict.items > 0 && verdict.flagged.every((f) => f.evidence === "near")
              ? "ok_near"
              : "review";
    return {
        state,
        submission_id: submissionId,
        items: verdict.items,
        verified: verdict.verified,
        near: verdict.near,
        flagged: verdict.flagged.map((f) => ({
            question_id: f.question_id,
            evidence: f.evidence,
            ...(f.near_span ? { near_span: f.near_span } : {}),
        })),
        awarded_total: verdict.awarded_total,
        max_total: verdict.max_total,
        bounds_ok: verdict.bounds_ok,
        score_matches_items: verdict.score_matches_items,
        clarify_codes: verdict.clarify_codes,
    };
}

/** Indexed Brain text, with ingest-sidecar OCR as the empty-index fallback. */
export async function filePlainText(
    tenant: string,
    product: Product,
    fileId: string,
): Promise<string> {
    let indexed = "";
    try {
        indexed = await documentText(tenant, product, fileId);
    } catch {
        indexed = "";
    }
    let sidecar = "";
    if (!indexed.trim()) {
        const blob = loadSubmissionBlob(tenant, product, fileId);
        if (blob) sidecar = await sidecarParseText(tenant, product, blob.bytes, blob.filename);
    }
    return resolveSubmissionText(indexed, sidecar);
}

/**
 * Fire-and-forget: attach an evidence verdict to a grading draft.
 *
 * `body` is the draft's structured payload (already parsed by the caller from
 * the verified token body) — we read `submission_id`, `per_question_json` and
 * `score` from it. A draft with no per-question sheet still gets a verdict:
 * `review` with zero items, which is the honest reading of "a score with no
 * showable working".
 */
export function checkGradeEvidence(opts: {
    tenant: string;
    product: Product;
    draftId: string;
    body: Record<string, string>;
}): void {
    const { tenant, product, draftId, body } = opts;
    const submissionId = (body.submission_id ?? "").trim();
    if (!submissionId) return;

    void (async () => {
        const text = await filePlainText(tenant, product, submissionId);
        const meta: GradeEvidenceMeta = evidenceMetaFromText(submissionId, text, body);
        try {
            const store = handleFor(tenant, product);
            // Other PENDING drafts grading the SAME submission — read from the
            // store, never from the model's recollection of what it minted.
            const secret = moatSecret();
            if (secret !== null) {
                const dupes = store
                    .listDrafts("pending")
                    .filter(
                        (d) =>
                            d.draft_id !== draftId &&
                            d.action_kind === "grading_commit" &&
                            submissionIdOf(d.token, secret) === submissionId,
                    )
                    .map((d) => d.draft_id);
                if (dupes.length > 0) meta.duplicate_of = dupes;
            }
            mergeApprovalMeta(store, draftId, { evidence: meta });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[grade-evidence] meta write failed:", err);
        }
    })();
}
