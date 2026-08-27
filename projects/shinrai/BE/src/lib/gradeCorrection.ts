/**
 * gradeCorrection.ts — Core remint of a teacher-corrected gradesheet (E-005).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * HITL: the teacher edits awards on the pending card. Core applies those
 * numbers, recomputes score as their sum, and mints a NEW grading_commit.
 * evidence_quote is copied verbatim — this path never calls a model.
 * The teacher still seals; nothing lands until POST /agent/approve.
 */
import { randomBytes } from "node:crypto";
import { parseGradesheet, type GradeItem } from "../../../shared/educationContract.ts";
import { mintActionIntent, type SignedDraft } from "./actionIntent.ts";
import type { Product } from "./product.ts";

const EXPIRY_MINUTES = 15;

export type GradeCorrection = {
    question_id: string;
    awarded: number;
    note?: string;
};

export type GradeCorrectionCode =
    | "out_of_bounds"
    | "unknown_question_id"
    | "invalid_awarded"
    | "empty_sheet"
    | "empty_corrections"
    | "missing_submission"
    | "duplicate_question_id";

export class GradeCorrectionError extends Error {
    readonly code: GradeCorrectionCode;
    constructor(code: GradeCorrectionCode, message: string) {
        super(message);
        this.name = "GradeCorrectionError";
        this.code = code;
    }
}

function serializeItem(item: GradeItem): Record<string, unknown> {
    const row: Record<string, unknown> = {
        question_id: item.question_id,
        awarded: item.awarded,
        max: item.max,
    };
    if (item.prompt) row.prompt = item.prompt;
    if (item.evidence_quote) row.evidence_quote = item.evidence_quote;
    if (item.rubric_criterion) row.rubric_criterion = item.rubric_criterion;
    if (item.confidence !== undefined) row.confidence = item.confidence;
    if (item.clarify_code) row.clarify_code = item.clarify_code;
    return row;
}

function stableBodyJson(fields: Record<string, string>): string {
    const ordered: Record<string, string> = {};
    for (const k of Object.keys(fields).sort()) ordered[k] = fields[k];
    return JSON.stringify(ordered);
}

export function applyGradeCorrections(
    body: Record<string, string>,
    corrections: GradeCorrection[],
): { body: Record<string, string>; items: GradeItem[]; score: number } {
    if (!Array.isArray(corrections) || corrections.length === 0) {
        throw new GradeCorrectionError("empty_corrections", "no corrections");
    }
    const submissionId = (body.submission_id ?? "").trim();
    if (!submissionId) {
        throw new GradeCorrectionError("missing_submission", "submission_id required");
    }
    const items = parseGradesheet(body.per_question_json).map((item) => ({ ...item }));
    if (items.length === 0) {
        throw new GradeCorrectionError("empty_sheet", "gradesheet has no items");
    }

    const seen = new Set<string>();
    for (const c of corrections) {
        const qid = typeof c.question_id === "string" ? c.question_id.trim() : "";
        if (!qid) {
            throw new GradeCorrectionError("unknown_question_id", "question_id required");
        }
        if (seen.has(qid)) {
            throw new GradeCorrectionError("duplicate_question_id", qid);
        }
        seen.add(qid);
        if (!Number.isFinite(c.awarded)) {
            throw new GradeCorrectionError("invalid_awarded", qid);
        }
        const item = items.find((it) => it.question_id === qid);
        if (!item) {
            throw new GradeCorrectionError("unknown_question_id", qid);
        }
        if (c.awarded < 0 || c.awarded > item.max) {
            throw new GradeCorrectionError("out_of_bounds", qid);
        }
        item.awarded = c.awarded;
        // Teacher touched this row — the clarify work item is resolved.
        delete item.clarify_code;
    }

    const score = items.reduce((sum, it) => sum + it.awarded, 0);
    const noteLines = corrections
        .map((c) => {
            const note = typeof c.note === "string" ? c.note.trim() : "";
            return note ? `[teacher] ${c.question_id.trim()}: ${note}` : "";
        })
        .filter(Boolean);
    const rubricNotes = [body.rubric_notes?.trim(), ...noteLines].filter(Boolean).join("\n");

    const next: Record<string, string> = { ...body };
    next.submission_id = submissionId;
    next.score = String(score);
    next.per_question_json = JSON.stringify(items.map(serializeItem));
    next.rubric_notes = rubricNotes;
    return { body: next, items, score };
}

export function mintCorrectedGradingCommit(opts: {
    tenant: string;
    product: Product;
    body: Record<string, string>;
    corrections: GradeCorrection[];
}): SignedDraft {
    const applied = applyGradeCorrections(opts.body, opts.corrections);
    const draftId = "draft_" + randomBytes(16).toString("hex");
    const expires = new Date(Date.now() + EXPIRY_MINUTES * 60_000).toISOString();
    const title = `Grade ${applied.score} for ${applied.body.submission_id}`;
    const summary = (applied.body.rubric_notes ?? "").slice(0, 200);
    const signed = mintActionIntent(
        {
            __shinrai_action_intent__: true,
            draft_id: draftId,
            action_kind: "grading_commit",
            tenant_id: opts.tenant,
            product: opts.product,
            nonce: randomBytes(16).toString("hex"),
            expires_at: expires,
            title,
            summary,
            body: stableBodyJson(applied.body),
        },
        opts.tenant,
        opts.product,
    );
    if (signed === null) {
        throw new Error("mint_failed");
    }
    return signed;
}
