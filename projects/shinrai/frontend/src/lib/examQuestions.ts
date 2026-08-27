/**
 * examQuestions.ts — re-export of the SHARED exam reading rules (D-004).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The rules used to live here AND in BE/src/lib/examPaper.ts. If they drifted,
 * the card would highlight a correct option the server had flagged as matching
 * no choice, or stay silent about a broken key. They now live once in
 * shared/educationContract.ts; this file remains only so existing imports keep
 * working.
 */
export {
    answerOf,
    choicesOf,
    examTypeCounts,
    isCorrectOption,
    parseExamQuestions,
    pointsOf,
    questionTypeOf,
    stemOf,
    type ExamQuestion,
    type ExamQuestionType,
} from "@core-education";

import {
    examTypeCounts,
    pointsOf,
    type ExamQuestion,
} from "@core-education";

const TYPE_LABEL: Record<string, { en: string; ja: string }> = {
    mcq: { en: "MCQ", ja: "選択" },
    short_answer: { en: "Short answer", ja: "記述" },
    true_false: { en: "True / False", ja: "正誤" },
    fill_blank: { en: "Fill in the blank", ja: "穴埋め" },
};

const MIX_UNIT: Record<string, { en: string; ja: string }> = {
    mcq: { en: "MCQ", ja: "選択" },
    short_answer: { en: "short", ja: "記述" },
    true_false: { en: "T/F", ja: "正誤" },
    fill_blank: { en: "fill-in", ja: "穴埋め" },
};

function displayType(type: string, locale: string, compact: boolean): string {
    const ja = locale.startsWith("ja");
    const known = compact ? MIX_UNIT[type] : TYPE_LABEL[type];
    if (known) return ja ? known.ja : known.en;
    return type.replace(/_/g, " ");
}

export function questionTypeLabel(type: string, locale: string): string {
    return displayType(type, locale, false);
}

export function questionTypeClass(type: string): string {
    return type.replace(/[^a-zA-Z0-9_-]+/g, "-").toLowerCase() || "item";
}

/** Compact paper line from the items that are actually on it. */
export function examPaperMixLine(questions: ExamQuestion[], locale: string): string {
    const ja = locale.startsWith("ja");
    const counts = examTypeCounts(questions);
    const parts: string[] = [];
    for (const [type, n] of Object.entries(counts)) {
        if (!n) continue;
        const unit = displayType(type, locale, true);
        parts.push(ja ? `${unit} ${n}` : `${n} ${unit}`);
    }
    let total = 0;
    let allPoints = questions.length > 0;
    for (const q of questions) {
        const p = pointsOf(q);
        if (p === null) {
            allPoints = false;
            break;
        }
        total += p;
    }
    if (allPoints) parts.push(ja ? `${total}点` : `${total} pts`);
    return parts.join(" · ");
}
