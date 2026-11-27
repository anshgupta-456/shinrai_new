/**
 * gbrainClient.ts — THE single BE→GBrain HTTP seam (P9 consolidation).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * One client owns the whole contract with the loopback GBrain service:
 *   - base-URL resolution (SHINRAI_BRAIN_URL, trailing-slash trimmed; null when
 *     unset → every method treats grounding as OFF and fail-soft returns),
 *   - per-endpoint async methods (search / index / documentText / deleteDocument
 *     / remember / recall / listMemory),
 *   - the shared FAIL-SOFT policy: timeout via AbortSignal.timeout, try/catch,
 *     response validation, console.warn on non-200 with the SAME message
 *     prefixes the call sites used before this consolidation. NO method ever
 *     throws to the caller — each returns null / [] / "" / void on any failure.
 *
 * ns LAW: (tenant_id, product) is ALWAYS sent in the body exactly as the caller
 * passes it — never dropped, never defaulted. Separation lives in the GBrain
 * one-file-per-(tenant×product) store; the client just forwards the namespace.
 *
 * This is a PURE HTTP seam. The UNTRUSTED-fence + citation-shaping wrapper stays
 * in brainClient.groundInBrain; the route-level 200/{text:""} + 502/503 + 400
 * shaping stays in the routes. Sidecar calls (/render /preview /ingest
 * /transcribe) are a DIFFERENT service and are NOT part of this client.
 */
import type { Product } from "./product.ts";
import { isLocalFirst, localSearch, localDocumentText, localDeleteDocument, openLocalChatStore, openMirrorStore } from "./localFirst/index.ts";
import { extractedTextFromMeta } from "./extractedText.ts";

/** One ns-scoped search hit row, as GBrain /search returns it. */
export interface BrainResult {
    chunk_id: string;
    document_id: string;
    title: string;
    chunk_index: number;
    content: string;
    char_start: number;
    char_end: number;
    page_start: number;
    page_end: number;
    evidence_type: "chunk" | "table";
    table_index: number | null;
    bbox: [number, number, number, number] | null;
    score: number;
    /** Document-first RAG (Stage 4/5): the deterministic heading section this
     *  chunk sits in. Optional — a pre-section GBrain omits them (null/absent),
     *  and the citation shape is UNCHANGED (these never enter AnswerCitation). */
    section_id?: string | null;
    section_path?: string | null;
    /** Document ingest kind (`ocr` / `pdf` / `image` / …). Optional — older
     *  GBrain rows omit it; never required by validResult and never a citation field. */
    source_kind?: string | null;
    /** Clean cited span (Stage 1). Optional — pre-migration hits omit it. */
    primary_content?: string | null;
    /** Document identity card (Stage 4). Optional — never enters AnswerCitation. */
    identity?: Record<string, unknown> | null;
    /** Table-row / block metadata (Stage 5.2). Retrieval-only; never cited. */
    meta?: Record<string, unknown> | null;
}

/** One parent-section expansion row from /search (Stage 5 `expand_parents`):
 *  the reconstructed text of a hit's heading section, for grounding context. */
export interface SectionExpansion {
    document_id: string;
    section_id: string;
    section_path: string;
    heading: string;
    page_start: number | null;
    page_end: number | null;
    content: string;
    truncated: boolean;
}

/** Surrounding table_row siblings from /search (neighbour expansion).
 *  Sidecar only — never becomes an extra [n] citation. */
export interface TableNeighbourRow {
    row_index: number;
    content: string;
    hit: boolean;
    /** 1-based [n] of the cited hit this row is (sidecar only). */
    ref?: number;
}

export interface TableNeighbour {
    document_id: string;
    table_id: number;
    section_path: string;
    hit_refs: number[];
    rows: TableNeighbourRow[];
    truncated: boolean;
}

/** The top-ranked document, whole and in reading order (GBrain `whole_document`): every chunk a citable row. */
export interface WholeDocument {
    document_id: string;
    /** Characters of text the chunks show (overlap not counted). */
    chars: number;
    chunks: BrainResult[];
}

/** The richer grounding read: rows + optional parent-section expansions + the
 *  brain's honest abstention flag. Used by brainClient.groundInBrain only. */
export interface GroundedSearch {
    results: BrainResult[];
    sections: SectionExpansion[];
    tableNeighbours: TableNeighbour[];
    abstained: boolean;
    /** The search itself did not happen (unreachable, timeout, non-200, malformed) — as opposed to finding nothing. */
    failed?: boolean;
    /** The top-ranked document whole, when it was asked for and is short enough. */
    wholeDocument?: WholeDocument;
}

/** One durable semantic fact, as GBrain /memory/recall returns it. */
export interface RecalledFact {
    fact_id: string;
    content: string;
    source_ref: string;
}

export interface ListedMemoryFact extends RecalledFact {
    first_seen?: string;
    last_seen?: string;
    last_used?: string;
}

/** One index call's chunk payload (caller pre-shapes index/anchors). */
type IndexChunk = Record<string, unknown>;

export interface IndexArgs {
    document_id: string;
    title: string;
    /** Optional — carried through only when present (audio lane omits it). */
    source_kind?: string;
    chunks: IndexChunk[];
    /** Optional — table-lane payload; carried through only when present. */
    tables?: unknown[];
    /** Optional Stage-4 document identity card; GBrain sanitizes. */
    identity?: unknown;
    /** Optional W2.4 quality card; GBrain sanitizes. Never cited. */
    quality?: unknown;
}

/** Default per-endpoint timeouts (preserved per original call site). */
// Read when used, not when this module loads: a module-load read missed BE/.env (loadLocalEnv.ts).
const searchTimeoutMs = () => Number(process.env.SHINRAI_BRAIN_SEARCH_TIMEOUT_MS) || 5000;
const MEMORY_TIMEOUT_MS = 5000;
const DOCUMENT_TEXT_TIMEOUT_MS = 15_000;
const DELETE_TIMEOUT_MS = 15_000;
const INDEX_TIMEOUT_MS = 120_000;
const listMemoryTimeoutMs = () => Number(process.env.SHINRAI_BRAIN_SEARCH_TIMEOUT_MS) || 8000;
/** Default retrieval breadth (search top_k, recall k). */
export const TOP_K = 8;
const DEFAULT_TOP_K = TOP_K;

/** Resolve the GBrain base URL for a product plane (trailing-slash trimmed) or null when OFF. */
export function brainBaseUrl(product?: Product): string | null {
    // Local-first: laptop owns index + memory — never dial GBrain HTTP.
    if (isLocalFirst() && product !== "factory") return null;
    const url =
        product === "factory"
            ? process.env.SHINRAI_FACTORY_BRAIN_URL || process.env.SHINRAI_BRAIN_URL
            : process.env.SHINRAI_BRAIN_URL;
    return url ? url.replace(/\/+$/, "") : null;
}

/** True when retrieval/memory is available (local catalog or GBrain URL). */
export function brainAvailable(product?: Product): boolean {
    if (isLocalFirst() && product !== "factory") return true;
    return brainBaseUrl(product) !== null;
}

/** Validate one /search result row (the brain is OURS, but fail-closed is the
 *  house style — a malformed row drops the WHOLE grounding, never half). */
function validResult(r: unknown): r is BrainResult {
    if (typeof r !== "object" || r === null) return false;
    const o = r as Record<string, unknown>;
    return (
        typeof o.chunk_id === "string" &&
        typeof o.document_id === "string" &&
        typeof o.title === "string" &&
        typeof o.chunk_index === "number" &&
        typeof o.content === "string" &&
        typeof o.char_start === "number" &&
        typeof o.char_end === "number" &&
        typeof o.page_start === "number" &&
        typeof o.page_end === "number" &&
        (o.evidence_type === "chunk" || o.evidence_type === "table")
    );
}

function validFact(r: unknown): r is RecalledFact {
    return (
        typeof r === "object" &&
        r !== null &&
        typeof (r as RecalledFact).fact_id === "string" &&
        typeof (r as RecalledFact).content === "string"
    );
}

/** Validate one /search `sections[]` expansion row (fail-closed: a bad row is
 *  simply dropped from the expansion, never half-shaped into the prompt). */
function validExpansion(s: unknown): s is SectionExpansion {
    if (typeof s !== "object" || s === null) return false;
    const o = s as Record<string, unknown>;
    return (
        typeof o.document_id === "string" &&
        typeof o.section_id === "string" &&
        typeof o.section_path === "string" &&
        typeof o.content === "string"
    );
}

function validNeighbourRow(r: unknown): r is TableNeighbourRow {
    if (typeof r !== "object" || r === null) return false;
    const o = r as Record<string, unknown>;
    const refOk =
        o.ref === undefined ||
        (typeof o.ref === "number" && Number.isInteger(o.ref) && o.ref > 0);
    return (
        typeof o.row_index === "number" &&
        Number.isInteger(o.row_index) &&
        o.row_index >= 0 &&
        typeof o.content === "string" &&
        typeof o.hit === "boolean" &&
        refOk
    );
}

function validTableNeighbour(s: unknown): s is TableNeighbour {
    if (typeof s !== "object" || s === null) return false;
    const o = s as Record<string, unknown>;
    return (
        typeof o.document_id === "string" &&
        typeof o.table_id === "number" &&
        Number.isInteger(o.table_id) &&
        o.table_id >= 0 &&
        typeof o.section_path === "string" &&
        Array.isArray(o.hit_refs) &&
        o.hit_refs.every((n) => typeof n === "number" && Number.isInteger(n) && n > 0) &&
        Array.isArray(o.rows) &&
        o.rows.length > 0 &&
        o.rows.every(validNeighbourRow)
    );
}

/**
 * The whole document a /search returned, when it is well-formed and IS the top result's document: every part a
 * valid row of that one document. Anything else is dropped (the ranked results still ground the turn).
 */
function wholeDocumentOf(raw: unknown, results: BrainResult[]): WholeDocument | undefined {
    if (typeof raw !== "object" || raw === null || results.length === 0) return undefined;
    const o = raw as Record<string, unknown>;
    if (typeof o.document_id !== "string" || o.document_id !== results[0]!.document_id) return undefined;
    if (!Array.isArray(o.chunks) || o.chunks.length === 0 || !o.chunks.every(validResult)) return undefined;
    if (!o.chunks.every((c) => c.document_id === o.document_id)) return undefined;
    return { document_id: o.document_id, chars: typeof o.chars === "number" ? o.chars : 0, chunks: o.chunks };
}

function validListedFact(r: unknown): r is ListedMemoryFact {
    return validFact(r);
}

/** Options that let each /search call site keep its exact byte-for-behavior. */
export interface SearchOpts {
    /** top_k sent to GBrain (default 8). */
    topK?: number;
    /** request timeout (default 5000ms — groundInBrain's value). */
    timeoutMs?: number;
    /**
     * On a malformed-row body:
     *   - "strict": drop the WHOLE result set + warn (groundInBrain semantics).
     *   - "lenient": pass the raw rows straight through, no validation, no warn
     *     (omnisearch + the /brain/search proxy never validated).
     * Default "lenient".
     */
    validate?: "strict" | "lenient";
    /**
     * Warn-message prefix for a non-200. "brain" → groundInBrain's
     * `[brain] /search HTTP …` line; null → silent (omnisearch + proxy were
     * silent on non-200, the proxy/omnisearch shape their own response). Default null.
     */
    warnTag?: string | null;
    /**
     * Scope retrieval to ONE document (GBrain `/search` `document_id`). Used by
     * the runtime read channel's `brain_search` so an agent can search *inside*
     * a specific submission/rubric instead of the whole namespace — the
     * "doc-scoped when page-context pins a document" behaviour PRODUCT-DESIGN §3
     * specifies. Omitted → namespace-wide, exactly as before.
     */
    documentId?: string;
    /**
     * Scope retrieval to a SET of documents (GBrain `/search` `document_ids`, 1..200): a Corporate project's mail,
     * files and transcripts. Not combined with `documentId`. Omitted → namespace-wide.
     */
    documentIds?: string[];
}

/**
 * search — ns-scoped retrieval. FAIL-SOFT: returns [] when grounding is off,
 * GBrain is unreachable, the body is malformed under "strict", or nothing was
 * found. The caller decides what an empty array means (ungrounded turn / empty
 * knowledge panel / 502 proxy — the route keeps that shaping).
 *
 * Returns the raw result rows. Under validate:"strict" the rows are guaranteed
 * to satisfy BrainResult; under "lenient" they are passed through untouched
 * (typed BrainResult[] for the callers, exactly as the inline fetch did).
 */
function mapLocalHitsToBrainResults(
    hits: Awaited<ReturnType<typeof localSearch>>["results"],
): BrainResult[] {
    return hits.map((h, i) => {
        const bbox =
            Array.isArray(h.bbox) && h.bbox.length === 4
                ? (h.bbox.map(Number) as [number, number, number, number])
                : null;
        return {
            chunk_id: h.chunk_id,
            document_id: h.document_id,
            title: h.document_id,
            chunk_index: typeof h.chunk_index === "number" ? h.chunk_index : i,
            content: h.content,
            char_start: 0,
            char_end: h.content.length,
            page_start: typeof h.page_start === "number" ? h.page_start : 1,
            page_end: typeof h.page_end === "number" ? h.page_end : 1,
            evidence_type: "chunk",
            table_index: null,
            bbox,
            score: h.score,
        };
    });
}

export async function search(
    tenant: string,
    product: Product,
    query: string,
    opts: SearchOpts = {},
): Promise<BrainResult[]> {
    const topK = opts.topK ?? DEFAULT_TOP_K;
    const warnTag = opts.warnTag ?? null;

    // Local-first: laptop index (omnisearch + grounding inherit this seam).
    if (isLocalFirst()) {
        try {
            const local = await localSearch(tenant, product, query, { topK });
            let mapped = mapLocalHitsToBrainResults(local.results);
            // Doc-scoping must hold on BOTH planes. The local index has no
            // document_id parameter, so scope by post-filter exactly as
            // searchGrounded already does — otherwise a pinned document silently
            // widens to namespace-wide on the desktop appliance.
            if (opts.documentId !== undefined) {
                mapped = mapped.filter((r) => r.document_id === opts.documentId);
            }
            if (opts.documentIds !== undefined) {
                const keep = new Set(opts.documentIds);
                mapped = mapped.filter((r) => keep.has(r.document_id));
            }
            if (opts.validate === "strict" && !mapped.every(validResult)) {
                if (warnTag !== null) {
                    // eslint-disable-next-line no-console
                    console.warn(`[${warnTag}] malformed local-first /search results — ungrounded`);
                }
                return [];
            }
            return mapped;
        } catch (err) {
            if (warnTag !== null) {
                // eslint-disable-next-line no-console
                console.warn(
                    `[${warnTag}] local-first search failed (honest-skip): ${
                        err instanceof Error ? err.message : String(err)
                    }`,
                );
            }
            return [];
        }
    }

    const base = brainBaseUrl(product);
    if (base === null) return [];
    const timeoutMs = opts.timeoutMs ?? searchTimeoutMs();
    const mode = opts.validate ?? "lenient";
    try {
        const res = await fetch(`${base}/search`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(timeoutMs),
            body: JSON.stringify({
                tenant_id: tenant,
                product,
                query,
                top_k: topK,
                // Only send the key when scoping is requested — an explicit
                // `document_id: null` is a 422 at GBrain's validator.
                ...(opts.documentId ? { document_id: opts.documentId } : {}),
                ...(!opts.documentId && opts.documentIds ? { document_ids: opts.documentIds } : {}),
            }),
        });
        if (!res.ok) {
            if (warnTag !== null) {
                // eslint-disable-next-line no-console
                console.warn(`[${warnTag}] /search HTTP ${res.status} — turn proceeds ungrounded`);
            }
            return [];
        }
        const body = (await res.json()) as { results?: unknown };
        if (!Array.isArray(body.results)) return [];
        if (mode === "strict") {
            if (!body.results.every(validResult)) {
                if (warnTag !== null) {
                    // eslint-disable-next-line no-console
                    console.warn(`[${warnTag}] malformed /search results — turn proceeds ungrounded`);
                }
                return [];
            }
            return body.results;
        }
        return body.results as BrainResult[];
    } catch (err) {
        if (warnTag !== null) {
            // eslint-disable-next-line no-console
            console.warn(
                `[${warnTag}] unreachable (honest-skip): ${err instanceof Error ? err.message : String(err)}`,
            );
        }
        return [];
    }
}

/** Opt-in knobs for `searchGrounded` (absent → pre-Stage-6 request shape). */
export interface GroundedOpts {
    topK?: number;
    timeoutMs?: number;
    /** Scope to one document / one heading section (subtree). */
    documentId?: string;
    sectionId?: string;
    /** Scope to a set of documents (1..200; GBrain `document_ids`). Not combined with documentId. */
    documentIds?: string[];
    /** Evidence threshold → honest abstention when nothing clears it. */
    minScore?: number;
    /** Ask GBrain for each hit-section's reconstructed text. */
    expandParents?: boolean;
    /** Ask for the top document whole when the text it shows fits this many characters (0/absent: no). */
    wholeDocumentChars?: number;
}

/**
 * searchGrounded — the grounding-lane read used by brainClient.groundInBrain.
 * Like `search` (strict validation, the `[brain] …` warns, ns-scoped body) but
 * returns the RICHER shape groundInBrain needs: the rows PLUS the optional
 * parent-section expansions (Stage 5 `expand_parents`) and the brain's honest
 * `abstained` flag. FAIL-SOFT: off / unreachable / non-200 / malformed →
 * `{ results: [], sections: [], tableNeighbours: [], abstained: true }` (turn proceeds ungrounded,
 * never throws). Opt-in knobs default OFF, so with no opts the request body is
 * byte-identical to the pre-Stage-6 `{ tenant_id, product, query, top_k }`.
 */
export async function searchGrounded(
    tenant: string,
    product: Product,
    query: string,
    opts: GroundedOpts = {},
): Promise<GroundedSearch> {
    const empty: GroundedSearch = { results: [], sections: [], tableNeighbours: [], abstained: true };
    const failed: GroundedSearch = { ...empty, failed: true };
    const topK = opts.topK ?? DEFAULT_TOP_K;

    if (isLocalFirst()) {
        try {
            const local = await localSearch(tenant, product, query, { topK });
            let results = mapLocalHitsToBrainResults(local.results);
            if (opts.documentId !== undefined) {
                results = results.filter((r) => r.document_id === opts.documentId);
            }
            if (opts.documentIds !== undefined) {
                const keep = new Set(opts.documentIds);
                results = results.filter((r) => keep.has(r.document_id));
            }
            if (typeof opts.minScore === "number") {
                results = results.filter((r) => r.score >= (opts.minScore as number));
            }
            return {
                results,
                sections: [],
                tableNeighbours: [],
                abstained: results.length === 0 || local.abstained,
            };
        } catch {
            return empty;
        }
    }

    const base = brainBaseUrl(product);
    if (base === null) return empty;
    const timeoutMs = opts.timeoutMs ?? searchTimeoutMs();
    const payload: Record<string, unknown> = { tenant_id: tenant, product, query, top_k: topK };
    if (opts.documentId !== undefined) payload.document_id = opts.documentId;
    else if (opts.documentIds !== undefined) payload.document_ids = opts.documentIds;
    if (opts.sectionId !== undefined) payload.section_id = opts.sectionId;
    if (opts.minScore !== undefined) payload.min_score = opts.minScore;
    if (opts.expandParents) payload.expand_parents = true;
    if (opts.wholeDocumentChars !== undefined && opts.wholeDocumentChars > 0) {
        payload.whole_document_chars = Math.floor(opts.wholeDocumentChars);
    }
    try {
        const res = await fetch(`${base}/search`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(timeoutMs),
            body: JSON.stringify(payload),
        });
        if (!res.ok) {
            // eslint-disable-next-line no-console
            console.warn(`[brain] /search HTTP ${res.status} — turn proceeds ungrounded`);
            return failed;
        }
        const body = (await res.json()) as {
            results?: unknown;
            sections?: unknown;
            table_neighbours?: unknown;
            abstained?: unknown;
            whole_document?: unknown;
        };
        if (!Array.isArray(body.results)) return failed;
        if (!body.results.every(validResult)) {
            // eslint-disable-next-line no-console
            console.warn(`[brain] malformed /search results — turn proceeds ungrounded`);
            return failed;
        }
        const sections = Array.isArray(body.sections) ? body.sections.filter(validExpansion) : [];
        const tableNeighbours = Array.isArray(body.table_neighbours)
            ? body.table_neighbours.filter(validTableNeighbour)
            : [];
        const wholeDocument = wholeDocumentOf(body.whole_document, body.results);
        return {
            results: body.results,
            sections,
            tableNeighbours,
            abstained: body.abstained === true || body.results.length === 0,
            ...(wholeDocument ? { wholeDocument } : {}),
        };
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(
            `[brain] unreachable (honest-skip): ${err instanceof Error ? err.message : String(err)}`,
        );
        return failed;
    }
}

/**
 * index — Node-owned brain write. FAIL-SOFT: returns null when grounding is off,
 * unreachable, or non-200 (file/transcript is kept regardless). On 200 returns
 * { ok, chunks_indexed } — chunks_indexed falls back to the sent chunk count
 * when the body omits it (the ingest call site relied on this fallback).
 *
 * warnTag picks the exact non-200 / catch message prefix the call site used;
 * warnOnNon200 toggles the non-200 warn (the doc lane warned; the audio +
 * meetings lanes were silent on non-200); keptNoun is the catch parenthetical
 * ("file kept" for the doc lane, "transcript kept" for audio + meetings):
 *   - "ingest-proxy" → `[ingest-proxy] brain /index HTTP …` + `… index failed (file kept)`
 *   - "ingest-audio" → `[ingest-audio] brain index failed (transcript kept)` (silent on non-200)
 *   - "meetings"     → `[meetings] brain index failed (transcript kept)` (silent on non-200)
 */
export async function index(
    tenant: string,
    product: Product,
    args: IndexArgs,
    opts: {
        warnTag?: string;
        warnOnNon200?: boolean;
        timeoutMs?: number;
        /** Catch-path parenthetical (preserves each call site's wording, e.g.
         *  "file kept" vs "transcript kept"). Default "file kept". */
        keptNoun?: string;
    } = {},
): Promise<{ ok: boolean; chunks_indexed: number } | null> {
    // Local-first ingest owns index/vectors under DATA_ROOT — never POST /index.
    if (isLocalFirst() && product !== "factory") {
        return { ok: true, chunks_indexed: 0 };
    }
    const base = brainBaseUrl(product);
    if (base === null) return null;
    const warnTag = opts.warnTag ?? "gbrain";
    const keptNoun = opts.keptNoun ?? "file kept";
    const timeoutMs = opts.timeoutMs ?? INDEX_TIMEOUT_MS;
    const payload: Record<string, unknown> = {
        tenant_id: tenant,
        product,
        document_id: args.document_id,
        title: args.title,
        chunks: args.chunks,
    };
    if (args.source_kind !== undefined) payload.source_kind = args.source_kind;
    if (args.tables !== undefined) payload.tables = args.tables;
    if (args.identity !== undefined) payload.identity = args.identity;
    if (args.quality !== undefined) payload.quality = args.quality;
    try {
        const res = await fetch(`${base}/index`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(timeoutMs),
            body: JSON.stringify(payload),
        });
        if (!res.ok) {
            if (opts.warnOnNon200) {
                // eslint-disable-next-line no-console
                console.warn(`[${warnTag}] brain /index HTTP ${res.status} — file kept, unindexed`);
            }
            return null;
        }
        const body = (await res.json()) as { chunks_indexed?: number };
        return {
            ok: true,
            chunks_indexed:
                typeof body.chunks_indexed === "number" ? body.chunks_indexed : args.chunks.length,
        };
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[${warnTag}] brain index failed (${keptNoun}):`, err);
        return null;
    }
}

/**
 * documentText — extracted text for a doc (reassembled GBrain chunks). FAIL-SOFT:
 * returns "" when grounding is off, unreachable, non-200, or the body has no
 * string text. Non-200 warns with the `[files] brain /document/text HTTP …`
 * prefix; the catch warns `[files] brain /document/text failed …`.
 * When the brain is empty, fall back to sidecar/OCR text stored on the file row
 * so image submissions still have an Extracted view.
 */
function fileRowExtractedText(tenant: string, product: Product, documentId: string): string {
    try {
        const row = openMirrorStore(tenant, product).getFile(documentId);
        return row ? extractedTextFromMeta(row.meta) : "";
    } catch {
        return "";
    }
}

export async function documentText(
    tenant: string,
    product: Product,
    documentId: string,
): Promise<string> {
    if (isLocalFirst()) {
        try {
            const local = localDocumentText(tenant, product, documentId);
            if (local.trim()) return local;
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[files] local /document/text failed (returning empty):", err);
        }
        return fileRowExtractedText(tenant, product, documentId);
    }
    const base = brainBaseUrl(product);
    if (base === null) return fileRowExtractedText(tenant, product, documentId);
    try {
        const res = await fetch(`${base}/document/text`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(DOCUMENT_TEXT_TIMEOUT_MS),
            body: JSON.stringify({ tenant_id: tenant, product, document_id: documentId }),
        });
        if (!res.ok) {
            // eslint-disable-next-line no-console
            console.warn(`[files] brain /document/text HTTP ${res.status} — returning empty`);
            return fileRowExtractedText(tenant, product, documentId);
        }
        const body = (await res.json()) as { text?: unknown };
        const text = typeof body.text === "string" ? body.text : "";
        const cleaned = text.replace(/\[Non-Text\]/gi, "").replace(/\n{3,}/g, "\n\n").trim();
        return cleaned || fileRowExtractedText(tenant, product, documentId);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[files] brain /document/text failed (returning empty):", err);
        return fileRowExtractedText(tenant, product, documentId);
    }
}

/**
 * documentInBrain — whether GBrain holds any text for this document: true / false, or null when it cannot tell (no Brain
 * configured, local-first, unreachable, any answer but 200). Unlike documentText it never falls back to the file row's
 * own extracted text: that fallback is why a document the Brain had lost still previewed in Files as if it were there
 * (2026-11-27, 26 "done" documents absent from the index). A caller must never treat null as "missing".
 */
export async function documentInBrain(tenant: string, product: Product, documentId: string): Promise<boolean | null> {
    if (isLocalFirst() && product !== "factory") return null;
    const base = brainBaseUrl(product);
    if (base === null) return null;
    try {
        const res = await fetch(`${base}/document/text`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(DOCUMENT_TEXT_TIMEOUT_MS),
            body: JSON.stringify({ tenant_id: tenant, product, document_id: documentId }),
        });
        if (!res.ok) {
            void res.body?.cancel().catch(() => {});
            return null;
        }
        const body = (await res.json()) as { text?: unknown; char_count?: unknown };
        if (typeof body.char_count === "number") return body.char_count > 0;
        return typeof body.text === "string" ? body.text.trim() !== "" : null;
    } catch {
        return null;
    }
}

export interface DocumentSection {
    section_id: string;
    section_path: string;
    heading: string;
    level: number;
    text: string;
}

/**
 * documentSections — the deterministic section tree of one indexed document,
 * with per-section text (§5.2 exam coverage). Fail-soft to `[]` on every
 * failure path — an empty list means "no section data", which the caller must
 * report as unchecked, never as full coverage. Local-first returns `[]`: the
 * desktop plane has no GBrain section rows.
 */
export async function documentSections(
    tenant: string,
    product: Product,
    documentId: string,
): Promise<DocumentSection[]> {
    if (isLocalFirst()) return [];
    const base = brainBaseUrl(product);
    if (base === null) return [];
    try {
        const res = await fetch(`${base}/document/sections`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(DOCUMENT_TEXT_TIMEOUT_MS),
            body: JSON.stringify({ tenant_id: tenant, product, document_id: documentId }),
        });
        if (!res.ok) {
            // eslint-disable-next-line no-console
            console.warn(`[files] brain /document/sections HTTP ${res.status} — returning []`);
            return [];
        }
        const body = (await res.json()) as { sections?: unknown };
        if (!Array.isArray(body.sections)) return [];
        const out: DocumentSection[] = [];
        for (const raw of body.sections) {
            const o = (raw ?? {}) as Record<string, unknown>;
            if (typeof o.section_id !== "string" || typeof o.section_path !== "string") continue;
            out.push({
                section_id: o.section_id,
                section_path: o.section_path,
                heading: typeof o.heading === "string" ? o.heading : "",
                level: typeof o.level === "number" ? o.level : 1,
                text: typeof o.text === "string" ? o.text : "",
            });
        }
        return out;
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[files] brain /document/sections failed (returning []):", err);
        return [];
    }
}

/**
 * deleteDocument — un-index a deleted file from GBrain. FIRE-AND-FORGET and
 * NON-BLOCKING: returns void immediately, never awaited by the caller. A failure
 * warns `[files] brain un-index failed:` exactly as before. No-op when grounding
 * is off.
 */
export function deleteDocument(tenant: string, product: Product, documentId: string): void {
    if (isLocalFirst()) {
        localDeleteDocument(tenant, product, documentId);
        return;
    }
    const base = brainBaseUrl(product);
    if (base === null) return;
    void fetch(`${base}/documents/delete`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: AbortSignal.timeout(DELETE_TIMEOUT_MS),
        body: JSON.stringify({ tenant_id: tenant, product, document_id: documentId }),
        // eslint-disable-next-line no-console
    }).catch((err) => console.warn("[files] brain un-index failed:", err));
}

/**
 * deleteDocumentConfirmed — deleteDocument, awaited, for a caller that must know the document is gone (a forgotten email
 * thread: its rows are deleted, so nothing else would ever try again). True only when GBrain answers 2xx, which it does whether
 * or not it held the document (`removed: 0`); false when it is unreachable, refuses or answers anything else, or no Brain is
 * configured (nothing can confirm it). A 404 is not "already gone": GBrain's delete never answers it for a missing document, so
 * it means the route itself is missing (a wrong SHINRAI_BRAIN_URL, a proxy, an older build) and the document may still be served.
 * Local-first (not Factory, as index()) deletes from the laptop's own index, as deleteDocument does. Never throws.
 */
export async function deleteDocumentConfirmed(tenant: string, product: Product, documentId: string): Promise<boolean> {
    if (isLocalFirst() && product !== "factory") {
        localDeleteDocument(tenant, product, documentId);
        return true;
    }
    const base = brainBaseUrl(product);
    if (base === null) return false;
    try {
        const res = await fetch(`${base}/documents/delete`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(DELETE_TIMEOUT_MS),
            body: JSON.stringify({ tenant_id: tenant, product, document_id: documentId }),
        });
        const ok = res.ok;
        // The answer's body is not needed: release it, or each confirmed delete holds its connection until it is collected.
        void res.body?.cancel().catch(() => {});
        if (ok) return true;
        // eslint-disable-next-line no-console
        console.warn(`[files] brain un-index HTTP ${res.status} — not confirmed, tried again later`);
        return false;
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[files] brain un-index failed (tried again later):", err);
        return false;
    }
}

/**
 * remember — persist durable semantic facts into the GBrain memory lane
 * (memory v2 / M-A). FAIL-SOFT void: no-op when grounding is off; a non-200
 * warns `[memory] /memory/remember HTTP …`, the catch warns
 * `[memory] semantic remember unreachable …`. The caller pre-cleans/clamps the
 * facts; the client forwards them verbatim under the ns.
 */
export async function remember(
    tenant: string,
    product: Product,
    facts: Array<{ content: string; source_ref?: string; fact_id?: string }>,
): Promise<void> {
    if (isLocalFirst() && product !== "factory") {
        try {
            openLocalChatStore(tenant, product).rememberFacts(facts);
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn(
                `[memory] local remember failed (isolated): ${err instanceof Error ? err.message : String(err)}`,
            );
        }
        return;
    }
    const base = brainBaseUrl(product);
    if (base === null) return;
    try {
        const res = await fetch(`${base}/memory/remember`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(MEMORY_TIMEOUT_MS),
            body: JSON.stringify({ tenant_id: tenant, product, facts }),
        });
        if (!res.ok) {
            // eslint-disable-next-line no-console
            console.warn(`[memory] /memory/remember HTTP ${res.status} — facts not stored (isolated)`);
        }
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(
            `[memory] semantic remember unreachable (honest-skip): ${err instanceof Error ? err.message : String(err)}`,
        );
    }
}

/**
 * recall — durable-fact recall for one user message (memory v2 / M-A). FAIL-SOFT:
 * returns null when grounding is off, unreachable, non-200, the body is not an
 * array, or nothing was found; otherwise the validated facts. A non-200 warns
 * `[memory] /memory/recall HTTP …`, the catch warns
 * `[memory] semantic recall unreachable …`.
 */
export async function recall(
    tenant: string,
    product: Product,
    query: string,
    k = DEFAULT_TOP_K,
): Promise<RecalledFact[] | null> {
    if (isLocalFirst() && product !== "factory") {
        try {
            const rows = openLocalChatStore(tenant, product).recallFacts(query, k);
            return rows.map((r) => ({
                fact_id: r.fact_id,
                content: r.content,
                source_ref: r.source_ref,
            }));
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn(
                `[memory] local recall failed (honest-skip): ${err instanceof Error ? err.message : String(err)}`,
            );
            return null;
        }
    }
    const base = brainBaseUrl(product);
    if (base === null) return null;
    try {
        const res = await fetch(`${base}/memory/recall`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(MEMORY_TIMEOUT_MS),
            body: JSON.stringify({ tenant_id: tenant, product, query, top_k: k }),
        });
        if (!res.ok) {
            // eslint-disable-next-line no-console
            console.warn(`[memory] /memory/recall HTTP ${res.status} — turn proceeds without semantic memory`);
            return null;
        }
        const body = (await res.json()) as { results?: unknown };
        if (!Array.isArray(body.results)) return null;
        return body.results.filter(validFact);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(
            `[memory] semantic recall unreachable (honest-skip): ${err instanceof Error ? err.message : String(err)}`,
        );
        return null;
    }
}

/**
 * listMemoryFacts — typed read for Core-side memory injection. Unlike
 * ``listMemory`` below, this does not proxy raw upstream JSON to FE; it
 * validates and returns only fact rows. Fail-soft and ns-scoped exactly like
 * recall: null means unavailable/off, not an error for the turn.
 */
export async function listMemoryFacts(
    tenant: string,
    product: Product,
    limit = 100,
): Promise<ListedMemoryFact[] | null> {
    if (isLocalFirst() && product !== "factory") {
        try {
            return openLocalChatStore(tenant, product)
                .listFacts(limit)
                .map((r) => ({
                    fact_id: r.fact_id,
                    content: r.content,
                    source_ref: r.source_ref,
                    first_seen: r.created_at,
                    last_seen: r.updated_at,
                }));
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn(
                `[memory] local list failed (honest-skip): ${err instanceof Error ? err.message : String(err)}`,
            );
            return null;
        }
    }
    const base = brainBaseUrl(product);
    if (base === null) return null;
    try {
        const res = await fetch(`${base}/memory/list`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(listMemoryTimeoutMs()),
            body: JSON.stringify({ tenant_id: tenant, product, limit }),
        });
        if (!res.ok) {
            // eslint-disable-next-line no-console
            console.warn(`[memory] /memory/list HTTP ${res.status} — workspace memory unavailable`);
            return null;
        }
        const body = (await res.json()) as { facts?: unknown };
        if (!Array.isArray(body.facts)) return null;
        return body.facts.filter(validListedFact);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(
            `[memory] workspace memory list unreachable (honest-skip): ${err instanceof Error ? err.message : String(err)}`,
        );
        return null;
    }
}

/**
 * A raw-passthrough proxy outcome (for the FE-facing routes that forward the
 * upstream body verbatim AND distinguish a reachable non-200 from an exception):
 *   - { ok: true, body }      → 200 upstream; forward `body` unchanged.
 *   - { ok: false, status }   → reachable non-200; the route maps it (e.g. 502
 *                               + the upstream status).
 *   - { ok: false }           → exception/unreachable; the route maps it (502).
 * The base-null (grounding OFF → 503) check stays in the route via brainBaseUrl().
 */
export type ProxyOutcome =
    | { ok: true; body: unknown }
    | { ok: false; status?: number };

/**
 * searchRaw — the FE /brain/search proxy seam. Forwards the VERBATIM upstream
 * body (incl. dense_used / rerank_used) so the route can pass it straight to the
 * client. Distinguishes reachable-non-200 (carries the status) from an exception
 * (logs `[brain-proxy] search failed:`). top_k fixed at 8, 8000ms — the proxy's
 * original values.
 */
export async function searchRaw(
    tenant: string,
    product: Product,
    query: string,
): Promise<ProxyOutcome> {
    if (isLocalFirst()) {
        try {
            const body = await localSearch(tenant, product, query, { topK: DEFAULT_TOP_K });
            return { ok: true, body };
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[brain-proxy] local-first search failed:", err);
            return { ok: false };
        }
    }
    const base = brainBaseUrl(product);
    if (base === null) return { ok: false };
    try {
        const res = await fetch(`${base}/search`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(listMemoryTimeoutMs()),
            body: JSON.stringify({ tenant_id: tenant, product, query, top_k: DEFAULT_TOP_K }),
        });
        if (!res.ok) return { ok: false, status: res.status };
        return { ok: true, body: await res.json() };
    } catch (err) {
        // eslint-disable-next-line no-console
        console.error("[brain-proxy] search failed:", err);
        return { ok: false };
    }
}

/**
 * listMemory — the FE "what the agent remembers about me" panel read. Forwards
 * the VERBATIM upstream body, distinguishing reachable-non-200 (carries status)
 * from an exception (logs `[brain-proxy] memory list failed:`). 8000ms, limit
 * default 100 — the proxy's original values. The route maps the outcome to its
 * own 503/502/200.
 */
export async function listMemory(
    tenant: string,
    product: Product,
    limit = 100,
): Promise<ProxyOutcome> {
    if (isLocalFirst() && product !== "factory") {
        try {
            const facts = openLocalChatStore(tenant, product).listFacts(limit).map((r) => ({
                fact_id: r.fact_id,
                content: r.content,
                source_ref: r.source_ref,
                first_seen: r.created_at,
                last_seen: r.updated_at,
            }));
            return { ok: true, body: { facts } };
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[brain-proxy] local memory list failed:", err);
            return { ok: false };
        }
    }
    const base = brainBaseUrl(product);
    if (base === null) return { ok: false };
    try {
        const res = await fetch(`${base}/memory/list`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(listMemoryTimeoutMs()),
            body: JSON.stringify({ tenant_id: tenant, product, limit }),
        });
        if (!res.ok) return { ok: false, status: res.status };
        return { ok: true, body: await res.json() };
    } catch (err) {
        // eslint-disable-next-line no-console
        console.error("[brain-proxy] memory list failed:", err);
        return { ok: false };
    }
}
