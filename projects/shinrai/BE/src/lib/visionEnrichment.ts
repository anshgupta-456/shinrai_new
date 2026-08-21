/**
 * Vision enrichment (PixelRAG / Unlimited-OCR) is for pages and images.
 * Office/text already has a faithful sidecar extract — running UOCR over a
 * .docx blob collapses a long parse (e.g. 96 chunks) into a handful of pages.
 */
const VISION_ENRICH_EXTS = new Set([
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".tif",
    ".tiff",
    ".gif",
    ".bmp",
]);

export function fileExtOf(filename: string): string {
    const i = filename.lastIndexOf(".");
    return i >= 0 ? filename.slice(i).toLowerCase() : "";
}

export function shouldVisionEnrich(filename: string, sourceKind?: string | null): boolean {
    const kind = (sourceKind || "").trim().toLowerCase();
    if (kind === "office" || kind === "meeting_transcript" || kind === "text") return false;
    return VISION_ENRICH_EXTS.has(fileExtOf(filename));
}

/**
 * Refuse a vision re-index that throws away a much larger sidecar parse.
 *
 * Compare CHARACTERS, never chunk counts: chunk size is lane-dependent, so a
 * count comparison mis-fires badly. A screenshot OCRs into ~17 one-line chunks
 * while the vision lane returns the same page as 2 full markdown chunks — the
 * count says "collapse!", the text says "same page, cleaner". Only a real loss
 * of content (a long parse replaced by a fragment) is refused.
 */
export const ENRICH_MIN_PRIOR_CHARS = 1500;

export function enrichedTextIsSafeToReplace(priorChars: number, nextChars: number): boolean {
    if (!Number.isFinite(nextChars) || nextChars <= 0) return false;
    if (!Number.isFinite(priorChars) || priorChars < ENRICH_MIN_PRIOR_CHARS) return true;
    return nextChars * 3 >= priorChars;
}

/** Total characters across index-ready chunks (the volume the guard compares). */
export function chunkTextLength(chunks: Array<{ content?: unknown }>): number {
    let n = 0;
    for (const c of chunks) {
        if (typeof c?.content === "string") n += c.content.length;
    }
    return n;
}
