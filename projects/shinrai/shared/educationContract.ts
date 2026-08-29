/**
 * educationContract.ts — ONE reading of a gradesheet and an exam paper (D-003/D-004).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The same rules were written twice — once in TypeScript on the server, once by
 * hand in the React component — and they drifted. The server resolved a question
 * id as `question_id ?? id ?? question ?? q{i+1}`; the card read only
 * `question_id`. Because the evidence verdict's `flagged` list is keyed by the
 * id the SERVER resolved, a row whose quote was NOT found in the submission
 * rendered clean, and the teacher would have sealed a fabricated grade. That is
 * the failure the evidence contract exists to prevent, reintroduced by a
 * duplicate parser.
 *
 * So the rules live here, once, and both sides import them. This module follows
 * the `events/protocol.ts` precedent — a contract shared by BE and FE, reached
 * relatively from the server and by tsconfig path (`@core-education`) from the
 * client.
 *
 * PURE by construction: no I/O, no model, no framework. Tolerant about SHAPE
 * because a model writes the input; STRICT about substance — anything unusable
 * reads as nothing, never as a valid sheet or a valid paper.
 */

// ── Gradesheet ──────────────────────────────────────────────────────────────

/** One graded question — the unit the teacher reviews, edits, and accepts. */
export interface GradeItem {
    question_id: string;
    prompt?: string;
    awarded: number;
    max: number;
    /** VERBATIM span from the submission justifying the award. */
    evidence_quote?: string;
    rubric_criterion?: string;
    confidence?: number;
    /** Why this item needs a human: "illegible", "no_rubric_criterion", … */
    clarify_code?: string;
}

function num(v: unknown): number | null {
    if (typeof v === "number" && Number.isFinite(v)) return v;
    if (typeof v === "string" && v.trim() !== "") {
        const n = Number(v);
        if (Number.isFinite(n)) return n;
    }
    return null;
}

function str(v: unknown): string | undefined {
    return typeof v === "string" && v.trim() !== "" ? v.trim() : undefined;
}

function firstStr(...vals: unknown[]): string | undefined {
    for (const v of vals) {
        const s = str(v);
        if (s !== undefined) return s;
    }
    return undefined;
}

/**
 * Parse a `per_question_json` payload into items.
 *
 * THE ID RULE IS LOad-BEARING: `question_id ?? id ?? question ?? q{i+1}`. The
 * evidence verdict is keyed by whatever this returns, so any consumer resolving
 * ids differently silently loses flags. That is why there is only one copy.
 *
 * Accepts a JSON string (the moat body is string leaves only), a bare array, or
 * an object nesting the rows under `items` / `questions` / `per_question`.
 */
export function parseGradesheet(raw: unknown): GradeItem[] {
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
        value = o.items ?? o.questions ?? o.per_question ?? [];
    }
    if (!Array.isArray(value)) return [];

    const items: GradeItem[] = [];
    for (const [i, row] of value.entries()) {
        if (!row || typeof row !== "object" || Array.isArray(row)) continue;
        const o = row as Record<string, unknown>;
        const awarded = num(o.awarded ?? o.score ?? o.points);
        const max = num(o.max ?? o.max_points ?? o.out_of);
        // A row without usable numbers is not an item.
        if (awarded === null || max === null) continue;
        const evidence = firstStr(o.evidence_quote, o.evidence, o.quote);
        const criterion = firstStr(o.rubric_criterion, o.criterion);
        const confidence = num(o.confidence);
        items.push({
            question_id: firstStr(o.question_id, o.id, o.question) ?? `q${i + 1}`,
            ...(str(o.prompt) ? { prompt: str(o.prompt) } : {}),
            awarded,
            max,
            ...(evidence ? { evidence_quote: evidence } : {}),
            ...(criterion ? { rubric_criterion: criterion } : {}),
            ...(confidence !== null ? { confidence } : {}),
            ...(str(o.clarify_code) ? { clarify_code: str(o.clarify_code) } : {}),
        });
    }
    return items;
}

// ── Exam paper ──────────────────────────────────────────────────────────────

/** Display aliases only — papers may name any type; this is not an allow-list. */
export const EXAM_QUESTION_TYPES = ["mcq", "short_answer", "true_false", "fill_blank"] as const;
export type ExamQuestionType = (typeof EXAM_QUESTION_TYPES)[number];

const EXAM_QUESTION_TYPE_SET = new Set<string>(EXAM_QUESTION_TYPES);

const TRUE_FALSE_KEYS = new Set([
    "true",
    "false",
    "t",
    "f",
    "yes",
    "no",
    "正しい",
    "誤り",
    "はい",
    "いいえ",
]);

export interface ExamQuestion {
    stem?: string;
    question?: string;
    /** Author-defined kind (`mcq`, `essay`, …). When absent, inferred from shape. */
    type?: string;
    choices?: unknown;
    options?: unknown;
    answer?: string;
    correct?: string;
    points?: number | string;
    /** §5.2 author-declared difficulty target (easy|standard|hard, EN or JA).
     *  Carried, never inferred — `difficultyOf` only normalizes spelling. */
    difficulty?: string;
}

export type ExamDifficulty = "easy" | "standard" | "hard";

const DIFFICULTY_ALIASES: Record<string, ExamDifficulty> = {
    easy: "easy",
    basic: "easy",
    "基礎": "easy",
    "易": "easy",
    standard: "standard",
    medium: "standard",
    normal: "standard",
    "標準": "standard",
    "中": "standard",
    hard: "hard",
    difficult: "hard",
    advanced: "hard",
    "応用": "hard",
    "発展": "hard",
    "難": "hard",
};

/**
 * Normalized author-declared difficulty, or null when absent/unrecognized.
 * ONE rule for both sides (the E-024 lesson): the seal card and the server
 * proxy check must read the same target from the same field.
 */
export function difficultyOf(q: ExamQuestion): ExamDifficulty | null {
    const raw = str(q.difficulty)?.trim().toLowerCase();
    if (!raw) return null;
    return DIFFICULTY_ALIASES[raw] ?? DIFFICULTY_ALIASES[raw.normalize("NFKC")] ?? null;
}

export function isExamQuestionType(v: unknown): v is ExamQuestionType {
    return typeof v === "string" && EXAM_QUESTION_TYPE_SET.has(v);
}

/** Parse a `questions_json` payload (string or already-parsed) into questions. */
export function parseExamQuestions(raw: unknown): ExamQuestion[] {
    let value: unknown = raw ?? "[]";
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

export function choicesOf(q: ExamQuestion): string[] {
    const raw = Array.isArray(q.choices) ? q.choices : Array.isArray(q.options) ? q.options : [];
    return raw.map((c) => (typeof c === "string" ? c.trim() : String(c ?? "").trim()));
}

export function answerOf(q: ExamQuestion): string | undefined {
    return firstStr(q.answer, q.correct);
}

export function stemOf(q: ExamQuestion): string {
    return firstStr(q.stem, q.question) ?? "";
}

/** Usable numeric weightage, including the string `"4"` the model often emits. */
export function pointsOf(q: ExamQuestion): number | null {
    if (q.points === undefined || q.points === null || q.points === "") return null;
    return num(q.points);
}

/**
 * Declared type if the paper named one; otherwise inferred from shape so older
 * papers without a type field still label. Inference is display-only — it is
 * not an allow-list of kinds the author may use.
 */
export function questionTypeOf(q: ExamQuestion): string {
    const declared = str(q.type);
    if (declared) return declared;
    const choices = choicesOf(q).filter((c) => c !== "");
    const stem = stemOf(q);
    if (choices.length === 2) {
        const keys = choices.map(sameTextKey);
        if (keys.every((k) => TRUE_FALSE_KEYS.has(k))) return "true_false";
    }
    if (choices.length >= 2) return "mcq";
    if (/_{3,}|（\s*）|\(\s*\)|【\s*】/.test(stem) || /blank|空欄|fill.?in/i.test(stem)) {
        return "fill_blank";
    }
    return "short_answer";
}

export function examTypeCounts(questions: ExamQuestion[]): Record<string, number> {
    const counts: Record<string, number> = {};
    for (const q of questions) {
        const type = questionTypeOf(q);
        counts[type] = (counts[type] ?? 0) + 1;
    }
    return counts;
}

/**
 * Does the recorded answer identify this choice? A letter (B), a 0-based index,
 * the choice text itself, or a "B. text" prefix.
 *
 * BOTH SIDES MUST AGREE. The card highlights the correct option with this rule
 * and the server flags `answer_not_in_choices` with it: stricter on the server
 * and it warns about a key the UI highlights; looser and a broken key ships
 * unflagged. One copy makes disagreement impossible.
 */
export function isCorrectOption(choice: string, index: number, q: ExamQuestion): boolean {
    const ans = answerOf(q);
    if (!ans) return false;
    const letter = String.fromCharCode(65 + index);
    if (ans.toUpperCase() === letter) return true;
    if (ans === String(index)) return true;
    if (ans === choice.trim()) return true;
    const prefixed = `${letter}. ${choice}`.trim();
    if (ans === prefixed || ans.startsWith(`${letter}.`)) return true;
    return false;
}

/**
 * Comparison key for "is this the same text?". Whitespace is REMOVED, not
 * collapsed: Japanese carries no inter-word spaces, so 「光合成とは何か。」 and
 * 「光合成とは 何か。」 are the same question, and a collapse-to-one-space rule
 * would call them different.
 */
export function sameTextKey(s: string): string {
    return s.replace(/\s+/g, "").toLowerCase();
}
