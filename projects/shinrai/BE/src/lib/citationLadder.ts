/**
 * citationLadder.ts — P4·9 TRUST chain (resolution + default-ON verifier stub).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * v1 verifier: deterministic, zero LLM — a [n] marker is "supported" when it
 * maps to a known agent_sources citation; "unsupported" when cited but unknown;
 * uncited sources are not emitted (no noise).
 */
import type {
    AnswerCitation,
    CitationVerification,
    CitationVerificationEvent,
} from "../../../events/protocol.ts";

const REF_RE = /\[(\d+)\]/g;
const NUM_RE = /(?<![A-Za-z0-9.])[-+]?\d{1,12}(?:,\d{3})*(?:\.\d+)?/g;
const YEAR_RE = /^(?:19|20)\d{2}$/;

/** Extract unique 1-based citation refs from the assistant answer. */
export function extractCitationRefs(answer: string): number[] {
    const seen = new Set<number>();
    for (const m of answer.matchAll(REF_RE)) {
        const n = Number(m[1]);
        if (Number.isInteger(n) && n > 0) seen.add(n);
    }
    return [...seen].sort((a, b) => a - b);
}

export type { CitationVerificationEvent };

export type CitationFaithfulness = {
    /** ref → chunk ``meta.numbers``. Absent or empty → skip the numeric check. */
    numbersByRef?: Record<number, string[]>;
};

/**
 * verifyCitations — default-ON second pass (no LLM). Maps each [n] in the
 * answer against the turn's agent_sources set. Optional Stage 7.3: when the
 * cited chunk has ``meta.numbers`` and the answer claims a number next to
 * that [n], the number must appear in the chunk (else ``partial``).
 */
export function verifyCitations(
    answer: string,
    citations: AnswerCitation[],
    faithfulness?: CitationFaithfulness,
): CitationVerificationEvent[] {
    if (citations.length === 0) return [];
    const byRef = new Map(citations.map((c) => [c.ref, c]));
    const refs = extractCitationRefs(answer);
    const numbersByRef = faithfulness?.numbersByRef;
    const out: CitationVerificationEvent[] = [];
    for (const ref of refs) {
        const hit = byRef.get(ref);
        if (!hit) {
            out.push({
                type: "citation_verification",
                ref,
                status: "unsupported",
                trust_score: 0,
            });
            continue;
        }
        const status = numericStatus(answer, ref, numbersByRef?.[ref]);
        out.push({
            type: "citation_verification",
            ref,
            status,
            trust_score: status === "supported" ? 1 : status === "partial" ? 0.5 : 0,
        });
    }
    return out;
}

function numericStatus(
    answer: string,
    ref: number,
    metaNums: string[] | undefined,
): CitationVerification {
    if (!metaNums || metaNums.length === 0) return "supported";
    const claimed = numbersInWindow(answer, ref);
    if (claimed.length === 0) return "supported";
    const have = new Set(metaNums.map(canonNumber).filter(Boolean));
    if (claimed.some((n) => have.has(n))) return "supported";
    return "partial";
}

function numbersInWindow(answer: string, ref: number): string[] {
    const parts = answer.split(/(\[\d+\])/);
    let before = "";
    for (let i = 0; i < parts.length; i++) {
        const p = parts[i];
        const m = /^\[(\d+)\]$/.exec(p);
        if (m && Number(m[1]) === ref) {
            const afterRaw = parts[i + 1] ?? "";
            const after = /^\[\d+\]$/.test(afterRaw) ? "" : afterRaw;
            const window = extractNumbers(before).length > 0 ? before : before + after;
            return extractNumbers(window);
        }
        before = /^\[\d+\]$/.test(p) ? "" : p;
    }
    return [];
}

function extractNumbers(text: string): string[] {
    const out: string[] = [];
    for (const m of text.matchAll(NUM_RE)) {
        const canon = canonNumber(m[0]);
        if (canon) out.push(canon);
    }
    return out;
}

function canonNumber(raw: string): string {
    const s = raw.trim().replace(/,/g, "").replace(/[x×倍%％]/gi, "");
    if (!s || YEAR_RE.test(s)) return "";
    const n = Number(s);
    return Number.isFinite(n) ? String(n) : "";
}
