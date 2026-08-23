/**
 * approvalAttention.ts — which drafts need the teacher's eyes first (E2.2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Batch grading fans one child per submission, so a class of 30 arrives as 30
 * drafts. A flat list in mint order buries the four that are actually wrong
 * among twenty-six that are fine — the reviewer ends up skimming, which is the
 * failure mode the human gate exists to prevent.
 *
 * So rank by what the machine could not stand behind. This reads ONLY the
 * advisory meta the BE already computed (evidence verification, self-
 * consistency); it makes no judgement of its own and it never gates anything.
 * "Clean" here means "nothing we checked came back wrong" — never "correct".
 */

export interface AttentionVerdict {
    /** 0 = needs a human most. Sort ascending. */
    rank: number;
    /** Short reasons, already localized by the caller's copy table. */
    reasons: AttentionReason[];
    /** No advisory check came back negative. NOT a claim of correctness. */
    clean: boolean;
}

export type AttentionReason =
    | "unreadable"
    | "evidence"
    | "consistency"
    | "bounds"
    | "score_mismatch"
    | "clarify";

interface AdvisoryShape {
    consistency?: string;
    evidence?: {
        state?: string;
        flagged?: unknown[];
        bounds_ok?: boolean;
        score_matches_items?: boolean | null;
        clarify_codes?: string[];
    };
}

function parse(meta: string | undefined): AdvisoryShape {
    if (!meta) return {};
    try {
        const p = JSON.parse(meta) as unknown;
        return p && typeof p === "object" && !Array.isArray(p) ? (p as AdvisoryShape) : {};
    } catch {
        return {};
    }
}

/**
 * Rank one draft. Ordering is deliberate:
 *   unreadable   — we could not check ANYTHING; the strongest reason to look.
 *   evidence     — a quote does not occur in the work (possible fabrication).
 *   consistency  — a second pass disagreed on the score.
 *   bounds/score — arithmetic that does not add up.
 *   clarify      — the agent itself asked for a decision.
 */
export function attentionOf(meta: string | undefined): AttentionVerdict {
    const a = parse(meta);
    const ev = a.evidence;
    const reasons: AttentionReason[] = [];

    if (ev?.state === "unreadable") reasons.push("unreadable");
    if (Array.isArray(ev?.flagged) && ev.flagged.length > 0) reasons.push("evidence");
    if (a.consistency === "disagree") reasons.push("consistency");
    if (ev?.bounds_ok === false) reasons.push("bounds");
    if (ev?.score_matches_items === false) reasons.push("score_mismatch");
    if (Array.isArray(ev?.clarify_codes) && ev.clarify_codes.length > 0) reasons.push("clarify");

    const worst: Record<AttentionReason, number> = {
        unreadable: 0,
        evidence: 1,
        consistency: 2,
        bounds: 3,
        score_mismatch: 4,
        clarify: 5,
    };
    const rank = reasons.length === 0 ? 99 : Math.min(...reasons.map((r) => worst[r]));
    return { rank, reasons, clean: reasons.length === 0 };
}

/** Stable sort: most-needing-attention first, original order preserved within a rank. */
export function byAttention<T extends { meta?: string }>(rows: T[]): T[] {
    return rows
        .map((row, i) => ({ row, i, v: attentionOf(row.meta) }))
        .sort((a, b) => a.v.rank - b.v.rank || a.i - b.i)
        .map((x) => x.row);
}
