/**
 * examDifficulty.ts — §5.2: deterministic proxy check of declared difficulty.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The author (persona or teacher) declares a per-item difficulty target
 * (`difficulty: easy|standard|hard`, EN or JA — normalized by the shared
 * contract). This module computes a PROXY difficulty from two deterministic
 * signals and flags only CONFIDENT contradictions:
 *
 *   answer-span depth   — the keyed answer occurring VERBATIM in the source is
 *                         a lookup signal (easy); a keyed answer nowhere in the
 *                         source demands synthesis (hard).
 *   distractor similarity — MCQ distractors nearly identical to the key make
 *                         discrimination hard; clearly-distinct ones easy.
 *
 * A proxy is a proxy: only the extreme disagreements (target hard, proxy easy —
 * or the reverse) are flagged, and the flag is ADVISORY on the seal card.
 * No model runs here; inference-answerability remains D-008's honest gap.
 */
import {
    answerOf,
    choicesOf,
    difficultyOf,
    isCorrectOption,
    type ExamDifficulty,
    type ExamQuestion,
} from "../../../shared/educationContract.ts";
import { quoteOccursIn } from "./actions/reasoning.ts";
import { MIN_QUOTE_CHARS_SHORT_ANSWER } from "./gradesheet.ts";

/** MCQ distractor similarity above this reads as hard discrimination. */
const SIM_HARD = 0.7;
/** …and below this as easy discrimination. */
const SIM_EASY = 0.5;

/** Char-bigram Dice between two normalized strings — a similarity METRIC local
 *  to this check (not a shared contract; the matching CONTRACTS stay single-
 *  copy in educationContract/gradesheet per D-003/D-004). */
export function choiceSimilarity(a: string, b: string): number {
    const na = a.normalize("NFKC").toLowerCase().replace(/\s+/g, "");
    const nb = b.normalize("NFKC").toLowerCase().replace(/\s+/g, "");
    if (na.length < 2 || nb.length < 2) return na === nb ? 1 : 0;
    const grams = (s: string) => {
        const m = new Map<string, number>();
        for (let i = 0; i < s.length - 1; i++) {
            const g = s.slice(i, i + 2);
            m.set(g, (m.get(g) ?? 0) + 1);
        }
        return m;
    };
    const ga = grams(na);
    const gb = grams(nb);
    let inter = 0;
    const [small, large] = ga.size <= gb.size ? [ga, gb] : [gb, ga];
    for (const [g, n] of small) inter += Math.min(n, large.get(g) ?? 0);
    return (2 * inter) / (na.length - 1 + (nb.length - 1));
}

export interface DifficultySignals {
    answer_in_source: boolean | null;
    max_distractor_similarity: number | null;
}

export interface DifficultyFlag {
    index: number;
    target: ExamDifficulty;
    proxy: ExamDifficulty;
    signals: DifficultySignals;
}

export interface ExamDifficultyVerdict {
    /** "ok" — no confident contradiction · "review" — some target contradicts
     *  its proxy · "no_targets" — no item declared a difficulty (not checked). */
    state: "ok" | "review" | "no_targets";
    checked: number;
    flagged: DifficultyFlag[];
    skipped_no_target: number;
    /** Per-declared-difficulty counts — the paper's difficulty mix at a glance. */
    mix: Record<ExamDifficulty, number>;
}

function proxyOf(signals: DifficultySignals): ExamDifficulty {
    const sim = signals.max_distractor_similarity;
    if (signals.answer_in_source === true && (sim === null || sim < SIM_EASY)) return "easy";
    if (signals.answer_in_source === false) return "hard";
    if (sim !== null && sim >= SIM_HARD) return "hard";
    return "standard";
}

function extremeMismatch(target: ExamDifficulty, proxy: ExamDifficulty): boolean {
    return (target === "hard" && proxy === "easy") || (target === "easy" && proxy === "hard");
}

/**
 * Pure verdict. `sourceText` may be empty — the answer-span signal then reads
 * `null` (unknown), never `false`: an unreadable source must not fabricate a
 * "demands synthesis" claim.
 */
export function verifyExamDifficulty(
    questions: ExamQuestion[],
    sourceText: string,
): ExamDifficultyVerdict {
    const flagged: DifficultyFlag[] = [];
    const mix: Record<ExamDifficulty, number> = { easy: 0, standard: 0, hard: 0 };
    let checked = 0;
    let skipped_no_target = 0;
    const hasSource = sourceText.trim().length > 0;

    questions.forEach((q, i) => {
        const target = difficultyOf(q);
        if (target === null) {
            skipped_no_target += 1;
            return;
        }
        mix[target] += 1;
        checked += 1;

        const choices = choicesOf(q).filter((c) => c !== "");
        const keyed = choices.length > 0
            ? choices.find((choice, ci) => isCorrectOption(choice, ci, q))
            : answerOf(q);

        let answer_in_source: boolean | null = null;
        if (hasSource && keyed) {
            const t = keyed.replace(/\s+/g, " ").trim();
            if (t.length >= MIN_QUOTE_CHARS_SHORT_ANSWER) {
                answer_in_source = quoteOccursIn(t, sourceText, MIN_QUOTE_CHARS_SHORT_ANSWER) !== null;
            } else if (t.length >= 2 && /[぀-ヿ一-鿿]/.test(t)) {
                // A 2–3 char CJK term (光合成, 呼吸…) is a real lookup signal —
                // kanji density carries meaning the 4-char EN floor was set for.
                answer_in_source = sourceText.normalize("NFKC").includes(t.normalize("NFKC"));
            }
        }

        let max_distractor_similarity: number | null = null;
        if (keyed && choices.length >= 2) {
            max_distractor_similarity = Math.max(
                ...choices.filter((c) => c !== keyed).map((c) => choiceSimilarity(keyed, c)),
            );
        }

        const signals: DifficultySignals = { answer_in_source, max_distractor_similarity };
        const proxy = proxyOf(signals);
        if (extremeMismatch(target, proxy)) {
            flagged.push({ index: i + 1, target, proxy, signals });
        }
    });

    return {
        state: checked === 0 ? "no_targets" : flagged.length === 0 ? "ok" : "review",
        checked,
        flagged,
        skipped_no_target,
        mix,
    };
}
