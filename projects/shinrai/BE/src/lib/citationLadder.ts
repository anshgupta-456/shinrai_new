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
} from "../../../events/protocol.ts";

const REF_RE = /\[(\d+)\]/g;

/** Extract unique 1-based citation refs from the assistant answer. */
export function extractCitationRefs(answer: string): number[] {
    const seen = new Set<number>();
    for (const m of answer.matchAll(REF_RE)) {
        const n = Number(m[1]);
        if (Number.isInteger(n) && n > 0) seen.add(n);
    }
    return [...seen].sort((a, b) => a - b);
}

export interface CitationVerificationEvent {
    type: "citation_verification";
    ref: number;
    verdict: CitationVerification;
    confidence: number;
}

/**
 * verifyCitations — default-ON second pass (no LLM). Maps each [n] in the
 * answer against the turn's agent_sources set.
 */
export function verifyCitations(
    answer: string,
    citations: AnswerCitation[],
): CitationVerificationEvent[] {
    if (citations.length === 0) return [];
    const byRef = new Map(citations.map((c) => [c.ref, c]));
    const refs = extractCitationRefs(answer);
    const out: CitationVerificationEvent[] = [];
    for (const ref of refs) {
        const hit = byRef.get(ref);
        const verdict: CitationVerification = hit ? "supported" : "unsupported";
        out.push({
            type: "citation_verification",
            ref,
            verdict,
            confidence: hit ? 1 : 0,
        });
    }
    return out;
}
