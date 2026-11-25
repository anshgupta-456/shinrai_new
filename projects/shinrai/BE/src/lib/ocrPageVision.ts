/**
 * ocrPageVision.ts — attach retrieved scan pages to the genius turn.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * TRUST: VLM reads the page image to recover handwriting/charts; citation
 * rectangles stay on ingest bboxes (never model-emitted). Fail-soft: a missed
 * render skips that page; the text grounding block still ships.
 *
 * Two scopes. "full": every page of each scan — for a PINNED document (an explicit "look at this file") and
 * Education's grading turns. "retrieved": only the retrieved pages of scans that retrieval ranked among its top
 * hits (SHINRAI_OCR_PAGE_VISION_TOP, default 3), at most 6 pages — for every other retrieval turn. Measured
 * 2026-10-06: the full scope sent 25 page images of an unrelated brochure (hit ranks 4–6) with a question
 * answered by hit [1]'s text, and the genius answered about the brochure. Optional
 * SHINRAI_OCR_PAGE_VISION_MAX>0 caps either scope (0/unset = no cap for "full", 6 for "retrieved").
 */
import { execFile } from "node:child_process";
import { openNs } from "./nsDb.ts";
import { isLocalFirst, localFileBytes, openMirrorStore } from "./localFirst/index.ts";
import { readBlob } from "./blobStore.ts";
import type { Product } from "./product.ts";

export interface OcrPageHit {
    document_id: string;
    page_start?: number;
    source_kind?: string | null;
    ocr_used?: boolean;
    ref?: number;
    /** Search rank (1 = best) when the citation numbers do not follow it — a short top document grounded whole is
     *  numbered in reading order. Absent: the citation number is the rank. */
    rank?: number;
}

export interface OcrPageRef {
    document_id: string;
    page: number;
    ref: number;
}

export interface OcrPageImage extends OcrPageRef {
    mime: string;
    b64: string;
    /** "retrieved": a retrieved page, not the whole file. Absent/"full": every page of the file. */
    scope?: "full" | "retrieved";
}

const RETRIEVED_PAGE_CAP = 6;

function retrievedTopRefs(): number {
    const n = Number.parseInt(process.env.SHINRAI_OCR_PAGE_VISION_TOP || "", 10);
    return Number.isFinite(n) && n > 0 ? n : 3;
}

const OCR_KINDS = new Set(["ocr", "image", "image_ocr", "pdf_ocr"]);
const DEFAULT_DPI = 110;
const DEFAULT_MAX_EDGE = 1024;
const DEFAULT_JPEG_QUALITY = 55;
/** Per-page decoded cap after JPEG. Hermes /v1/runs is 10MB JSON total. */
const MAX_VISION_BYTES = 350_000;
const HERMES_IMAGE_BUDGET = 7_500_000;
const RENDER_TIMEOUT_MS = 20_000;
const SHRINK_TIMEOUT_MS = 12_000;

function envOn(name: string, defaultOn = true): boolean {
    const raw = (process.env[name] ?? "").trim();
    if (!raw) return defaultOn;
    return raw !== "0" && raw.toLowerCase() !== "false";
}

/** 0 = every page of each retrieved scan. */
function maxPages(): number {
    const raw = (process.env.SHINRAI_OCR_PAGE_VISION_MAX ?? "").trim();
    if (!raw || raw === "0") return 0;
    const n = Number.parseInt(raw, 10);
    return Number.isFinite(n) && n > 0 ? n : 0;
}

function renderDpi(): number {
    const n = Number.parseInt(process.env.SHINRAI_OCR_PAGE_VISION_DPI || "", 10);
    return Number.isFinite(n) && n >= 72 ? Math.min(n, 200) : DEFAULT_DPI;
}

function maxEdge(): number {
    const n = Number.parseInt(process.env.SHINRAI_OCR_PAGE_VISION_MAX_EDGE || "", 10);
    return Number.isFinite(n) && n >= 64 ? Math.min(n, 2048) : DEFAULT_MAX_EDGE;
}

/** Shrink JPEG edge when attaching a long document so Hermes stays under 10MB. */
function maxEdgeForBatch(pageHint: number): number {
    const base = maxEdge();
    if (pageHint > 40) return Math.min(base, 512);
    if (pageHint > 16) return Math.min(base, 640);
    if (pageHint > 8) return Math.min(base, 768);
    return base;
}

function jpegQuality(): number {
    const n = Number.parseInt(process.env.SHINRAI_OCR_PAGE_VISION_JPEG_QUALITY || "", 10);
    return Number.isFinite(n) && n >= 30 ? Math.min(n, 90) : DEFAULT_JPEG_QUALITY;
}

/** Drop oversize pages, then stop before the Hermes 10MB JSON body 413s. */
export function fitVisionImages(
    images: OcrPageImage[],
    budget = HERMES_IMAGE_BUDGET,
): OcrPageImage[] {
    const out: OcrPageImage[] = [];
    let total = 0;
    for (const img of images) {
        const bytes = Buffer.from(img.b64, "base64");
        if (!bytes.length || bytes.length > MAX_VISION_BYTES) continue;
        if (total + bytes.length > budget) break;
        total += bytes.length;
        out.push(img);
    }
    return out;
}

export function isOcrVisionSource(hit: OcrPageHit): boolean {
    const kind = (hit.source_kind || "").trim().toLowerCase();
    if (OCR_KINDS.has(kind)) return true;
    if (hit.ocr_used !== true) return false;
    // PixelRAG re-index historically defaulted GBrain source_kind to "text".
    // ocr_used from the file row is the scan signal; skip only non-scan kinds.
    if (kind === "office" || kind === "meeting_transcript") return false;
    return true;
}

function hitDocId(hit: OcrPageHit): string {
    return String(hit.document_id || "").trim();
}

/** Unique OCR/scan files in citation order. */
export function selectOcrDocuments(hits: OcrPageHit[]): Array<{ document_id: string; ref: number }> {
    const seen = new Set<string>();
    const out: Array<{ document_id: string; ref: number }> = [];
    for (const h of hits) {
        if (!isOcrVisionSource(h)) continue;
        const id = hitDocId(h);
        if (!id || seen.has(id)) continue;
        seen.add(id);
        out.push({ document_id: id, ref: typeof h.ref === "number" ? h.ref : out.length + 1 });
    }
    return out;
}

/**
 * Full retrieved scans: pages 1..N per file when pageCounts is set.
 * Without counts, every unique hit page (no 2-page default).
 * maxPages 0 = unlimited.
 */
export function selectOcrPageRefs(
    hits: OcrPageHit[],
    opts: { maxPages?: number; pageCounts?: Record<string, number> } = {},
): OcrPageRef[] {
    const cap = opts.maxPages ?? maxPages();
    const counts = opts.pageCounts;
    const out: OcrPageRef[] = [];
    const push = (document_id: string, page: number, ref: number): boolean => {
        out.push({ document_id, page, ref });
        return cap > 0 && out.length >= cap;
    };

    if (counts && Object.keys(counts).length > 0) {
        for (const doc of selectOcrDocuments(hits)) {
            const n = Math.max(1, Math.floor(counts[doc.document_id] || 1));
            for (let page = 1; page <= n; page++) {
                if (push(doc.document_id, page, doc.ref)) return out;
            }
        }
        return out;
    }

    const seen = new Set<string>();
    for (const h of hits) {
        if (!isOcrVisionSource(h)) continue;
        const page = Number(h.page_start);
        if (!Number.isInteger(page) || page < 1) continue;
        const id = hitDocId(h);
        if (!id) continue;
        const key = `${id}#${page}`;
        if (seen.has(key)) continue;
        seen.add(key);
        if (push(id, page, typeof h.ref === "number" ? h.ref : out.length + 1)) return out;
    }
    return out;
}

/**
 * The pages a RETRIEVAL turn shows the model: the retrieved pages of scans whose best hit is within the top
 * `topRefs`, in rank order, each once, at most `cap`. A scan that only appears further down shows nothing —
 * its text excerpts still ship.
 */
export function selectRetrievedScanPages(
    hits: OcrPageHit[],
    opts: { topRefs?: number; cap?: number } = {},
): OcrPageRef[] {
    const topRefs = opts.topRefs ?? retrievedTopRefs();
    const cap = opts.cap ?? (maxPages() || RETRIEVED_PAGE_CAP);
    const ranked = hits
        .map((h, i) => {
            const ref = typeof h.ref === "number" ? h.ref : i + 1;
            return { h, ref, rank: typeof h.rank === "number" ? h.rank : ref };
        })
        .filter((x) => isOcrVisionSource(x.h))
        .sort((a, b) => a.rank - b.rank);
    const best = new Map<string, number>();
    for (const { h, rank } of ranked) {
        const id = hitDocId(h);
        if (id && !best.has(id)) best.set(id, rank);
    }
    const out: OcrPageRef[] = [];
    const seen = new Set<string>();
    for (const { h, ref } of ranked) {
        const id = hitDocId(h);
        const page = Number(h.page_start);
        if (!id || (best.get(id) ?? Number.POSITIVE_INFINITY) > topRefs) continue;
        if (!Number.isInteger(page) || page < 1) continue;
        const key = `${id}#${page}`;
        if (seen.has(key)) continue;
        seen.add(key);
        out.push({ document_id: id, page, ref });
        if (out.length >= cap) break;
    }
    return out;
}

function ingestUrl(): string {
    return (process.env.SHINRAI_INGEST_URL || "http://127.0.0.1:8209").replace(/\/+$/, "");
}

function blobExtFromMeta(metaRaw: string | undefined, name: string): string | null {
    try {
        const meta = JSON.parse(metaRaw || "{}") as { blob_ext?: string };
        if (typeof meta.blob_ext === "string" && meta.blob_ext) return meta.blob_ext;
    } catch {
        /* ignore */
    }
    const m = /(\.[a-z0-9]{1,8})$/i.exec(name);
    return m ? m[1].toLowerCase() : null;
}

function metaFlags(metaRaw: string | undefined): { source_kind?: string; ocr_used?: boolean } {
    try {
        const meta = JSON.parse(metaRaw || "{}") as { source_kind?: unknown; ocr_used?: unknown };
        return {
            source_kind: typeof meta.source_kind === "string" ? meta.source_kind : undefined,
            ocr_used: typeof meta.ocr_used === "boolean" ? meta.ocr_used : undefined,
        };
    } catch {
        return {};
    }
}

function metaPageCount(metaRaw: string | undefined): number {
    try {
        const n = Number((JSON.parse(metaRaw || "{}") as { page_count?: unknown }).page_count);
        if (Number.isInteger(n) && n > 0) return n;
    } catch {
        /* ignore */
    }
    return 0;
}

/** Enrich GBrain hits with file-row OCR flags (existing corpora may lack source_kind on search). */
export function enrichHitsFromFiles(
    tenant: string,
    product: Product,
    hits: OcrPageHit[],
): OcrPageHit[] {
    // Local-first aware: under SHINRAI_LOCAL_FIRST the file row lives in the
    // workspace catalog, not Core. openNs would find nothing there, leaving
    // every hit un-enriched — and an un-enriched hit fails isOcrVisionSource,
    // so page vision silently produced no images at all on the desktop plane.
    let h: ReturnType<typeof openMirrorStore> | null = null;
    try {
        h = openMirrorStore(tenant, product);
    } catch {
        return hits;
    }
    return hits.map((hit) => {
        try {
            const row = h!.getFile(hit.document_id);
            if (!row) return hit;
            const flags = metaFlags(row.meta);
            return {
                ...hit,
                source_kind: hit.source_kind || flags.source_kind || null,
                ocr_used: hit.ocr_used ?? flags.ocr_used,
            };
        } catch {
            return hit;
        }
    });
}

type LoadedBlob = { bytes: Buffer; filename: string; pageCount: number };

function loadDocumentBlob(
    tenant: string,
    product: Product,
    documentId: string,
    hitPages: number,
): LoadedBlob | null {
    try {
        // Same local-first rule as enrichHitsFromFiles: the ROW must come from
        // the branched store. This function already branches on isLocalFirst()
        // for the BYTES below, but openNs returned null for the row first, so
        // that branch was unreachable on the desktop plane.
        const handle = openMirrorStore(tenant, product);
        const row = handle.getFile(documentId);
        if (!row) return null;
        const filename = row.name || `${documentId}.bin`;
        let bytes: Buffer | null = null;
        if (isLocalFirst()) {
            bytes = localFileBytes(tenant, product, row)?.bytes ?? null;
        } else {
            const ext = blobExtFromMeta(row.meta, row.name);
            bytes = ext ? readBlob(tenant, product, documentId, ext) : null;
        }
        if (!bytes?.length) return null;
        const pageCount = Math.max(1, metaPageCount(row.meta), hitPages);
        return { bytes, filename, pageCount };
    } catch {
        return null;
    }
}

async function renderPageFromBytes(
    bytes: Buffer,
    filename: string,
    page: number,
    edge: number,
): Promise<{ mime: string; b64: string; pageCount: number } | null> {
    try {
        const form = new FormData();
        form.set("file", new Blob([new Uint8Array(bytes)]), filename);
        form.set("page", String(page));
        form.set("dpi", String(renderDpi()));
        form.set("max_edge", String(edge));
        form.set("format", "jpeg");
        form.set("quality", String(jpegQuality()));
        const r = await fetch(`${ingestUrl()}/render`, {
            method: "POST",
            body: form,
            signal: AbortSignal.timeout(RENDER_TIMEOUT_MS),
        });
        if (!r.ok) return null;
        let buf = Buffer.from(await r.arrayBuffer());
        if (!buf.length) return null;
        const headerCount = Number.parseInt(r.headers.get("X-Page-Count") || "", 10);
        const pageCount = Number.isInteger(headerCount) && headerCount > 0 ? headerCount : 0;
        const ctype = (r.headers.get("content-type") || "").toLowerCase();
        let mime = ctype.includes("jpeg") ? "image/jpeg" : "image/png";
        if (buf.length > MAX_VISION_BYTES) {
            const shrunk = await shrinkVisionJpeg(buf);
            if (!shrunk) return null;
            buf = Buffer.from(shrunk);
            mime = "image/jpeg";
        }
        if (buf.length > MAX_VISION_BYTES) return null;
        return { mime, b64: buf.toString("base64"), pageCount };
    } catch {
        return null;
    }
}

const SHRINK_PY = [
    "from PIL import Image",
    "import sys, io",
    "raw = sys.stdin.buffer.read()",
    "im = Image.open(io.BytesIO(raw)).convert('RGB')",
    "im.thumbnail((1024, 1024), Image.Resampling.LANCZOS)",
    "out = io.BytesIO()",
    "im.save(out, format='JPEG', quality=55, optimize=True)",
    "sys.stdout.buffer.write(out.getvalue())",
].join(";");

function shrinkVisionJpeg(pngOrJpeg: Buffer): Promise<Buffer | null> {
    const py = (process.env.SHINRAI_OCR_VISION_PYTHON || "").trim();
    if (!py) return Promise.resolve(null);
    return new Promise((resolve) => {
        const child = execFile(
            py,
            ["-c", SHRINK_PY],
            {
                timeout: SHRINK_TIMEOUT_MS,
                maxBuffer: 2_000_000,
                windowsHide: true,
                encoding: "buffer",
            },
            (err, stdout) => {
                if (err || !stdout?.length) {
                    resolve(null);
                    return;
                }
                resolve(Buffer.isBuffer(stdout) ? stdout : Buffer.from(stdout));
            },
        );
        child.stdin?.on("error", () => resolve(null));
        child.stdin?.end(pngOrJpeg);
    });
}

/** The retrieved pages of the top-ranked scans (selectRetrievedScanPages), rendered. */
async function loadRetrievedPageImages(tenant: string, product: Product, hits: OcrPageHit[]): Promise<OcrPageImage[]> {
    const refs = selectRetrievedScanPages(enrichHitsFromFiles(tenant, product, hits));
    if (!refs.length) return [];
    const blobs = new Map<string, LoadedBlob | null>();
    const edge = maxEdgeForBatch(refs.length);
    const out: OcrPageImage[] = [];
    for (const ref of refs) {
        if (!blobs.has(ref.document_id)) blobs.set(ref.document_id, loadDocumentBlob(tenant, product, ref.document_id, ref.page));
        const blob = blobs.get(ref.document_id);
        if (!blob) continue;
        const img = await renderPageFromBytes(blob.bytes, blob.filename, ref.page, edge);
        if (!img) continue;
        out.push({ ...ref, mime: img.mime, b64: img.b64, scope: "retrieved" });
    }
    const fitted = fitVisionImages(out);
    if (fitted.length) {
        // eslint-disable-next-line no-console
        console.log(`[ocr-page-vision] attached ${fitted.length} retrieved page(s) from the top-ranked scans`);
    }
    return fitted;
}

/** Every page of each retrieved OCR/scan file ("full"), or only the retrieved pages of the top-ranked scans
 *  ("retrieved"). Empty on env-off / render miss. */
export async function loadOcrPageImages(
    tenant: string,
    product: Product,
    hits: OcrPageHit[],
    opts: { scope?: "full" | "retrieved" } = {},
): Promise<OcrPageImage[]> {
    if (!envOn("SHINRAI_OCR_PAGE_VISION", true)) return [];
    if (opts.scope === "retrieved") return loadRetrievedPageImages(tenant, product, hits);
    const cap = maxPages();
    const enriched = enrichHitsFromFiles(tenant, product, hits);
    const docs = selectOcrDocuments(enriched);
    if (!docs.length) return [];

    const maxHitPage = new Map<string, number>();
    for (const h of enriched) {
        if (!isOcrVisionSource(h)) continue;
        const id = hitDocId(h);
        const page = Number(h.page_start);
        if (!id || !Number.isInteger(page) || page < 1) continue;
        maxHitPage.set(id, Math.max(maxHitPage.get(id) || 1, page));
    }

    const blobs = new Map<string, LoadedBlob>();
    for (const doc of docs) {
        const blob = loadDocumentBlob(tenant, product, doc.document_id, maxHitPage.get(doc.document_id) || 1);
        if (blob) blobs.set(doc.document_id, blob);
    }

    const pageHint = docs.reduce((sum, doc) => sum + (blobs.get(doc.document_id)?.pageCount ?? 0), 0);
    let edge = maxEdgeForBatch(pageHint);
    const out: OcrPageImage[] = [];

    outer: for (const doc of docs) {
        const blob = blobs.get(doc.document_id);
        if (!blob) continue;
        let n = blob.pageCount;
        for (let page = 1; page <= n; page++) {
            if (cap > 0 && out.length >= cap) break outer;
            const img = await renderPageFromBytes(blob.bytes, blob.filename, page, edge);
            if (!img) break;
            if (page === 1 && img.pageCount > n) {
                n = img.pageCount;
                edge = maxEdgeForBatch(Math.max(pageHint, n));
            }
            out.push({
                document_id: doc.document_id,
                page,
                ref: doc.ref,
                mime: img.mime,
                b64: img.b64,
            });
        }
    }

    const fitted = fitVisionImages(out);
    if (out.length && fitted.length < out.length) {
        console.warn(
            `[ocr-page-vision] truncated ${out.length} → ${fitted.length} page(s) (Hermes 10MB cap)`,
        );
    } else if (fitted.length) {
        console.log(`[ocr-page-vision] attached ${fitted.length} page(s) across ${blobs.size} file(s)`);
    }
    return fitted;
}

export const OCR_PAGE_VISION_INSTRUCTION = [
    "Page images attached to this turn are the FULL SOURCE FILES for the numbered excerpts,",
    "every page of each retrieved scan, in file order then page order.",
    "Read handwriting, charts, and tables from the IMAGE when OCR text conflicts.",
    "Copy visible numbers verbatim. If a figure is unreadable, say so — do not invent rates.",
    "Cite with the same [n] markers as the text excerpts. Do not invent bounding boxes.",
].join(" ");

/** For retrieved pages. Never claims whole files: shown one page and told it was the whole file, the genius
 *  concluded the rest of the document did not exist (the 2026-10-06 fax). */
export const OCR_RETRIEVED_PAGES_INSTRUCTION = [
    "Page images attached to this turn are retrieved PAGES of the top-ranked scanned sources, not whole files:",
    "a page that is not attached can still hold the answer, and its text may be among the numbered excerpts.",
    "The numbered text excerpts are the evidence. Answer from them, and use an image only to read what OCR missed",
    "or garbled (handwriting, stamps, charts, tables). Copy visible numbers verbatim.",
    "Cite every fact with the [n] marker of its excerpt. Do not invent bounding boxes.",
].join(" ");

/** The instruction for the images a turn carries ("" when it carries none). */
export function pageVisionInstruction(images: ReadonlyArray<Pick<OcrPageImage, "scope">> | null | undefined): string {
    if (!images?.length) return "";
    const retrieved = images.some((i) => i.scope === "retrieved");
    const full = images.some((i) => i.scope !== "retrieved");
    if (!retrieved) return OCR_PAGE_VISION_INSTRUCTION;
    return full
        ? `${OCR_RETRIEVED_PAGES_INSTRUCTION} Pages of a document the user pinned are that document's full file.`
        : OCR_RETRIEVED_PAGES_INSTRUCTION;
}
