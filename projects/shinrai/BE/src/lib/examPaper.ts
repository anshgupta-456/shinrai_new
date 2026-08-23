/**
 * examPaper.ts — deterministic validation of an authored exam (E2.3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The counterpart of gradesheet.ts, for the other Education write. P8·5 logged
 * exam tool-call variance on the 26B and ROADMAP-P9 queued two mitigations
 * (N-draft aggregation, tool_search schema diet); this is the third and cheapest
 * one, and it needs no model at all.
 *
 * Everything checked here is a property of the paper itself — a key that points
 * at no choice, two identical questions, a question with no stem. These are
 * exactly the defects a teacher would otherwise catch by hand, one at a time,
 * after the exam was published. Judging whether a question is ANSWERABLE FROM
 * THE SOURCE is a different problem that needs a model and a corpus (plan E3.3);
 * it is deliberately not attempted here, because a check that is sometimes wrong
 * is worse than an honest gap.
 *
 * The READING RULES — how a paper is parsed, and what counts as the recorded
 * answer identifying a choice — are SHARED with the cockpit
 * (shared/educationContract.ts, D-004). Stricter here and we would warn about a
 * key the UI highlights; looser and a broken key would ship unflagged. One copy
 * makes that disagreement impossible.
 *
 * Advisory only: findings are shown to the teacher before they seal. Nothing
 * here blocks, and the human gate remains the only authority (ADR-0004).
 */
import {
    answerOf,
    choicesOf,
    isCorrectOption,
    parseExamQuestions,
    sameTextKey,
    stemOf,
    type ExamQuestion,
} from "../../../shared/educationContract.ts";

export type { ExamQuestion };

export type ExamIssueCode =
    | "no_stem"
    | "no_answer"
    | "answer_not_in_choices"
    | "single_choice"
    | "duplicate_choices"
    | "duplicate_question"
    | "bad_points";

export interface ExamIssue {
    /** 1-based position, as the teacher sees it on the paper. */
    index: number;
    code: ExamIssueCode;
}

export interface ExamPaperVerdict {
    questions: number;
    issues: ExamIssue[];
    /** Sum of points, when every question carries a usable one. */
    total_points: number | null;
    clean: boolean;
}

/** Tolerant about shape, strict about substance — the parseGradesheet contract. */
export const parseExamPaper = parseExamQuestions;

/** Does the recorded answer identify ANY of the choices? */
function answerMatchesAChoice(q: ExamQuestion, choices: string[]): boolean {
    return choices.some((choice, i) => isCorrectOption(choice, i, q));
}

export function verifyExamPaper(questions: ExamQuestion[]): ExamPaperVerdict {
    const issues: ExamIssue[] = [];
    const seenStems = new Map<string, number>();
    let points = 0;
    let everyQuestionHasPoints = questions.length > 0;

    questions.forEach((q, i) => {
        const index = i + 1;
        const stem = stemOf(q);
        const choices = choicesOf(q).filter((c) => c !== "");
        const answer = answerOf(q) ?? "";

        if (!stem) issues.push({ index, code: "no_stem" });

        // Duplicate detection ignores case and whitespace: the same question
        // twice on one paper is the defect, not its formatting.
        if (stem) {
            const key = sameTextKey(stem);
            if (seenStems.has(key)) issues.push({ index, code: "duplicate_question" });
            else seenStems.set(key, index);
        }

        if (!answer) {
            issues.push({ index, code: "no_answer" });
        } else if (choices.length > 0 && !answerMatchesAChoice(q, choices)) {
            // The one that matters most: a key pointing at nothing means the
            // question cannot be marked, and it is invisible on a read-through.
            issues.push({ index, code: "answer_not_in_choices" });
        }

        if (choices.length === 1) issues.push({ index, code: "single_choice" });
        if (choices.length > 1) {
            const norm = choices.map(sameTextKey);
            if (new Set(norm).size !== norm.length) {
                issues.push({ index, code: "duplicate_choices" });
            }
        }

        const p = typeof q.points === "number" ? q.points : Number(q.points);
        if (q.points === undefined || q.points === null || q.points === "") {
            everyQuestionHasPoints = false;
        } else if (!Number.isFinite(p) || p < 0) {
            issues.push({ index, code: "bad_points" });
            everyQuestionHasPoints = false;
        } else {
            points += p;
        }
    });

    return {
        questions: questions.length,
        issues,
        total_points: everyQuestionHasPoints ? points : null,
        clean: issues.length === 0 && questions.length > 0,
    };
}
