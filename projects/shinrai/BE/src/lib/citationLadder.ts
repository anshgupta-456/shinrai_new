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
// A decimal written without its leading zero (".145 cents", "$.08") is a figure too: measured 2026-11-06, an e-mail's ".145" never
// matched the answer's "0.145", so the answer got no source. A dot after a letter or digit ("v.2", "file.145") is not one.
const NUM_RE = /(?<![A-Za-z0-9.])(?:[-+]?\d{1,12}(?:,\d{3})*(?:\.\d+)?|\.\d+)/g;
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
    // True while the previous thing seen was a marker (blank text between markers does not interrupt a run): "[1][3]" is ONE run
    // that makes ONE claim, the text before it. The second marker must not borrow the NEXT sentence's figure as its claim.
    let inRun = false;
    for (let i = 0; i < parts.length; i++) {
        const p = parts[i];
        // A grouped marker claims the same window for every ref it carries:
        // "revenue rose 12% [1, 2]" is a 12% claim against BOTH sources.
        if (refsInMarker(p).includes(ref)) {
            const afterRaw = parts[i + 1] ?? "";
            // Text AFTER a marker is its claim only to the end of its own line ("[1] Revenue rose 12%"); the next bullet is another claim.
            const after = inRun || REF_MARKER_ONLY_RE.test(afterRaw) ? "" : (afterRaw.split("\n")[0] ?? "");
            const window = extractNumbers(before).length > 0 ? before : before + after;
            return extractNumbers(window);
        }
        if (REF_MARKER_ONLY_RE.test(p)) {
            inRun = true;
        } else if (p.trim()) {
            before = p;
            inRun = false;
        }
    }
    return [];
}

// "(p. 25)", "page 25", "pages 24-25", "pp. 24–25": where a fact sits, not a figure the cited passage has to contain.
const PAGE_REF_RE = /\b(?:pp?|pages?)\.?\s*\d{1,4}(?:\s*[-–]\s*\d{1,4})?(?!\s*(?:pages?|pp?)\b)(?![\d,.]*\d)/gi;

function extractNumbers(text: string): string[] {
    const out: string[] = [];
    // A numbered-list marker at the start of a line ("1. ", "2) ", "- 3. ") is formatting, not a figure.
    const withoutMarkers = text.replace(PAGE_REF_RE, " ").replace(/^[ \t]*(?:[-*•][ \t]+)?\d{1,2}[.)][ \t]+/gm, " ");
    for (const m of withoutMarkers.matchAll(NUM_RE)) {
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

// ── inferred sources: an answer that cites nothing still shows the passages that support it ──────────────────────────────────────────
// The verifier above only checks [n] markers the model chooses to write. A grounded answer with none showed no Sources row although the
// passages it was built from were stored with the turn (live 2026-10-16: the website and the 73%). Support is decided from the text:
// a passage is a source when the answer's own numbers, URLs and e-mail addresses (its "anchors"), or — for prose — its distinctive words,
// are found in it. Never invented: nothing matching means nothing attached, and a refusal gets no sources at all.

const MAX_INFERRED = 4;
const URL_OR_EMAIL_RE = /https?:\/\/[^\s)\]>,;]+|\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+/gi;
const WORD_RE = /[A-Za-z][A-Za-z'’-]{4,}/g;
const REFUSAL_RE =
    /\b(?:cannot|can't|can not|couldn't|could not|unable to|not able to)\s+(?:find|locate|see|determine|answer)\b|\bno (?:information|mention|record|data|results?|relevant)\b|\bnot (?:found|mentioned|provided|available)\b|\bdo(?:es)? not (?:contain|include|mention|provide|list|specify|have)\b|\bdon't (?:contain|include|mention|have)\b|\bno excerpts?\b|\bnone of the (?:retrieved|provided|available)\b|\bdo(?:es)? not exist in\b|\bis not (?:present|included) in\b/i;
const OPENING_BOUNDARY_RE = /[.!?]["'”’)]?\s|\n/g;
const MIN_OPENING_CHARS = 25;

/**
 * A refusal says so at once ("I cannot find…", "The excerpts do not contain…", "No excerpt… contains…"), so only the answer's opening
 * sentence decides it. Searching the whole answer took a negative FACT for a refusal — "she does not have the opportunity to work in
 * energy" — and that answer lost every source. Measured 2026-11-06 on 88 answers to questions the corpus cannot answer and 704 answers
 * judged correct: the opening catches all 80 genuine refusals (the other 8 answered from a copy or a sibling e-mail) and mistakes 3
 * correct answers for one; the whole-answer test missed 3 refusals and mistook 8.
 */
function isRefusal(answer: string): boolean {
    const text = answer.trim();
    let end = text.length;
    for (const m of text.matchAll(OPENING_BOUNDARY_RE)) {
        const cut = (m.index ?? 0) + m[0].length;
        if (cut >= MIN_OPENING_CHARS) {
            end = cut;
            break;
        }
    }
    return REFUSAL_RE.test(text.slice(0, end));
}
const STOP = new Set(
    "about above after again against based because before being below between brochure could document documents excerpt excerpts following from here information into other provided shown since should their there these they this those through under until using which while would your answer according page pages source sources details related includes include included overall specifically".split(" "),
);

function normUrl(u: string): string {
    return u.toLowerCase().replace(/[.:,;)\]]+$/, "").replace(/\/+$/, "");
}

function distinctiveWords(text: string): Set<string> {
    const out = new Set<string>();
    for (const m of text.matchAll(WORD_RE)) {
        const w = m[0].toLowerCase().replace(/['’]s$/, "");
        if (w.length >= 5 && !STOP.has(w)) out.add(w);
    }
    return out;
}

// ── stale numbers: a marker that names no source of THIS turn ──────────────────────────────────────────────────────────────────────
// In a conversation the model sees its earlier answers, and it reuses their numbers: live 2026-11-06 a follow-up quoted the right
// passage word for word and cited it "[12]" — the number that passage had one turn earlier — while this turn's sources ran [1]–[10] and
// the passage was [3]. The verifier calls such a marker unsupported, and the user gets a chip that leads nowhere. Repair decides from the
// text, exactly as inferCitations does: the claim next to the stale number is matched against this turn's passages; the number becomes
// the passage(s) holding the claim, or is removed when none does. A number that names a real source is never touched.

export interface CitationRepair {
    content: string;
    /** One entry per marker that named a source this turn does not have: its numbers before and after. */
    changes: { from: number[]; to: number[] }[];
}

const MAX_REPLACEMENTS = 2;
const SENTENCE_END_RE = /[.!?]["'”’)]?\s+/g;

/** The claim a marker stands for: the sentence it ends (on its own line); `after` is the text it introduces, up to the next marker. */
function claimAround(answer: string, start: number, end: number): { before: string; after: string } {
    const lineStart = answer.lastIndexOf("\n", start - 1) + 1;
    const line = answer.slice(lineStart, start);
    const sentences = line.split(SENTENCE_END_RE).filter((s) => s.replace(/[\s*_>"'“”]/g, "").length > 0);
    const before = sentences.length ? sentences[sentences.length - 1]! : "";
    const rest = answer.slice(end, end + 1200);
    const next = rest.search(REF_RE);
    const upToNext = next >= 0 ? rest.slice(0, next) : rest;
    const paragraphs = upToNext.split(/\n\s*\n/);
    return { before, after: paragraphs.slice(0, 2).join("\n\n") };
}

export function repairCitationMarkers(
    answer: string,
    citations: AnswerCitation[],
    textByRef: Record<number, string> | undefined,
): CitationRepair {
    if (!answer || citations.length === 0) return { content: answer, changes: [] };
    const known = new Set(citations.map((c) => c.ref));
    const changes: CitationRepair["changes"] = [];
    let out = "";
    let last = 0;
    for (const m of answer.matchAll(REF_RE)) {
        const refs = refsInMarker(m[0]);
        if (refs.length === 0 || refs.every((r) => known.has(r))) continue;
        const start = m.index ?? 0;
        const end = start + m[0].length;
        // The numbers inside markers are not claims: "[12]" must not make a passage holding "12" a source.
        const { before, after } = claimAround(answer, start, end);
        const supporting = (window: string) =>
            textByRef ? inferCitations(window.replace(REF_RE, " "), citations, textByRef).map((v) => v.ref) : [];
        let found = supporting(before);
        if (found.length === 0) found = supporting(`${before} ${after}`);
        const next = [...new Set([...refs.filter((r) => known.has(r)), ...found.slice(0, MAX_REPLACEMENTS)])];
        changes.push({ from: refs, to: next });
        let cut = start;
        if (next.length === 0) while (cut > last && (answer[cut - 1] === " " || answer[cut - 1] === "\t")) cut--;
        out += answer.slice(last, cut) + (next.length ? `[${next.join(", ")}]` : "");
        last = end;
    }
    if (changes.length === 0) return { content: answer, changes };
    return { content: out + answer.slice(last), changes };
}

export function inferCitations(
    answer: string,
    citations: AnswerCitation[],
    textByRef: Record<number, string> | undefined,
): CitationVerificationEvent[] {
    if (!textByRef || citations.length === 0 || !answer.trim() || isRefusal(answer)) return [];
    const urls = [...new Set([...answer.matchAll(URL_OR_EMAIL_RE)].map((m) => normUrl(m[0])))];
    const answerNoUrls = answer.replace(URL_OR_EMAIL_RE, " ");
    const numbers = [...new Set(extractNumbers(answerNoUrls))];
    const anchors = [...urls.map((u) => `u:${u}`), ...numbers.map((n) => `n:${n}`)];
    const words = distinctiveWords(answerNoUrls);

    type Scored = { ref: number; hits: Set<string>; wordFrac: number; strong: boolean };
    const scored: Scored[] = [];
    for (const c of citations) {
        const text = textByRef[c.ref];
        if (!text || !text.trim()) continue;
        const lower = text.toLowerCase();
        const have = new Set(extractNumbers(text));
        const hits = new Set<string>();
        let strong = false;
        for (const u of urls) {
            if (lower.includes(u)) {
                hits.add(`u:${u}`);
                strong = true;
            }
        }
        for (const n of numbers) {
            if (have.has(n)) {
                hits.add(`n:${n}`);
                if (n.replace(/\D/g, "").length >= 3) strong = true;
            }
        }
        const chunkWords = distinctiveWords(text);
        let shared = 0;
        for (const w of words) if (chunkWords.has(w)) shared++;
        // A URL/address or a number of 3+ digits is evidence by itself; a short number counts only beside a shared distinctive word.
        scored.push({ ref: c.ref, hits, wordFrac: words.size ? shared / words.size : 0, strong: strong || (hits.size > 0 && shared >= 1) });
    }

    let chosen: Scored[];
    if (anchors.length > 0) {
        const withHits = scored.filter((s) => s.hits.size > 0 && s.strong);
        const best = Math.max(0, ...withHits.map((s) => s.hits.size));
        const floor = Math.max(1, Math.ceil(best * 0.5));
        chosen = withHits.filter((s) => s.hits.size >= floor).sort((a, b) => b.hits.size - a.hits.size || a.ref - b.ref).slice(0, MAX_INFERRED);
        const covered = new Set(chosen.flatMap((s) => [...s.hits]));
        const coverage = anchors.length ? covered.size / anchors.length : 0;
        const status: CitationVerification = coverage >= 0.999 ? "supported" : "partial";
        return chosen
            .sort((a, b) => a.ref - b.ref)
            .map((s) => ({ type: "citation_verification" as const, ref: s.ref, status, trust_score: status === "supported" ? 1 : Math.round(coverage * 100) / 100 }));
    }
    // Prose with no numbers or addresses: attribute by distinctive-word overlap (at least three words and 40% of them).
    chosen = scored
        .filter((s) => s.wordFrac >= 0.4 && Math.round(s.wordFrac * words.size) >= 3)
        .sort((a, b) => b.wordFrac - a.wordFrac || a.ref - b.ref)
        .slice(0, MAX_INFERRED);
    return chosen
        .sort((a, b) => a.ref - b.ref)
        .map((s) => ({
            type: "citation_verification" as const,
            ref: s.ref,
            status: (s.wordFrac >= 0.8 ? "supported" : "partial") as CitationVerification,
            trust_score: Math.round(s.wordFrac * 100) / 100,
        }));
}
