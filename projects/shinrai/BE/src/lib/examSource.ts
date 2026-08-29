/**
 * examSource.ts — keyed-answer occurrence in the source material (E-006).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * examPaper.ts proves properties of the paper itself (a key that matches no
 * choice, a repeated stem). This checks the keyed answer against the documents
 * `source_file_ids` names — the same quote-occurrence law as gradeEvidence.
 *
 * WHAT IT IS: "this keyed span was / was not found in the source text."
 * WHAT IT IS NOT: a judgement that the question is answerable by inference.
 * A missing span is a reason for the teacher to look; a found span is not a
 * claim that a student can sit the paper from that material. Advisory only.
 */
import { parseExamQuestions, choicesOf, answerOf, isCorrectOption, type ExamQuestion } from "../../../shared/educationContract.ts";
import { quoteOccursIn } from "./actions/reasoning.ts";
import { verifyExamDifficulty } from "./examDifficulty.ts";
import { MIN_QUOTE_CHARS_SHORT_ANSWER } from "./gradesheet.ts";
import { mergeApprovalMeta } from "./approvalMeta.ts";
import { filePlainText } from "./gradeEvidence.ts";
import { isLocalFirst } from "./localFirst/config.ts";
import { openLocalChatStore } from "./localFirst/chats.ts";
import { getDb } from "../db/shinraiDb.ts";
import type { Product } from "./product.ts";

export type ExamSourceEvidence = "source_not_found" | "stem_not_in_source";

export interface ExamSourceVerdict {
    /** "ok" — every checkable key found · "review" — some key missing from
     *  source · "unreadable" — no source text to check against. */
    state: "ok" | "review" | "unreadable" | "no_source";
    checked: number;
    verified: number;
    flagged: { index: number; evidence: ExamSourceEvidence }[];
    skipped_too_short: number;
    skipped_unresolved_key: number;
    /** Stems whose content tokens do not appear in the source (D-008). */
    stem_flagged: { index: number; evidence: "stem_not_in_source" }[];
}

export function parseSourceFileIds(raw: string | undefined | null): string[] {
    const s = (raw ?? "").trim();
    if (!s) return [];
    if (s.startsWith("[")) {
        try {
            const parsed = JSON.parse(s) as unknown;
            if (Array.isArray(parsed)) {
                return parsed
                    .map((x) => (typeof x === "string" ? x.trim() : String(x ?? "").trim()))
                    .filter(Boolean);
            }
        } catch {
            /* fall through to CSV */
        }
    }
    return s.split(/[,;]+/).map((id) => id.trim()).filter(Boolean);
}

function keyedContent(q: ExamQuestion):
    | { text: string }
    | { skip: "no_answer" | "too_short" | "unresolved_key" } {
    const answer = answerOf(q);
    if (!answer) return { skip: "no_answer" };
    const choices = choicesOf(q).filter((c) => c !== "");
    let text = answer;
    if (choices.length > 0) {
        const match = choices.find((choice, i) => isCorrectOption(choice, i, q));
        if (!match) return { skip: "unresolved_key" };
        text = match;
    }
    const trimmed = text.replace(/\s+/g, " ").trim();
    if (trimmed.length < MIN_QUOTE_CHARS_SHORT_ANSWER) return { skip: "too_short" };
    return { text: trimmed };
}

const EN_STOP = new Set([
    "what", "which", "when", "where", "that", "this", "with", "from", "have",
    "does", "will", "into", "about", "them", "then", "than", "your", "their",
]);

/** Content tokens used to ask "is this question about this source?" (D-008). */
export function stemContentTokens(stem: string): string[] {
    const tokens: string[] = [];
    const kanji = stem.match(/[\u4e00-\u9fff]{2,}/g) ?? [];
    tokens.push(...kanji);
    const en = (stem.toLowerCase().match(/[a-z]{4,}/g) ?? []).filter((w) => !EN_STOP.has(w));
    tokens.push(...en);
    return [...new Set(tokens)];
}

export function stemGroundedInSource(stem: string, sourceText: string): boolean {
    const tokens = stemContentTokens(stem);
    if (tokens.length === 0) return true;
    const hay = sourceText.toLowerCase();
    const hits = tokens.filter((t) => hay.includes(t.toLowerCase()) || sourceText.includes(t));
    const need = tokens.length >= 4 ? 2 : 1;
    return hits.length >= need;
}

export function verifyExamStemGrounding(
    questions: ExamQuestion[],
    sourceText: string,
): { flagged: { index: number; evidence: "stem_not_in_source" }[] } {
    if (!sourceText.trim()) return { flagged: [] };
    const flagged: { index: number; evidence: "stem_not_in_source" }[] = [];
    questions.forEach((q, i) => {
        const stem = (q.stem ?? q.question ?? "").trim();
        if (!stem) return;
        if (!stemGroundedInSource(stem, sourceText)) {
            flagged.push({ index: i + 1, evidence: "stem_not_in_source" });
        }
    });
    return { flagged };
}

export function verifyExamSource(questions: ExamQuestion[], sourceText: string): ExamSourceVerdict {
    if (!sourceText.trim()) {
        return {
            state: "unreadable",
            checked: 0,
            verified: 0,
            flagged: [],
            skipped_too_short: 0,
            skipped_unresolved_key: 0,
            stem_flagged: [],
        };
    }

    const flagged: { index: number; evidence: ExamSourceEvidence }[] = [];
    let checked = 0;
    let verified = 0;
    let skipped_too_short = 0;
    let skipped_unresolved_key = 0;

    questions.forEach((q, i) => {
        const keyed = keyedContent(q);
        if ("skip" in keyed) {
            if (keyed.skip === "too_short") skipped_too_short += 1;
            if (keyed.skip === "unresolved_key") skipped_unresolved_key += 1;
            return;
        }
        checked += 1;
        if (quoteOccursIn(keyed.text, sourceText, MIN_QUOTE_CHARS_SHORT_ANSWER)) {
            verified += 1;
        } else {
            flagged.push({ index: i + 1, evidence: "source_not_found" });
        }
    });

    const stem = verifyExamStemGrounding(questions, sourceText);
    flagged.push(...stem.flagged);

    return {
        state: flagged.length === 0 ? "ok" : "review",
        checked,
        verified,
        flagged,
        skipped_too_short,
        skipped_unresolved_key,
        stem_flagged: stem.flagged,
    };
}

function handleFor(tenant: string, product: Product) {
    return isLocalFirst() ? openLocalChatStore(tenant, product) : getDb().open(tenant, product);
}

/**
 * Fire-and-forget: attach a source-occurrence verdict to an exam_publish draft.
 * Missing source_file_ids is `no_source` (honest gap), never a fabricated check.
 */
export function checkExamSource(opts: {
    tenant: string;
    product: Product;
    draftId: string;
    body: Record<string, string>;
}): void {
    const { tenant, product, draftId, body } = opts;
    const ids = parseSourceFileIds(body.source_file_ids);
    if (ids.length === 0) {
        try {
            mergeApprovalMeta(handleFor(tenant, product), draftId, {
                source: { state: "no_source" },
                // Distractor similarity needs no source; answer-span stays
                // null (unknown) rather than fabricating "not in source".
                difficulty: verifyExamDifficulty(parseExamQuestions(body.questions_json), ""),
            });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[exam-source] meta write failed:", err);
        }
        return;
    }

    void (async () => {
        const parts: string[] = [];
        for (const id of ids) {
            try {
                const text = await filePlainText(tenant, product, id);
                if (text.trim()) parts.push(text);
            } catch {
                /* fail-soft per file */
            }
        }
        const sourceText = parts.join("\n");
        const questions = parseExamQuestions(body.questions_json);
        const verdict = verifyExamSource(questions, sourceText);
        // §5.2 difficulty proxy — rides the SAME loaded source text, so a
        // declared target gets its answer-span signal for free. Advisory,
        // deterministic, and `no_targets` when the paper declares none.
        const difficulty = verifyExamDifficulty(questions, sourceText);
        try {
            mergeApprovalMeta(handleFor(tenant, product), draftId, {
                source: { ...verdict, source_file_ids: ids },
                difficulty,
            });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[exam-source] meta write failed:", err);
        }
    })();
}
