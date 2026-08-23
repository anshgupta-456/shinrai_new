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
 * Advisory only: findings are shown to the teacher before they seal. Nothing
 * here blocks, and the human gate remains the only authority (ADR-0004).
 */

export interface ExamQuestion {
    stem?: string;
    question?: string;
    choices?: unknown;
    options?: unknown;
    answer?: string;
    correct?: string;
    points?: number | string;
}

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

function text(v: unknown): string {
    return typeof v === "string" ? v.trim() : "";
}

function choicesOf(q: ExamQuestion): string[] {
    const raw = Array.isArray(q.choices) ? q.choices : Array.isArray(q.options) ? q.options : [];
    return raw.map((c) => (typeof c === "string" ? c.trim() : String(c ?? "").trim()));
}

function answerOf(q: ExamQuestion): string {
    return text(q.answer) || text(q.correct);
}

/**
 * Comparison key for "is this the same text?". Whitespace is REMOVED, not
 * collapsed: Japanese carries no inter-word spaces, so 「光合成とは何か。」 and
 * 「光合成とは 何か。」 are the same question and a collapse-to-one-space rule
 * would call them different. Removing it entirely also handles the English case,
 * where two stems that differ only by spacing are likewise the same question.
 */
function sameTextKey(s: string): string {
    return s.replace(/\s+/g, "").toLowerCase();
}

function stemOf(q: ExamQuestion): string {
    return text(q.stem) || text(q.question);
}

/**
 * Does the recorded answer identify one of the choices?
 *
 * MIRRORS frontend/src/lib/examQuestions.ts::isCorrectOption — a letter (B), a
 * 0-based index, the choice text itself, or a "B. text" prefix. The two must
 * agree: if this is stricter, the card warns about a key the UI happily
 * highlights; if it is looser, a broken key ships unflagged.
 */
function answerMatchesAChoice(answer: string, choices: string[]): boolean {
    return choices.some((choice, i) => {
        const letter = String.fromCharCode(65 + i);
        if (answer.toUpperCase() === letter) return true;
        if (answer === String(i)) return true;
        if (answer === choice) return true;
        const prefixed = `${letter}. ${choice}`.trim();
        if (answer === prefixed || answer.startsWith(`${letter}.`)) return true;
        return false;
    });
}

/** Tolerant about shape, strict about substance — the parseGradesheet contract. */
export function parseExamPaper(raw: unknown): ExamQuestion[] {
    let value: unknown = raw;
    if (typeof value === "string") {
        try {
            value = JSON.parse(value);
        } catch {
            return [];
        }
    }
    if (value && !Array.isArray(value) && typeof value === "object") {
        const o = value as Record<string, unknown>;
        value = o.questions ?? o.items ?? [];
    }
    if (!Array.isArray(value)) return [];
    return value.map((q) => (typeof q === "string" ? { stem: q } : (q as ExamQuestion)));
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
        const answer = answerOf(q);

        if (!stem) issues.push({ index, code: "no_stem" });

        // Duplicate detection ignores case and whitespace: the same question
        // twice on one paper is the defect, not its formatting.
        if (stem) {
            const key = sameTextKey(stem);
            const first = seenStems.get(key);
            if (first !== undefined) issues.push({ index, code: "duplicate_question" });
            else seenStems.set(key, index);
        }

        if (!answer) {
            issues.push({ index, code: "no_answer" });
        } else if (choices.length > 0 && !answerMatchesAChoice(answer, choices)) {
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
