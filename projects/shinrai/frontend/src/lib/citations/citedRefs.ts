// Which sources an answer actually cites.
//
// The BE hands the client EVERYTHING it retrieved for a turn (agent_sources) — the top hits for the question, most of
// which an answer never uses. A "Sources" row listing all of them says an answer about one contract rests on a CV and
// a research paper. The row shows what the answer cites: the `[n]` markers in its own text.
//
// ONE parser for the inline chips (trace/Markdown.tsx) and for this filter, so they cannot disagree about what is a
// citation. Keep in lockstep with the BE verifier (BE/src/lib/citationLadder.ts) — a unit test compares them.
//
// Pure and dependency-free so the unit tests can import it without React or Next.

/** A marker is ONE bracket carrying one or more comma-separated refs: "[1]", "[1, 2]". */
export const REF_MARKER_SRC = /\[\d+(?:\s*,\s*\d+)*\]/.source;
const REF_MARKER_ONLY_RE = new RegExp(`^${REF_MARKER_SRC}$`);

/** Every ref carried by one marker: "[1]" → [1]; "[1, 2]" → [1, 2]; "[1,000]" (a number in brackets) → []. */
export function refsInMarker(marker: string): number[] {
    if (!REF_MARKER_ONLY_RE.test(marker)) return [];
    const parts = marker.slice(1, -1).split(",").map((p) => p.trim());
    if (parts.length === 1) {
        // A lone [n] keeps its historical, permissive parse ([100], [007]).
        const n = Number(parts[0]);
        return Number.isInteger(n) && n > 0 ? [n] : [];
    }
    // A GROUP is stricter, because "[1,000]" is a formatted number in brackets, not a citation of refs 1 and 0.
    // Real refs are small unpadded indices into agent_sources (top_k caps at 50), so every element must be 1..99 with
    // no leading zero; anything else means the bracket is prose, not a citation.
    const refs: number[] = [];
    for (const raw of parts) {
        if (!/^[1-9]\d?$/.test(raw)) return [];
        refs.push(Number(raw));
    }
    return refs;
}

/** The refs an answer cites, each once, ascending. */
export function citedRefs(content: string): number[] {
    const seen = new Set<number>();
    for (const m of content.matchAll(new RegExp(REF_MARKER_SRC, "g"))) {
        for (const n of refsInMarker(m[0])) seen.add(n);
    }
    return [...seen].sort((a, b) => a - b);
}

/** The citations the answer's text refers to, in their own order. None cited → none shown. */
export function citationsCitedIn<C extends { ref: number }>(content: string, citations: readonly C[]): C[] {
    const cited = new Set(citedRefs(content));
    return citations.filter((c) => cited.has(c.ref));
}

/**
 * The Sources row of an answer: the citations its text refers to; for an answer that names none, the passages the BE
 * matched to its text (citationLadder.inferCitations → citation_verification "supported" / "partial"). Never everything
 * retrieved, never a passage judged unsupported.
 */
export function citationsShown<C extends { ref: number }>(
    content: string,
    citations: readonly C[],
    verifications: Readonly<Record<number, string>> | undefined,
): C[] {
    const cited = citationsCitedIn(content, citations);
    if (cited.length > 0) return cited;
    return citations.filter((c) => {
        const v = verifications?.[c.ref];
        return v === "supported" || v === "partial";
    });
}
