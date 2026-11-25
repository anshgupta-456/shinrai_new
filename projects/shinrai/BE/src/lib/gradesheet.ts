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
import { quoteOccursIn, undoFenceDefang } from "./actions/reasoning.ts";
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
    // A quote read through a fence carries ‹‹‹ / ››› for <<< / >>> (reasoning.ts undoFenceDefang).
    return stripTrail(undoFenceDefang(nfkc(s)).replace(/\s+/g, " ").trim());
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
    | "blank_credit"
    /**
     * Tolerant tier (§3.1, education-improvement-plan-2026-08-28): the quote does
     * not occur VERBATIM, but a span of the submission matches it within an OCR-
     * divergence budget. Handwritten sheets read by two engines (Paddle for the
     * submission text, the vision model for the quote) legitimately disagree on
     * single characters; without this tier 100 % of handwritten sheets flagged
     * `review` and the signal meant nothing. `near` is advisory like everything
     * else — the teacher sees BOTH strings and decides. Digits are never fuzzy:
     * a quote and span whose digit sequences differ can never be `near`.
     */
    | "near";

export interface GradeItemVerdict {
    question_id: string;
    evidence: EvidenceState;
    /** The verified span, when it checked out. */
    quote?: string;
    /** `near` only: the best-matching span from the submission, for the teacher. */
    near_span?: string;
}

export interface GradesheetVerdict {
    items: number;
    verified: number;
    /** Items that matched within the OCR-divergence budget (subset of `flagged`). */
    near: number;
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

/* ------------------------------------------------------------------------- *
 * Tolerant near-matching (§3.1). Pure, deterministic, bounded.
 * ------------------------------------------------------------------------- */

/** Char-bigram Dice floor for quotes containing CJK. */
export const NEAR_BIGRAM_MIN = 0.8;
/** Token-Jaccard floor for spaced (EN) quotes of ≥3 tokens. */
export const NEAR_JACCARD_MIN = 0.85;
/** Never scan more source than this (normalized chars). */
const NEAR_SOURCE_CAP = 200_000;
/** Never near-match a quote longer than this (edit distance stays bounded). */
const NEAR_QUOTE_CAP = 300;

const CJK_RE = /[぀-ヿ㐀-䶿一-鿿豈-﫿]/;

/** Digit sequence of a string — the part that is NEVER allowed to fuzz. */
function digitsOf(s: string): string {
    return (s.match(/\d/g) ?? []).join("");
}

function bigramCounts(s: string): Map<string, number> {
    const m = new Map<string, number>();
    for (let i = 0; i < s.length - 1; i++) {
        const g = s.slice(i, i + 2);
        m.set(g, (m.get(g) ?? 0) + 1);
    }
    return m;
}

/** Dice coefficient over bigram multisets: 2·|A∩B| / (|A|+|B|). */
function diceSim(a: Map<string, number>, aTotal: number, b: Map<string, number>, bTotal: number): number {
    if (aTotal === 0 || bTotal === 0) return 0;
    let inter = 0;
    const [small, large] = a.size <= b.size ? [a, b] : [b, a];
    for (const [g, n] of small) inter += Math.min(n, large.get(g) ?? 0);
    return (2 * inter) / (aTotal + bTotal);
}

/** Levenshtein distance, early-exited: returns k+1 as soon as it must exceed k. */
export function boundedLevenshtein(a: string, b: string, k: number): number {
    if (Math.abs(a.length - b.length) > k) return k + 1;
    let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
    for (let i = 1; i <= a.length; i++) {
        const cur = [i, ...new Array<number>(b.length).fill(0)];
        let rowMin = i;
        for (let j = 1; j <= b.length; j++) {
            cur[j] = Math.min(
                prev[j] + 1,
                cur[j - 1] + 1,
                prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1),
            );
            if (cur[j] < rowMin) rowMin = cur[j];
        }
        if (rowMin > k) return k + 1;
        prev = cur;
    }
    return prev[b.length];
}

export interface NearHit {
    /** Best-matching span from the submission, normalized like the quote. */
    span: string;
    /** Similarity in [0, 1] (edit method: 1 − distance/length). */
    score: number;
    method: "bigram" | "jaccard" | "edit";
}

/** Best sliding-window bigram match of `q` in `s`. Coarse step, then refine. */
function bestBigramWindow(q: string, s: string): { pos: number; score: number } {
    const qb = bigramCounts(q);
    const qTotal = Math.max(1, q.length - 1);
    const step = Math.max(1, Math.floor(q.length / 4));
    let best = { pos: 0, score: -1 };
    for (let pos = 0; pos + q.length <= s.length; pos += step) {
        const w = s.slice(pos, pos + q.length);
        const score = diceSim(qb, qTotal, bigramCounts(w), Math.max(1, w.length - 1));
        if (score > best.score) best = { pos, score };
    }
    // Refine ±(step−1) around the coarse winner.
    for (let pos = Math.max(0, best.pos - step + 1); pos <= Math.min(s.length - q.length, best.pos + step - 1); pos++) {
        const w = s.slice(pos, pos + q.length);
        const score = diceSim(qb, qTotal, bigramCounts(w), Math.max(1, w.length - 1));
        if (score > best.score) best = { pos, score };
    }
    return best;
}

/**
 * Tolerant occurrence: does a span of `source` match `quote` within the OCR-
 * divergence budget? Thresholds per the improvement plan §3.1: char-bigram Dice
 * ≥ 0.80 (CJK) · token-Jaccard ≥ 0.85 (EN, ≥3 tokens) · OR edit distance
 * ≤ ⌈len/8⌉. Digits must be IDENTICAL between quote and span — 「毎月25日」 can
 * never near-match 「毎月26日」; a different number is a different answer, not
 * an OCR divergence. Returns the best span so the teacher sees both strings.
 */
export function nearQuoteIn(quote: string, source: string): NearHit | null {
    const q = compact(quote);
    if (q.length < MIN_QUOTE_CHARS_SHORT_ANSWER || q.length > NEAR_QUOTE_CAP) return null;
    const qDigits = digitsOf(q);
    const isCjk = CJK_RE.test(q);

    // Char plane: CJK strips all spaces (Japanese has none to begin with; OCR
    // inserts them); EN lowercases and keeps single spaces.
    const qc = isCjk ? q.replace(/\s+/g, "") : q.toLowerCase();
    const sc = (isCjk
        ? undoFenceDefang(nfkc(source)).replace(/\s+/g, "")
        : undoFenceDefang(nfkc(source)).toLowerCase().replace(/\s+/g, " ")
    ).slice(0, NEAR_SOURCE_CAP);
    if (qc.length < 2 || sc.length < qc.length) return null;

    const best = bestBigramWindow(qc, sc);
    const bestSpan = sc.slice(best.pos, best.pos + qc.length);

    if (isCjk) {
        if (best.score >= NEAR_BIGRAM_MIN && digitsOf(bestSpan) === qDigits) {
            return { span: bestSpan, score: best.score, method: "bigram" };
        }
    } else {
        // Token-Jaccard for spaced text, window sizes n−1..n+1 to absorb an
        // inserted/dropped word.
        const qTokens = [...new Set(qc.split(" ").filter(Boolean))];
        const sTokens = sc.split(" ").filter(Boolean);
        const n = qc.split(" ").filter(Boolean).length;
        if (n >= 3) {
            let bestJ = { span: "", score: -1 };
            for (const size of [n - 1, n, n + 1]) {
                if (size < 1) continue;
                for (let i = 0; i + size <= sTokens.length; i++) {
                    const window = sTokens.slice(i, i + size);
                    const wSet = new Set(window);
                    let inter = 0;
                    for (const tok of qTokens) if (wSet.has(tok)) inter++;
                    const union = qTokens.length + wSet.size - inter;
                    const score = union === 0 ? 0 : inter / union;
                    if (score > bestJ.score) bestJ = { span: window.join(" "), score };
                }
            }
            if (bestJ.score >= NEAR_JACCARD_MIN && digitsOf(bestJ.span) === qDigits) {
                return { span: bestJ.span, score: bestJ.score, method: "jaccard" };
            }
        }
    }

    // Edit-distance fallback for both languages: k = ⌈len/8⌉, tried only around
    // the best bigram position and only when that region is plausibly related.
    if (best.score >= 0.5) {
        const k = Math.max(1, Math.ceil(qc.length / 8));
        for (
            let pos = Math.max(0, best.pos - k);
            pos <= Math.min(sc.length - qc.length, best.pos + k);
            pos++
        ) {
            const w = sc.slice(pos, pos + qc.length);
            if (digitsOf(w) !== qDigits) continue;
            const d = boundedLevenshtein(qc, w, k);
            if (d <= k) return { span: w, score: 1 - d / qc.length, method: "edit" };
        }
    }
    return null;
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
    let near = 0;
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
            // Not verbatim. Before calling it fabrication, try the tolerant tier
            // (§3.1): two OCR engines reading the same handwriting legitimately
            // diverge by a character. A near hit is still FLAGGED — the teacher
            // sees both strings — it is just distinguishable from `not_found`.
            const nearHit = nearQuoteIn(normalized, submissionText);
            if (nearHit !== null) {
                // The award_suspect doctrine applies to near hits too: full
                // marks on a hedge is suspect whether the quote was verbatim.
                if (item.max > 0 && item.awarded >= item.max && quoteLooksPartial(normalized)) {
                    flagged.push({
                        question_id: item.question_id,
                        evidence: "award_suspect",
                        quote: normalized,
                    });
                    continue;
                }
                near += 1;
                flagged.push({
                    question_id: item.question_id,
                    evidence: "near",
                    quote: normalized,
                    near_span: nearHit.span,
                });
                continue;
            }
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
        near,
        flagged,
        awarded_total,
        max_total,
        bounds_ok,
        score_matches_items,
        clarify_codes: [...new Set(clarify_codes)],
    };
}
