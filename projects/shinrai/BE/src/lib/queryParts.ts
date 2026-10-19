/**
 * queryParts.ts — search a message with two separate questions as two questions.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * One embedding of a two-topic sentence lands between the topics and the stronger one wins: "In the TPC brochure, what is the website
 * on the Contact Us page and what share of the CSE batch specializes in AI&ML?" retrieved six passages about the chart and none about
 * the contact page, so the Assistant answered half and said it could not find the rest. Asked alone, the contact question finds page 25
 * first. So a message that clearly holds several questions is searched part by part and the results are interleaved.
 *
 * Deliberately NOT the LLM query rewrite (`SHINRAI_MULTIQUERY`, measured harmful, off): this is a deterministic split that fires only
 * on a second question mark or ", and what/which/who/where/when/why/how …", and leaves every single-question message byte-identical.
 */
import type { BrainResult, GroundedSearch, SectionExpansion } from "./gbrainClient.ts";

const MAX_PARTS = 3;
const MIN_WORDS = 3;
const MIN_CHARS = 12;
const QUESTION_WORD = "(?:what|which|who|whom|whose|where|when|why|how)";
const SCOPE_START = /^(?:in|on|from|within|under|according to|for|regarding|about|per)\b/i;
const SCOPE_PHRASE = /^((?:in|on|from|within|under|according to|for|regarding|about|per)\s+[^,?]{3,80},\s*)/i;

function wordCount(s: string): number {
    return s.split(/\s+/).filter(Boolean).length;
}

/** The questions in `query` (one element when it holds a single ask). */
export function splitCompoundQuestion(query: string): string[] {
    const q = query.trim();
    if (!q) return [];
    const raw: string[] = [];
    for (const sentence of q.split(/(?<=\?)\s+/)) {
        raw.push(...sentence.split(new RegExp(`,?\\s+and\\s+(?=${QUESTION_WORD}\\b)|;\\s+(?=${QUESTION_WORD}\\b)`, "i")));
    }
    const parts = raw.map((p) => p.trim().replace(/^(?:and|also|then)\s+/i, "")).filter(Boolean);
    if (parts.length < 2 || parts.some((p) => wordCount(p) < MIN_WORDS || p.length < MIN_CHARS)) return [q];
    const scope = SCOPE_PHRASE.exec(parts[0])?.[1] ?? "";
    return parts.slice(0, MAX_PARTS).map((p, i) => (i > 0 && scope && !SCOPE_START.test(p) ? `${scope}${p}` : p));
}

/**
 * One grounded result from several: rows interleaved by rank (so every question is represented), deduplicated by chunk, capped at
 * `topK`; parent sections kept once; table neighbours dropped (their [n] refs belong to a single ranking). It abstains only if every
 * part did, and reports `failed` only if every part failed.
 */
export function interleaveGrounded(parts: GroundedSearch[], topK: number): GroundedSearch {
    const results: BrainResult[] = [];
    const seen = new Set<string>();
    const longest = Math.max(0, ...parts.map((p) => p.results.length));
    for (let rank = 0; rank < longest && results.length < topK; rank++) {
        for (const p of parts) {
            const r = p.results[rank];
            if (r && !seen.has(r.chunk_id) && results.length < topK) {
                seen.add(r.chunk_id);
                results.push(r);
            }
        }
    }
    const sections: SectionExpansion[] = [];
    const sectionKeys = new Set<string>();
    for (const p of parts) {
        for (const s of p.sections) {
            const key = `${s.document_id}|${s.section_id}`;
            if (!sectionKeys.has(key)) {
                sectionKeys.add(key);
                sections.push(s);
            }
        }
    }
    const allFailed = parts.length > 0 && parts.every((p) => p.failed === true);
    return {
        results,
        sections,
        tableNeighbours: [],
        abstained: results.length === 0,
        ...(allFailed ? { failed: true } : {}),
    };
}
