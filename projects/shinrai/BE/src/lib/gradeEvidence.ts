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
 * ADVISORY, NEVER A GATE: an unverified item is surfaced, never auto-rejected.
 * The human gate stays the only authority (ADR-0004) — same doctrine as the
 * self-consistency check next door in consistency.ts.
 */
import { getDb } from "../db/shinraiDb.ts";
import { mergeApprovalMeta } from "./approvalMeta.ts";
import { documentText } from "./gbrainClient.ts";
import { parseGradesheet, verifyGradesheet, type GradesheetVerdict } from "./gradesheet.ts";
import { isLocalFirst } from "./localFirst/config.ts";
import { openLocalChatStore } from "./localFirst/chats.ts";
import type { Product } from "./product.ts";

/** What lands in the draft's meta under `evidence`. */
export interface GradeEvidenceMeta {
    /** "ok" — every item evidenced · "review" — some item was not · "unreadable"
     *  — the submission itself could not be read, so nothing could be checked. */
    state: "ok" | "review" | "unreadable";
    submission_id: string;
    items?: number;
    verified?: number;
    /** question_ids whose evidence did not check out, with the reason. */
    flagged?: { question_id: string; evidence: string }[];
    awarded_total?: number;
    max_total?: number;
    bounds_ok?: boolean;
    score_matches_items?: boolean | null;
    clarify_codes?: string[];
}

function handleFor(tenant: string, product: Product) {
    return isLocalFirst() ? openLocalChatStore(tenant, product) : getDb().open(tenant, product);
}

function metaFrom(submissionId: string, verdict: GradesheetVerdict): GradeEvidenceMeta {
    return {
        state: verdict.flagged.length === 0 && verdict.items > 0 ? "ok" : "review",
        submission_id: submissionId,
        items: verdict.items,
        verified: verdict.verified,
        flagged: verdict.flagged.map((f) => ({ question_id: f.question_id, evidence: f.evidence })),
        awarded_total: verdict.awarded_total,
        max_total: verdict.max_total,
        bounds_ok: verdict.bounds_ok,
        score_matches_items: verdict.score_matches_items,
        clarify_codes: verdict.clarify_codes,
    };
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
        let text = "";
        try {
            text = await documentText(tenant, product, submissionId);
        } catch {
            text = "";
        }
        let meta: GradeEvidenceMeta;
        if (!text.trim()) {
            // We could not read the work, so we cannot stand behind ANY item.
            // Say exactly that rather than reporting zero problems.
            meta = { state: "unreadable", submission_id: submissionId };
        } else {
            const items = parseGradesheet(body.per_question_json);
            const headline = Number(body.score);
            meta = metaFrom(
                submissionId,
                verifyGradesheet(items, text, Number.isFinite(headline) ? headline : null),
            );
        }
        try {
            mergeApprovalMeta(handleFor(tenant, product), draftId, { evidence: meta });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[grade-evidence] meta write failed:", err);
        }
    })();
}
