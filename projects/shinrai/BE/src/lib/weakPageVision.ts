/**
 * weakPageVision.ts — read the pages OCR was unsure of with the vision model, and ADD what it reads.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Why this exists. PaddleOCR cannot read handwriting: a handwritten deck came back as "k.tempealure 9q'e IHEN Fever", and the box's
 * vision model read the same page cleanly in about six seconds. The ingest sidecar now says which pages the OCR distrusts
 * (`quality.low_confidence_pages`). This lane reads exactly those pages with the vision model and appends the result.
 *
 * Why it is not the PixelRAG lane (`pixelragDoc.ts`). That lane reads the first 20 pages and then REPLACES the document's whole index
 * with its text, so pages 21+ silently left the index and every citation lost its box. Here nothing is replaced: the deterministic chunks
 * (with their boxes) stay exactly as they are, the vision chunks are added after them (page-numbered, marked `source_lane: qwen9b`,
 * character spans that start after the last deterministic one so no span overlaps), and a page the model cannot read adds nothing.
 *
 * TRUST: the model supplies words, never coordinates. A vision chunk gets the page's overall box from the existing region matching.
 *
 * Off unless `SHINRAI_WEAK_PAGE_VISION_URL` is set — deliberately NOT `SHINRAI_QWEN9B_DOC_URL`, which switches the replacing lane on.
 */
import { htmlTablesToMarkdown } from "./htmlTableToMarkdown.ts";
import { servedModel } from "./servedModel.ts";

const SKILL = `You read ONE page image and transcribe it as structured Markdown.
Reproduce the page faithfully: handwriting, printed text, diagrams' labels, charts, tables, margin notes.
Copy visible numbers, axis labels and table cells verbatim.
If a word or figure is unreadable, write [illegible] — never invent text.
Preserve crossed-out corrections and margin notes. Use markdown tables for tabular layout.
Do NOT emit <PAGE> markers — one page only.
Never output image tags or links: for a photo or picture write only the words printed on or beside it. Write a URL only if it is printed on the page.`;

const DEFAULT_MAX_PAGES = 120;
const DEFAULT_BUDGET_MS = 15 * 60_000;
const DEFAULT_PAGE_TIMEOUT_MS = 150_000;
const RENDER_DPI = 200;
const RENDER_MAX_EDGE = 1600;
const IMAGE_MIME: Record<string, string> = { png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp" };

/** The vision endpoint for this lane, as an OpenAI base ending in `/v1`; null when the lane is off. */
export function weakPageVisionBase(): string | null {
    const raw = (process.env.SHINRAI_WEAK_PAGE_VISION_URL || "").trim().replace(/\/+$/, "");
    if (!raw) return null;
    return raw.endsWith("/v1") ? raw : `${raw}/v1`;
}

function positiveInt(name: string, fallback: number): number {
    const n = Number(process.env[name]);
    return Number.isInteger(n) && n > 0 ? n : fallback;
}

export function weakPageVisionLimits(): { maxPages: number; budgetMs: number; pageTimeoutMs: number } {
    return {
        maxPages: positiveInt("SHINRAI_WEAK_PAGE_VISION_MAX_PAGES", DEFAULT_MAX_PAGES),
        budgetMs: positiveInt("SHINRAI_WEAK_PAGE_VISION_BUDGET_S", DEFAULT_BUDGET_MS / 1000) * 1000,
        // A model that is slower than the GPU-served default (a 26B on CPU: ~170 s a page) needs longer than 150 s, or the first page
        // reads as "the model is down" and ends the pass.
        pageTimeoutMs: positiveInt("SHINRAI_WEAK_PAGE_VISION_PAGE_TIMEOUT_S", DEFAULT_PAGE_TIMEOUT_MS / 1000) * 1000,
    };
}

/** The pages the quality card calls weak: whole positive numbers, once each, in order. */
export function weakPagesOf(quality: unknown): number[] {
    if (!quality || typeof quality !== "object" || Array.isArray(quality)) return [];
    const raw = (quality as { low_confidence_pages?: unknown }).low_confidence_pages;
    if (!Array.isArray(raw)) return [];
    const pages = raw.filter((p): p is number => typeof p === "number" && Number.isInteger(p) && p >= 1);
    return [...new Set(pages)].sort((a, b) => a - b);
}

/** The quality card with the pages the vision model re-read recorded on it; unchanged when it read none. */
export function mergeVisionIntoQuality(quality: unknown, readPages: number[]): unknown {
    if (readPages.length === 0) return quality;
    const base = quality && typeof quality === "object" && !Array.isArray(quality) ? (quality as Record<string, unknown>) : {};
    return { ...base, vision_read_pages: readPages };
}

type Paged = { page_start?: unknown; meta?: unknown };

const isVisionChunk = (c: unknown): boolean =>
    (c as { meta?: { source_lane?: unknown } } | null)?.meta?.source_lane === "qwen9b";
const pageOf = (c: unknown): number | null => {
    const p = (c as Paged | null)?.page_start;
    return typeof p === "number" && Number.isFinite(p) ? p : null;
};

/**
 * The chunks the Files "Extracted" tab is built from. The row stores only the first 100,000 characters of that text, and the vision
 * chunks are appended after the garbled OCR of the same pages — so the readable text was exactly what the cap cut off. For a page the
 * vision model re-read, the extract shows the vision reading instead of the OCR's, in page order. The INDEX is untouched: it keeps both.
 * A document with no vision reading comes back exactly as it was.
 */
export function chunksForExtract<T>(chunks: readonly T[]): T[] {
    const visionPages = new Set<number>();
    for (const c of chunks) {
        const p = pageOf(c);
        if (isVisionChunk(c) && p !== null) visionPages.add(p);
    }
    if (visionPages.size === 0) return [...chunks];
    const kept = chunks.filter((c) => {
        const p = pageOf(c);
        return isVisionChunk(c) || p === null || !visionPages.has(p);
    });
    return kept
        .map((c, i) => ({ c, i, p: pageOf(c) ?? -1 }))
        .sort((a, b) => a.p - b.p || a.i - b.i)
        .map((x) => x.c);
}

export type WeakPageVisionOptions = {
    bytes: Buffer;
    filename: string;
    sidecarUrl: string;
    visionBase: string;
    pages: number[];
    /** Where the deterministic chunks' character spans end; the vision chunks start after it. */
    startOffset: number;
    maxPages?: number;
    budgetMs?: number;
    perPageTimeoutMs?: number;
    now?: () => number;
};

export type WeakPageVisionResult = {
    chunks: Record<string, unknown>[];
    readPages: number[];
    /** The model (or the renderer) could not be reached: the pass ended there. */
    unreachable: boolean;
    /** Pages were left unread because of the page cap or the time budget. */
    truncated: boolean;
};

/** The model's own packaging is not part of the reading: a ```markdown fence around it, and a "# Page N" title it adds on its own. */
function unwrapReading(md: string): string {
    let text = md.trim();
    const fenced = /^```[a-zA-Z]*\s*\n([\s\S]*?)\n?```\s*$/.exec(text);
    if (fenced) text = fenced[1].trim();
    return text.replace(/^#{1,3}\s*Page\s*\d+\s*(\n+|$)/i, "").trim();
}

/** A markdown image tag. A model asked for the words on a page still wraps a photo in `![caption](https://…/image.png)` with a URL it
 *  made up; that is not text from the page and must not reach the index. The caption is already printed beside the photo. */
const IMAGE_TAG = /!\[[^\]]*\]\([^)\s]*\)/g;

/** Handwritten arrows come back from some models as LaTeX (`$\Rightarrow$`); only these exact forms are rewritten, so `$5 and $10` is safe. */
const ARROWS: Record<string, string> = { Rightarrow: "⇒", rightarrow: "→", Leftarrow: "⇐", leftarrow: "←", Leftrightarrow: "⇔", leftrightarrow: "↔", implies: "⇒", to: "→" };
const LATEX_ARROW = /\$\\(Rightarrow|rightarrow|Leftarrow|leftarrow|Leftrightarrow|leftrightarrow|implies|to)\$/g;

function cleanReading(md: string): string {
    const text = htmlTablesToMarkdown(unwrapReading(md)).replace(IMAGE_TAG, "").replace(LATEX_ARROW, (_m, name: string) => ARROWS[name]).replace(/\[Non-Text\]/gi, "").replace(/\n{3,}/g, "\n\n").trim();
    const letters = text.replace(/\[illegible\]/gi, "").replace(/[^\p{L}\p{N}]/gu, "");
    return letters.length >= 3 ? text : "";
}

type PageImage = { b64: string; mime: string };

/** null = this page cannot be shown to the model (skip it); throws = the renderer is unreachable. */
async function pageImage(opts: WeakPageVisionOptions, page: number, timeoutMs: number): Promise<PageImage | null> {
    const ext = opts.filename.toLowerCase().split(".").pop() || "";
    if (IMAGE_MIME[ext]) return page === 1 ? { b64: opts.bytes.toString("base64"), mime: IMAGE_MIME[ext] } : null;
    const form = new FormData();
    form.set("page", String(page));
    form.set("dpi", String(RENDER_DPI));
    form.set("max_edge", String(RENDER_MAX_EDGE));
    form.set("file", new Blob([new Uint8Array(opts.bytes)]), opts.filename);
    const res = await fetch(`${opts.sidecarUrl.replace(/\/+$/, "")}/render`, { method: "POST", body: form, signal: AbortSignal.timeout(timeoutMs) });
    if (!res.ok) return null;
    return { b64: Buffer.from(await res.arrayBuffer()).toString("base64"), mime: "image/png" };
}

type Reading = { kind: "text"; text: string } | { kind: "skip" } | { kind: "down" };

async function readPage(opts: WeakPageVisionOptions, image: PageImage, page: number, timeoutMs: number): Promise<Reading> {
    let model: string;
    try {
        model = await servedModel(opts.visionBase, process.env.SHINRAI_WEAK_PAGE_VISION_MODEL, AbortSignal.timeout(10_000));
    } catch {
        return { kind: "down" };
    }
    let res: Response;
    try {
        res = await fetch(`${opts.visionBase}/chat/completions`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                model,
                messages: [
                    { role: "system", content: SKILL },
                    {
                        role: "user",
                        content: [
                            { type: "text", text: `Transcribe page ${page}. Output Markdown for this page only.` },
                            { type: "image_url", image_url: { url: `data:${image.mime};base64,${image.b64}` } },
                        ],
                    },
                ],
                temperature: 0.05,
                max_tokens: 4096,
                chat_template_kwargs: { enable_thinking: false },
            }),
            signal: AbortSignal.timeout(timeoutMs),
        });
    } catch {
        return { kind: "down" };
    }
    if (res.status >= 500) return { kind: "down" };
    if (!res.ok) return { kind: "skip" };
    const payload = (await res.json().catch(() => null)) as { choices?: Array<{ message?: { content?: string; reasoning_content?: string } }> } | null;
    const msg = payload?.choices?.[0]?.message;
    const text = cleanReading(String(msg?.content || msg?.reasoning_content || ""));
    return text ? { kind: "text", text } : { kind: "skip" };
}

/**
 * The longest chunk this lane hands the index. A model can run on (tabular handwriting, a repetition loop) and the markdown chunker keeps a
 * paragraph whole, so one chunk could be thousands of characters — more than the embedder behind the Brain accepts in one input (the box's
 * has a 512-token batch: it refused one such chunk and a whole 76-page document failed to index). Small chunks also retrieve better.
 */
const MAX_CHUNK_CHARS = 1500;

/** Cut text longer than the cap at its latest line break, sentence end or space past the halfway point, else at the cap. Loses nothing. */
function capLength(text: string): string[] {
    const out: string[] = [];
    let rest = text;
    const floor = Math.floor(MAX_CHUNK_CHARS / 2);
    while (rest.length > MAX_CHUNK_CHARS) {
        const head = rest.slice(0, MAX_CHUNK_CHARS);
        const at = Math.max(head.lastIndexOf("\n"), head.lastIndexOf(". "), head.lastIndexOf("。"), head.lastIndexOf(" "));
        const cut = at >= floor ? at + 1 : MAX_CHUNK_CHARS;
        out.push(rest.slice(0, cut));
        rest = rest.slice(cut);
    }
    if (rest.length > 0) out.push(rest);
    return out;
}

type RawChunk = { content?: unknown; primary_content?: unknown; char_start?: unknown; char_end?: unknown };

/**
 * The chunk's OWN text. The chunker prefixes every chunk after the first with the tail of the one before it (`content`, an aid to
 * retrieval) and reports the clean text on its own as `primary_content`; its char span is the primary text's. Keeping `content` showed
 * the tail twice in the Files "Extracted" view and made each span overshoot by the tail, so the lane keeps the primary text.
 */
function ownText(raw: RawChunk): string {
    const primary = typeof raw.primary_content === "string" ? raw.primary_content : "";
    return primary.trim() ? primary : String(raw.content);
}

async function chunkReading(sidecarUrl: string, text: string): Promise<RawChunk[]> {
    try {
        const res = await fetch(`${sidecarUrl.replace(/\/+$/, "")}/chunk-markdown`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ markdown: text, filename: "page.md" }),
            signal: AbortSignal.timeout(60_000),
        });
        if (res.ok) {
            const body = (await res.json()) as { chunks?: RawChunk[] };
            const chunks = (body.chunks ?? []).filter((c) => typeof c.content === "string" && String(c.content).trim());
            if (chunks.length) return chunks;
        }
    } catch {
        /* fall through to one chunk */
    }
    return [{ content: text.slice(0, 20_000), char_start: 0, char_end: Math.min(text.length, 20_000) }];
}

/** Read each weak page, in order, one at a time (the model plane has one slot). Never throws. */
export async function readWeakPages(opts: WeakPageVisionOptions): Promise<WeakPageVisionResult> {
    const now = opts.now ?? Date.now;
    const maxPages = opts.maxPages ?? DEFAULT_MAX_PAGES;
    const budgetMs = opts.budgetMs ?? DEFAULT_BUDGET_MS;
    const timeoutMs = opts.perPageTimeoutMs ?? DEFAULT_PAGE_TIMEOUT_MS;
    const wanted = opts.pages.slice(0, maxPages);
    const out: WeakPageVisionResult = { chunks: [], readPages: [], unreachable: false, truncated: opts.pages.length > wanted.length };
    const started = now();
    let cursor = opts.startOffset;
    for (const page of wanted) {
        if (now() - started >= budgetMs) {
            out.truncated = true;
            break;
        }
        let image: PageImage | null;
        try {
            image = await pageImage(opts, page, timeoutMs);
        } catch {
            out.unreachable = true;
            break;
        }
        if (!image) continue;
        const reading = await readPage(opts, image, page, timeoutMs);
        if (reading.kind === "down") {
            out.unreachable = true;
            break;
        }
        if (reading.kind === "skip") continue;
        let pageEnd = cursor;
        for (const raw of await chunkReading(opts.sidecarUrl, reading.text)) {
            let start = cursor + (typeof raw.char_start === "number" ? raw.char_start : 0);
            for (const content of capLength(ownText(raw))) {
                const end = start + Math.max(content.length, 1);
                out.chunks.push({
                    content,
                    char_start: start,
                    char_end: end,
                    page_start: page,
                    page_end: page,
                    meta: { source_lane: "qwen9b" },
                });
                pageEnd = Math.max(pageEnd, end);
                start = end;
            }
        }
        cursor = pageEnd + 2;
        out.readPages.push(page);
    }
    return out;
}
