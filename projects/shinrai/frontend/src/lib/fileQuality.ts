/**
 * W2.4 — Files UI quality chip. Pure helper; never mutates file bytes.
 */
export type FileQuality = {
    ocr_used: boolean;
    degraded: boolean;
    warnings: string[];
    mean_confidence: number | null;
    /** 1-based pages that came back with (almost) no text — the sidecar's `empty_pages`. */
    empty_pages: number[];
    /** 1-based pages the OCR read with low confidence that the vision model did NOT re-read, and how many there really are. */
    low_pages: number[];
    low_page_count: number;
    /** Pages the Core BE re-read with the vision model (`quality.vision_read_pages`). */
    vision_pages: number[];
    /** Every weak page was re-read by the vision model, so the low-confidence warning no longer applies. */
    low_covered: boolean;
    /** The OCR server could not be reached while this document was read: its image pages were not read (yet). */
    ocr_unavailable: boolean;
};

export type FileQualityChip = {
    kind: "ocr" | "degraded";
    label: string;
};

// Same line as the ingest sidecar's quality card (ingest/shinrai_ingest/quality.py LOW_OCR). Measured: printed pages OCR read score
// 0.96-0.97, handwriting 0.76-0.81; the old 0.6 never marked handwriting.
const LOW_OCR = 0.85;

export function parseFileMeta(meta: unknown): Record<string, unknown> {
    if (meta && typeof meta === "object" && !Array.isArray(meta)) {
        return meta as Record<string, unknown>;
    }
    if (typeof meta !== "string" || !meta.trim()) return {};
    try {
        const parsed = JSON.parse(meta) as unknown;
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
            return parsed as Record<string, unknown>;
        }
    } catch {
        /* ignore */
    }
    return {};
}

export function parseFileQuality(meta: unknown): FileQuality | null {
    const m = parseFileMeta(meta);
    const q = m.quality;
    if (!q || typeof q !== "object" || Array.isArray(q)) return null;
    const o = q as Record<string, unknown>;
    const warnings = Array.isArray(o.warnings)
        ? o.warnings.filter((w): w is string => typeof w === "string" && w.trim() !== "")
        : [];
    const mean =
        typeof o.mean_confidence === "number" && Number.isFinite(o.mean_confidence)
            ? o.mean_confidence
            : null;
    const ocr_used = o.ocr_used === true;
    const empty_pages = Array.isArray(o.empty_pages)
        ? o.empty_pages.filter((p): p is number => typeof p === "number" && Number.isInteger(p) && p >= 1)
        : [];
    const pagesOf = (raw: unknown): number[] =>
        Array.isArray(raw) ? raw.filter((p): p is number => typeof p === "number" && Number.isInteger(p) && p >= 1) : [];
    const weak = pagesOf(o.low_confidence_pages);
    const weak_total =
        typeof o.low_confidence_page_count === "number" && Number.isInteger(o.low_confidence_page_count) && o.low_confidence_page_count >= weak.length
            ? o.low_confidence_page_count
            : weak.length;
    // Pages the vision model re-read stop being weak: only the rest are named and counted.
    const vision_pages = pagesOf(o.vision_read_pages);
    const reread = new Set(vision_pages);
    const low_pages = weak.filter((p) => !reread.has(p));
    const covered = weak.length - low_pages.length;
    const low_page_count = Math.max(0, weak_total - covered);
    const ocr_unavailable = o.ocr_unavailable === true || warnings.includes("ocr_unavailable");
    const lowFlagged = warnings.includes("low_ocr_confidence") || (mean !== null && mean < LOW_OCR);
    const low_covered = lowFlagged && covered > 0 && low_page_count === 0;
    const degraded = ocr_unavailable || warnings.includes("sparse_pages") || (lowFlagged && !low_covered);
    if (!ocr_used && !degraded && warnings.length === 0) return null;
    return { ocr_used, degraded, warnings, mean_confidence: mean, empty_pages, low_pages, low_page_count, vision_pages, low_covered, ocr_unavailable };
}

/** "Page 2" / "Pages 11, 12" / "Pages 3, 4, 5, 6, 7, 8 …": the pages a reader should look at. */
function pageList(pages: number[], ja: boolean): string {
    const shown = pages.slice(0, 6).join(", ");
    const more = pages.length > 6 ? " …" : "";
    if (ja) return `${shown}${more}`;
    return `${pages.length === 1 ? "Page" : "Pages"} ${shown}${more}`;
}

/** Which pages the OCR was unsure of (a few are named, many are counted), and what that means for the text. */
function lowConfidenceLabel(q: FileQuality, ja: boolean): string {
    const n = q.low_page_count;
    if (n === 0) {
        return ja ? "OCR信頼度低 — 誤りを含む可能性があります" : "Low-confidence OCR — the text may contain errors";
    }
    if (n <= 6 && q.low_pages.length === n) {
        return ja
            ? `OCR信頼度が低いページ: ${q.low_pages.join(", ")}（誤りを含む可能性があります）`
            : `Low-confidence OCR on ${n === 1 ? "page" : "pages"} ${q.low_pages.join(", ")} — the text there may contain errors`;
    }
    return ja
        ? `OCR信頼度が低いページ: ${n}件（誤りを含む可能性があります）`
        : `Low-confidence OCR on ${n} pages — the text may contain errors`;
}

export function qualityChip(q: FileQuality | null, ja: boolean): FileQualityChip | null {
    if (!q) return null;
    // OCR was down when this was read: say so, and that it will be read again — never "low confidence".
    if (q.ocr_unavailable) {
        return {
            kind: "degraded",
            label: ja ? "OCR停止中のため画像ページは未読（自動で再読込します）" : "OCR was offline — image pages will be read again automatically",
        };
    }
    if (q.degraded) {
        const lowConfidence =
            !q.low_covered && (q.warnings.includes("low_ocr_confidence") || (q.mean_confidence !== null && q.mean_confidence < LOW_OCR));
        if (lowConfidence) return { kind: "degraded", label: lowConfidenceLabel(q, ja) };
        // Sparse pages: pages that came back with (almost) no text. That is a page that was not read — a chart or a scan —
        // not a reading of low confidence, and the page numbers are what the reader needs.
        if (q.empty_pages.length > 0) {
            return {
                kind: "degraded",
                label: ja ? `読み取れなかったページ: ${pageList(q.empty_pages, true)}` : `${pageList(q.empty_pages, false)} could not be read`,
            };
        }
        return { kind: "degraded", label: ja ? "抽出品質低" : "Low extraction quality" };
    }
    // The OCR distrusted these pages (handwriting, a poor scan) and the vision model read them again: a statement, not a warning.
    if (q.low_covered) {
        const n = q.vision_pages.length;
        return {
            kind: "ocr",
            label: ja
                ? `OCR信頼度の低い${n}ページを画像認識モデルで再読み取りしました`
                : `Low-confidence OCR pages re-read by the vision model (${n} ${n === 1 ? "page" : "pages"})`,
        };
    }
    if (q.ocr_used) {
        return { kind: "ocr", label: ja ? "OCR" : "OCR" };
    }
    return null;
}

const IN_PROGRESS = new Set(["processing", "parsing", "embedding", "transcribing"]);

/** The BE is reading this document right now (it writes these statuses while a job runs). */
export function isBeingRead(meta: unknown): boolean {
    return IN_PROGRESS.has(String(parseFileMeta(meta).status));
}

/**
 * The parser answered 415: this server has no way to read that file type (a legacy .doc/.ppt needs LibreOffice, or the format
 * is unsupported). It says nothing against the file, and reading it again fails the same way — so no Read again, a way out instead.
 */
function isUnreadableType(m: Record<string, unknown>): boolean {
    return m.status === "failed" && /\bingest 415\b/i.test(String(m.reason ?? ""));
}

/**
 * The chip for a document the BE could not read at all (status `failed`). A done document's chip comes from its quality
 * (`qualityChip`); a failed one has none, so without this the viewer said nothing and offered nothing. A refusal for size is
 * named, since "larger than the upload limit" is something a person can act on; any other reason stays a plain statement.
 */
export function failedChip(meta: unknown, ja: boolean): FileQualityChip | null {
    const m = parseFileMeta(meta);
    if (m.status !== "failed") return null;
    if (isUnreadableType(m)) {
        return {
            kind: "degraded",
            label: ja
                ? "このファイル形式は読み取れません — .docx / .pptx / .xlsx / PDF として保存し、もう一度アップロードしてください"
                : "This file type can't be read here — save it as .docx, .pptx, .xlsx or PDF and upload it again",
        };
    }
    const tooLarge = /\bingest 413\b|upload cap|too large/i.test(String(m.reason ?? ""));
    if (ja) return { kind: "degraded", label: tooLarge ? "読み取れませんでした（アップロード上限超過）" : "読み取れませんでした" };
    return { kind: "degraded", label: tooLarge ? "Could not be read — larger than the upload limit" : "Could not be read" };
}

/**
 * Whether the Files view offers "Read again": the document has pages that were not read (sparse pages, OCR offline) or could not
 * be read at all (failed), its original is stored, and nothing is reading it already. A clean document, an OCR-only chip and a
 * recording get no button.
 *
 * A low-confidence reading is the OCR's own verdict on the pixels: reading them again gives the same text — UNLESS the vision
 * lane is on (`weakPageVision`, from the BE) and some weak pages have not been read by the vision model yet (a document read before
 * the lane existed, or pages the model did not reach). Then another pass re-reads exactly those pages with the vision model.
 */
export function canReread(meta: unknown, opts: { weakPageVision?: boolean } = {}): boolean {
    const m = parseFileMeta(meta);
    if (isBeingRead(m)) return false;
    if (typeof m.blob_ext !== "string" || m.blob_ext.length === 0) return false;
    if (m.status === "failed") return !isUnreadableType(m);
    const q = parseFileQuality(m);
    if (q === null || !q.degraded) return false;
    if (q.ocr_unavailable || q.warnings.includes("sparse_pages") || q.empty_pages.length > 0) return true;
    return opts.weakPageVision === true && q.low_pages.length > 0;
}
