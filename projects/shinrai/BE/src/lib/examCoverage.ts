/**
 * examCoverage.ts — §5.2: which source sections does the paper actually test?
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Deterministic, no model: sections come from GBrain's Stage-5/6 section tree
 * (`/document/sections`), and a question is attributed to a section when its
 * content tokens (the SAME token law as D-008 stem grounding) occur in that
 * section's text. The teacher sees "3 of 7 sections untested" plus the paths —
 * a coverage MAP, not a quality judgement. A document with no section rows is
 * reported `no_sections` (unstructured / pre-migration), never as covered.
 * Advisory only; the human gate remains the only authority.
 */
import {
    answerOf,
    choicesOf,
    isCorrectOption,
    parseExamQuestions,
    stemOf,
    type ExamQuestion,
} from "../../../shared/educationContract.ts";
import { mergeApprovalMeta } from "./approvalMeta.ts";
import { documentSections, type DocumentSection } from "./gbrainClient.ts";
import { parseSourceFileIds, stemContentTokens } from "./examSource.ts";
import { isLocalFirst } from "./localFirst/config.ts";
import { openLocalChatStore } from "./localFirst/chats.ts";
import { getDb } from "../db/shinraiDb.ts";
import type { Product } from "./product.ts";

/** Coverage is judged over headings at this depth or shallower; deeper levels
 *  are structure, not syllabus. Falls back to ALL sections when a flat doc
 *  has only deep (or only level-1) rows. */
const COVERAGE_MAX_LEVEL = 2;
/** Cap the uncovered list — a 100-section appendix must not drown the card. */
const UNCOVERED_CAP = 12;

export interface CoverageSectionInput {
    section_path: string;
    level: number;
    text: string;
}

export interface ExamCoverageVerdict {
    /** "ok" — every syllabus section is touched · "gaps" — some are not ·
     *  "no_sections" — the sources carry no section tree (not a coverage claim). */
    state: "ok" | "gaps" | "no_sections";
    sections_total: number;
    sections_covered: number;
    /** Untested section paths (capped), the teacher's syllabus gap list. */
    uncovered: string[];
    uncovered_truncated: boolean;
    /** 1-based question indices that matched NO section — either off-syllabus
     *  or worded far from the source (a look-here signal, not a defect claim). */
    unattributed_questions: number[];
}

function questionTokens(q: ExamQuestion): string[] {
    const tokens = stemContentTokens(stemOf(q));
    const choices = choicesOf(q).filter((c) => c !== "");
    const keyed = choices.length > 0
        ? choices.find((choice, i) => isCorrectOption(choice, i, q))
        : answerOf(q);
    if (keyed) tokens.push(...stemContentTokens(keyed));
    return [...new Set(tokens)];
}

/** Same hit law as D-008 stem grounding: ≥2 tokens for a rich question, ≥1 for
 *  a terse one — but against ONE section's text instead of the whole source. */
function coversSection(tokens: string[], sectionText: string): boolean {
    if (tokens.length === 0 || !sectionText.trim()) return false;
    const hay = sectionText.toLowerCase();
    const hits = tokens.filter((t) => hay.includes(t.toLowerCase()) || sectionText.includes(t));
    const need = tokens.length >= 4 ? 2 : 1;
    return hits.length >= need;
}

/** Pure coverage computation — exported for the unit tests. */
export function computeExamCoverage(
    questions: ExamQuestion[],
    sections: readonly CoverageSectionInput[],
): ExamCoverageVerdict {
    const usable = sections.filter((s) => s.section_path.trim() && s.text.trim());
    if (usable.length === 0) {
        return {
            state: "no_sections",
            sections_total: 0,
            sections_covered: 0,
            uncovered: [],
            uncovered_truncated: false,
            unattributed_questions: [],
        };
    }
    // Judge over the syllabus depth; fall back to everything when the tree is
    // flat or heading levels never reached that depth.
    let syllabus = usable.filter((s) => s.level <= COVERAGE_MAX_LEVEL);
    if (syllabus.length === 0) syllabus = usable;

    const perQuestion = questions.map(questionTokens);
    const covered = new Set<string>();
    const attributed = new Set<number>();
    for (const s of syllabus) {
        for (let i = 0; i < perQuestion.length; i++) {
            if (coversSection(perQuestion[i], s.text)) {
                covered.add(s.section_path);
                attributed.add(i);
            }
        }
    }
    const uncoveredAll = syllabus
        .map((s) => s.section_path)
        .filter((p, i, arr) => arr.indexOf(p) === i) // dedupe repeated paths
        .filter((p) => !covered.has(p));
    const unattributed = questions
        .map((_, i) => i + 1)
        .filter((oneBased) => perQuestion[oneBased - 1].length > 0 && !attributed.has(oneBased - 1));

    const sectionPaths = new Set(syllabus.map((s) => s.section_path));
    return {
        state: uncoveredAll.length === 0 ? "ok" : "gaps",
        sections_total: sectionPaths.size,
        sections_covered: sectionPaths.size - uncoveredAll.length,
        uncovered: uncoveredAll.slice(0, UNCOVERED_CAP),
        uncovered_truncated: uncoveredAll.length > UNCOVERED_CAP,
        unattributed_questions: unattributed,
    };
}

function handleFor(tenant: string, product: Product) {
    return isLocalFirst() ? openLocalChatStore(tenant, product) : getDb().open(tenant, product);
}

/**
 * Fire-and-forget: attach the coverage matrix to an exam_publish draft.
 * No sources → nothing to say (the `source` meta already reports `no_source`).
 */
export function checkExamCoverage(opts: {
    tenant: string;
    product: Product;
    draftId: string;
    body: Record<string, string>;
}): void {
    const { tenant, product, draftId, body } = opts;
    const ids = parseSourceFileIds(body.source_file_ids);
    if (ids.length === 0) return;

    void (async () => {
        const sections: CoverageSectionInput[] = [];
        for (const id of ids) {
            try {
                for (const s of await documentSections(tenant, product, id)) {
                    sections.push({ section_path: s.section_path, level: s.level, text: s.text });
                }
            } catch {
                /* fail-soft per file */
            }
        }
        const questions = parseExamQuestions(body.questions_json);
        const verdict = computeExamCoverage(questions, sections);
        try {
            mergeApprovalMeta(handleFor(tenant, product), draftId, { coverage: verdict });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[exam-coverage] meta write failed:", err);
        }
    })();
}
