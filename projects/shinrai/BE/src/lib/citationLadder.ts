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

// A marker is ONE bracket carrying one or more comma-separated refs. The model
// writes "[1, 2]" as readily as "[1][2]", and a single-ref pattern matched
// neither the grouped form nor anything inside it — so a grouped citation was
// invisible to this verifier: text that LOOKS cited while nothing was checked.
// Keep in lockstep with the FE splitter (frontend trace/Markdown.tsx).
const REF_MARKER_SRC = /\[\d+(?:\s*,\s*\d+)*\]/.source;
const REF_RE = new RegExp(REF_MARKER_SRC, "g");
const REF_MARKER_SPLIT_RE = new RegExp(`(${REF_MARKER_SRC})`);
const REF_MARKER_ONLY_RE = new RegExp(`^${REF_MARKER_SRC}$`);

/** Every ref carried by one marker: "[1]" → [1]; "[1, 2]" → [1, 2]. */
export function refsInMarker(marker: string): number[] {
    if (!REF_MARKER_ONLY_RE.test(marker)) return [];
    const parts = marker.slice(1, -1).split(",").map((p) => p.trim());
    if (parts.length === 1) {
        // A lone [n] keeps its historical, permissive parse ([100], [007]).
        const n = Number(parts[0]);
        return Number.isInteger(n) && n > 0 ? [n] : [];
    }
    // A GROUP is stricter, because "[1,000]" is a formatted number in brackets,
    // not a citation of refs 1 and 0. Real refs are small unpadded indices into
    // agent_sources (top_k caps at 50), so every element must be 1..99 with no
    // leading zero; anything else means the bracket is prose, not a citation.
    const refs: number[] = [];
    for (const raw of parts) {
        if (!/^[1-9]\d?$/.test(raw)) return [];
        refs.push(Number(raw));
    }
    return refs;
}
const NUM_RE = /(?<![A-Za-z0-9.])[-+]?\d{1,12}(?:,\d{3})*(?:\.\d+)?/g;
const YEAR_RE = /^(?:19|20)\d{2}$/;

/** Extract unique 1-based citation refs from the assistant answer. */
export function extractCitationRefs(answer: string): number[] {
    const seen = new Set<number>();
    for (const m of answer.matchAll(REF_RE)) {
        for (const n of refsInMarker(m[0])) seen.add(n);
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
    const parts = answer.split(REF_MARKER_SPLIT_RE);
    let before = "";
    for (let i = 0; i < parts.length; i++) {
        const p = parts[i];
        // A grouped marker claims the same window for every ref it carries:
        // "revenue rose 12% [1, 2]" is a 12% claim against BOTH sources.
        if (refsInMarker(p).includes(ref)) {
            const afterRaw = parts[i + 1] ?? "";
            const after = REF_MARKER_ONLY_RE.test(afterRaw) ? "" : afterRaw;
            const window = extractNumbers(before).length > 0 ? before : before + after;
            return extractNumbers(window);
        }
        before = REF_MARKER_ONLY_RE.test(p) ? "" : p;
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
