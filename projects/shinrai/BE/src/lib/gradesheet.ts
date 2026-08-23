/**
 * gradesheet.ts — the reviewable grade representation + its evidence guard (E1.1/E1.2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * THE HITL PIVOT, Education side. Factory stopped generating CAD straight from a
 * drawing: it extracts a structured representation, a human reviews and corrects
 * every element, and output is produced ONLY from the validated version
 * (docs/planning/hitl-architecture.md, founder directive 2026-07-22). Grading is
 * the same shape — a score alone is not reviewable, a gradesheet is.
 *
 * THE EVIDENCE CONTRACT, adopted verbatim in spirit from the Action layer
 * (docs/ACTION-LAYER.md §4): *the model may direct attention, it may never
 * supply facts.* Every awarded or deducted point must quote the submission, and
 * the quote is verified to LITERALLY OCCUR — by us, deterministically, never by
 * the model that wrote it. A grade is the one output in this product that lands
 * on a real person, so an unprovable one is surfaced to the teacher, never
 * silently trusted.
 *
 * This module is PURE: parsing + verification only. It never scores, never calls
 * a model, and never decides an outcome — the teacher does that at the seal.
 */
import { quoteOccursIn } from "./actions/reasoning.ts";
// ONE parser, shared with the cockpit (D-003): the evidence verdict below is
// keyed by the id it resolves, so a second implementation could silently hide
// a flag. Re-exported so existing importers of this module are unaffected.
export { parseGradesheet, type GradeItem } from "../../../shared/educationContract.ts";
import { parseGradesheet, type GradeItem } from "../../../shared/educationContract.ts";

/**
 * Evidence floor for graded answers. Far below the Action layer's prose default
 * of 12 because a correct answer is often tiny — "毎月25日です" (7), "x = 3" (5).
 * Anything shorter than this cannot be checked meaningfully, so it is reported
 * `unverifiable` (a flag for the teacher), never `verified`.
 */
export const MIN_QUOTE_CHARS_SHORT_ANSWER = 4;



export type EvidenceState = "verified" | "not_found" | "too_short" | "absent";

export interface GradeItemVerdict {
    question_id: string;
    evidence: EvidenceState;
    /** The verified span, when it checked out. */
    quote?: string;
}

export interface GradesheetVerdict {
    items: number;
    verified: number;
    /** Items whose evidence did not check out — the teacher's review agenda. */
    flagged: GradeItemVerdict[];
    awarded_total: number;
    max_total: number;
    /** Every item's award within [0, max]. */
    bounds_ok: boolean;
    /** The headline score equals the sum of the items (when a score was given). */
    score_matches_items: boolean | null;
    /** Items carrying an explicit clarify_code. */
    clarify_codes: string[];
}

/**
 * Verify a gradesheet against the submission text it claims to grade.
 *
 * Every item is classified, never dropped — the teacher must see the whole sheet
 * including the parts we could not stand behind. `flagged` is the review agenda.
 * `headlineScore` (the mint's `score`) is cross-checked against the item sum:
 * a sheet whose parts do not add up to its total is exactly the arithmetic slip
 * a human should catch, and a machine can catch for free.
 */
export function verifyGradesheet(
    items: GradeItem[],
    submissionText: string,
    headlineScore?: number | null,
): GradesheetVerdict {
    const flagged: GradeItemVerdict[] = [];
    let verified = 0;
    let awarded_total = 0;
    let max_total = 0;
    let bounds_ok = true;
    const clarify_codes: string[] = [];

    for (const item of items) {
        awarded_total += item.awarded;
        max_total += item.max;
        if (item.awarded < 0 || item.awarded > item.max || item.max < 0) bounds_ok = false;
        if (item.clarify_code) clarify_codes.push(item.clarify_code);

        const raw = item.evidence_quote;
        if (!raw) {
            flagged.push({ question_id: item.question_id, evidence: "absent" });
            continue;
        }
        if (raw.replace(/\s+/g, " ").trim().length < MIN_QUOTE_CHARS_SHORT_ANSWER) {
            flagged.push({ question_id: item.question_id, evidence: "too_short" });
            continue;
        }
        const hit = quoteOccursIn(raw, submissionText, MIN_QUOTE_CHARS_SHORT_ANSWER);
        if (hit === null) {
            // The quote does not occur in the work. This is the fabrication case
            // the whole contract exists to catch.
            flagged.push({ question_id: item.question_id, evidence: "not_found" });
            continue;
        }
        verified += 1;
    }

    const score_matches_items =
        typeof headlineScore === "number" && Number.isFinite(headlineScore) && items.length > 0
            ? Math.abs(headlineScore - awarded_total) < 1e-9
            : null;

    return {
        items: items.length,
        verified,
        flagged,
        awarded_total,
        max_total,
        bounds_ok,
        score_matches_items,
        clarify_codes: [...new Set(clarify_codes)],
    };
}
