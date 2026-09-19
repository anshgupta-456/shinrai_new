/**
 * educationHitlReport.ts — §5.3: teacher-minutes per sheet, measured + modeled.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Factory scores "operator work removed" (docs/evaluation/hitl-benchmark.md);
 * this is Education's equivalent. Two layers, kept separate on purpose:
 *
 *   MEASURED — seconds from grading-draft mint to seal (`resolved_at −
 *   created_at`, stamped by resolveDraft), zero-edit rate (sealed grades whose
 *   submission has NO rubric adjustments), and item auto-accept rate
 *   (1 − corrected items / graded items).
 *
 *   MODELED — Factory's edit-cost doctrine applied to grading: explicit
 *   per-action constants, embedded in every report, "estimates pending
 *   telemetry" — they shift absolute minutes but cannot reorder cohorts.
 *   T_manual = manual_base + items × manual_per_item (hand-grading the sheet);
 *   T_hitl   = review_base + corrected items × fix_per_item (reviewing a draft).
 *
 * The headline a school buys: `measured.median_review_s / 60` minutes per sheet
 * against `modeled.manual_minutes_per_sheet`. Deterministic, ns-scoped, no
 * model anywhere. Advisory/reporting only — nothing here gates anything.
 */

/** Edit-cost constants (seconds). Embedded in every report (Factory §3 rule). */
export const HITL_COSTS = {
    manual_base_s: 60,
    manual_per_item_s: 45,
    review_base_s: 25,
    fix_per_item_s: 15,
} as const;

/** Reviews longer than this are parked drafts (overnight pre-grade sealed the
 *  next morning), not attention time — excluded from the mean, kept in p90. */
const REVIEW_CAP_S = 1_800;

export interface HitlDraftInput {
    action_kind: string;
    status: string;
    created_at: string;
    resolved_at: string;
}

export interface HitlGradeInput {
    grade_id: string;
    submission_id: string;
    items: number;
}

export interface HitlAdjustmentInput {
    submission_id: string;
}

export interface EducationHitlReport {
    drafts: {
        minted: number;
        sealed: number;
        rejected: number;
        pending: number;
    };
    measured: {
        /** Resolved drafts with a usable timestamp pair. */
        timed: number;
        median_review_s: number | null;
        p90_review_s: number | null;
        /** Mean over reviews ≤ cap; `capped_outliers` were excluded from it. */
        mean_review_s_capped: number | null;
        capped_outliers: number;
        /** Sealed grades whose submission carries zero teacher corrections. */
        zero_edit_grades: number;
        zero_edit_rate: number | null;
        graded_items: number;
        corrected_items: number;
        item_auto_accept_rate: number | null;
        /** The headline: median teacher minutes per sheet, measured. */
        teacher_minutes_per_sheet: number | null;
    };
    modeled: {
        costs: typeof HITL_COSTS;
        manual_minutes_per_sheet: number | null;
        hitl_minutes_per_sheet: number | null;
        /** 1 − T_hitl / T_manual, pooled over sealed grades. */
        time_saved_ratio: number | null;
    };
    /** Corrections window: adjustments are read from the recent-N store view. */
    adjustments_window: number;
}

function seconds(a: string, b: string): number | null {
    const t0 = Date.parse(a);
    const t1 = Date.parse(b);
    if (!Number.isFinite(t0) || !Number.isFinite(t1)) return null;
    const d = (t1 - t0) / 1000;
    return d >= 0 ? d : null;
}

function quantile(sorted: number[], q: number): number | null {
    if (sorted.length === 0) return null;
    const pos = Math.min(sorted.length - 1, Math.floor(q * sorted.length));
    return sorted[pos];
}

export function computeEducationHitlReport(input: {
    drafts: readonly HitlDraftInput[];
    grades: readonly HitlGradeInput[];
    adjustments: readonly HitlAdjustmentInput[];
    adjustmentsWindow: number;
}): EducationHitlReport {
    const grading = input.drafts.filter((d) => d.action_kind === "grading_commit");
    const sealed = grading.filter((d) => d.status === "approved");
    const rejected = grading.filter((d) => d.status === "rejected");
    const pending = grading.filter((d) => d.status === "pending" || d.status === "approving");

    const durations = grading
        .filter((d) => d.status === "approved" || d.status === "rejected")
        .map((d) => seconds(d.created_at, d.resolved_at))
        .filter((s): s is number => s !== null)
        .sort((a, b) => a - b);
    const under = durations.filter((s) => s <= REVIEW_CAP_S);
    const median = quantile(durations, 0.5);

    // Corrections per submission — the teaching/edit signal (§5.1 records).
    const correctedBySubmission = new Map<string, number>();
    for (const a of input.adjustments) {
        const k = a.submission_id.trim();
        if (!k) continue;
        correctedBySubmission.set(k, (correctedBySubmission.get(k) ?? 0) + 1);
    }

    let zeroEdit = 0;
    let gradedItems = 0;
    let correctedItems = 0;
    let tManual = 0;
    let tHitl = 0;
    for (const g of input.grades) {
        const corrections = correctedBySubmission.get(g.submission_id.trim()) ?? 0;
        if (corrections === 0) zeroEdit += 1;
        gradedItems += g.items;
        correctedItems += Math.min(corrections, g.items);
        tManual += HITL_COSTS.manual_base_s + g.items * HITL_COSTS.manual_per_item_s;
        tHitl += HITL_COSTS.review_base_s + Math.min(corrections, g.items) * HITL_COSTS.fix_per_item_s;
    }
    const n = input.grades.length;

    return {
        drafts: {
            minted: grading.length,
            sealed: sealed.length,
            rejected: rejected.length,
            pending: pending.length,
        },
        measured: {
            timed: durations.length,
            median_review_s: median,
            p90_review_s: quantile(durations, 0.9),
            mean_review_s_capped:
                under.length > 0
                    ? Math.round((under.reduce((a, b) => a + b, 0) / under.length) * 10) / 10
                    : null,
            capped_outliers: durations.length - under.length,
            zero_edit_grades: zeroEdit,
            zero_edit_rate: n > 0 ? Math.round((zeroEdit / n) * 1000) / 1000 : null,
            graded_items: gradedItems,
            corrected_items: correctedItems,
            item_auto_accept_rate:
                gradedItems > 0
                    ? Math.round(((gradedItems - correctedItems) / gradedItems) * 1000) / 1000
                    : null,
            teacher_minutes_per_sheet:
                median !== null ? Math.round((median / 60) * 10) / 10 : null,
        },
        modeled: {
            costs: HITL_COSTS,
            manual_minutes_per_sheet:
                n > 0 ? Math.round((tManual / n / 60) * 10) / 10 : null,
            hitl_minutes_per_sheet: n > 0 ? Math.round((tHitl / n / 60) * 10) / 10 : null,
            time_saved_ratio: tManual > 0 ? Math.round((1 - tHitl / tManual) * 1000) / 1000 : null,
        },
        adjustments_window: input.adjustmentsWindow,
    };
}
