/**
 * examQuestions.ts — one tolerant reader for an exam's questions.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The same questions are rendered in two places — the approval card (before the
 * teacher seals) and the published record (after) — and they must never disagree
 * about what the exam says. One parser, two consumers.
 *
 * Tolerant about SHAPE because a model writes it: `questions_json` may arrive as
 * a JSON string or an object, nested under `questions`/`items`, with `stem` or
 * `question`, `choices` or `options`, `answer` or `correct`. Strict about
 * substance: anything unparseable reads as NO questions, never as a valid exam.
 */

export interface ExamQuestion {
    stem?: string;
    question?: string;
    choices?: string[];
    options?: string[];
    answer?: string;
    correct?: string;
    points?: number;
}

/** Parse a `questions_json` payload (string or already-parsed) into questions. */
export function parseExamQuestions(raw: unknown): ExamQuestion[] {
    try {
        let value: unknown = raw ?? "[]";
        if (typeof value === "string") value = JSON.parse(value);
        if (value && !Array.isArray(value) && typeof value === "object") {
            const o = value as Record<string, unknown>;
            value = o.questions ?? o.items ?? [];
        }
        if (!Array.isArray(value)) return [];
        return value.map((q) => (typeof q === "string" ? { stem: q } : (q as ExamQuestion)));
    } catch {
        return [];
    }
}

export function choicesOf(q: ExamQuestion): string[] {
    if (Array.isArray(q.choices) && q.choices.length > 0) return q.choices;
    if (Array.isArray(q.options) && q.options.length > 0) return q.options;
    return [];
}

export function answerOf(q: ExamQuestion): string | undefined {
    return q.answer ?? q.correct;
}

/** Does this choice match the recorded answer? Accepts a letter (A/B/C), a
 *  0-based index, the choice text itself, or a "B. text" prefixed form. */
export function isCorrectOption(choice: string, index: number, q: ExamQuestion): boolean {
    const ans = answerOf(q)?.trim();
    if (!ans) return false;
    const letter = String.fromCharCode(65 + index);
    if (ans.toUpperCase() === letter) return true;
    if (ans === String(index)) return true;
    if (ans === choice.trim()) return true;
    const prefixed = `${letter}. ${choice}`.trim();
    if (ans === prefixed || ans.startsWith(`${letter}.`)) return true;
    return false;
}
