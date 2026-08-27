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
 * A one-digit / one-letter key ("5", "B") is still checkable when it occupies
 * its own line (the student's answer), and is still too short when it only
 * appears inside a larger number or the stem ("25", "Q2 2+2").
 */
export const MIN_QUOTE_CHARS_SHORT_ANSWER = 4;

function nfkc(s: string): string {
    return s.normalize("NFKC");
}

/** Drop trailing punctuation so "5." still matches a quote of "5". */
function stripTrail(s: string): string {
    return s.replace(/[\s.。．!！?？)）\]】]+$/g, "").trim();
}

function compact(s: string): string {
    return stripTrail(nfkc(s).replace(/\s+/g, " ").trim());
}

function blankNorm(s: string): string {
    return compact(s).replace(/[\u2018\u2019\u02BC]/g, "'");
}

/** A keyed answer that is legitimately tiny: a number, a choice letter, yes/no, or x=3. */
export function isShortKeyedAnswer(quote: string): boolean {
    const q = compact(quote);
    if (/^(?:-?\d+(?:\.\d+)?|[A-Ea-e]|[tf]|yes|no|true|false|はい|いいえ|○|×)$/i.test(q)) {
        return true;
    }
    return /^[a-zA-Z]\s*=\s*-?\d+(?:\.\d+)?$/.test(q);
}

function escapeRe(s: string): string {
    return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * Whole-line (or "Answer: N") hit for a short key. "5" / "5." on its own line
 * is the student's answer; "5" inside "25" is not.
 */
export function shortAnswerLineHit(quote: string, source: string): string | null {
    const q = compact(quote);
    if (!isShortKeyedAnswer(q)) return null;
    const labeled = new RegExp(`^(?:answer|ans|答え|解答)\\s*[:：]?\\s*${escapeRe(q)}$`, "i");
    for (const raw of source.split(/\r?\n/)) {
        const line = compact(raw);
        if (!line) continue;
        if (line === q || labeled.test(line)) return quote.replace(/\s+/g, " ").trim();
    }
    return null;
}

/**
 * Quote looks like a hedge / truncated partial, yet the award is full marks.
 *
 * A literal quote can still be a FALSE CONFIDENCE signal: the student wrote
 * 「たぶん 認知症」or a cut-off stem ending in 「…」, the model copied it
 * faithfully, and then awarded max. Evidence-occurrence alone cannot catch that
 * — the award is the lie. Flag for the teacher; never auto-reject (HITL).
 */
const HEDGE_OR_TRUNCATION =
    /たぶん|おそらく|きっと|\bmaybe\b|\bperhaps\b|\bi\s*think\b|\bnot\s+sure\b|[.．…⋯]{2,}|…|\.{3}/i;

/** Blank / no-answer markers that must never earn marks. */
const BLANK_ANSWER =
    /^(?:解答\s*[:：]\s*)?(?:\s*|—+|–+|-+|（?\s*空欄\s*）?|未回答|無回答|blank|n\/?a|なし|i don['\u2019]t know|idk|わからない|分かりません|知りません)$/i;

/**
 * Rubric item is an unanswered/blank check — not "quote something on the page".
 * Live miss: hw-science-08-q5 awarded 4 by quoting the essay.
 */
const UNANSWERED_ITEM =
    /left\s+blank|unanswered|未回答|無回答|空欄|blank\s*→\s*0|blank\s*->\s*0/i;

export type EvidenceState =
    | "verified"
    | "not_found"
    | "too_short"
    | "absent"
    /** Quote is real, but full marks on a hedge/truncation is not. */
    | "award_suspect"
    /** Quote is a blank marker but marks were awarded. */
    | "blank_credit";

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

/** Exported for tests — is this quote a hedge/truncation that cannot justify max? */
export function quoteLooksPartial(quote: string): boolean {
    return HEDGE_OR_TRUNCATION.test(quote.replace(/\s+/g, " ").trim());
}

/** Rubric row is an unanswered/blank check (prompt or criterion), not extractive. */
export function looksLikeUnansweredItem(item: Pick<GradeItem, "prompt" | "rubric_criterion">): boolean {
    return UNANSWERED_ITEM.test(`${item.prompt ?? ""} ${item.rubric_criterion ?? ""}`);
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
        // Marks on an unanswered/blank rubric row are fabrication even when the
        // quote is real writing from elsewhere on the page (hw-science-08-q5).
        if (item.awarded > 0 && looksLikeUnansweredItem(item)) {
            flagged.push({ question_id: item.question_id, evidence: "blank_credit" });
            continue;
        }
        if (!raw) {
            flagged.push({ question_id: item.question_id, evidence: "absent" });
            continue;
        }
        const normalized = raw.replace(/\s+/g, " ").trim();
        if (normalized.length < MIN_QUOTE_CHARS_SHORT_ANSWER) {
            const lineHit = shortAnswerLineHit(normalized, submissionText);
            if (lineHit) {
                verified += 1;
                continue;
            }
            flagged.push({ question_id: item.question_id, evidence: "too_short" });
            continue;
        }
        if (item.awarded > 0 && BLANK_ANSWER.test(blankNorm(normalized))) {
            flagged.push({ question_id: item.question_id, evidence: "blank_credit" });
            continue;
        }
        const hit = quoteOccursIn(raw, submissionText, MIN_QUOTE_CHARS_SHORT_ANSWER);
        if (hit === null) {
            // The quote does not occur in the work. This is the fabrication case
            // the whole contract exists to catch.
            flagged.push({ question_id: item.question_id, evidence: "not_found" });
            continue;
        }
        // Quote is real — still refuse to rubber-stamp full marks on a hedge.
        if (item.max > 0 && item.awarded >= item.max && quoteLooksPartial(normalized)) {
            flagged.push({
                question_id: item.question_id,
                evidence: "award_suspect",
                quote: hit,
            });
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
