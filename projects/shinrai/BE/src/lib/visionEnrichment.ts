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

/** Refuse a vision re-index that throws away a much larger sidecar parse. */
export function enrichedChunksAreSafeToReplace(priorIndexed: number, nextCount: number): boolean {
    if (!Number.isFinite(nextCount) || nextCount <= 0) return false;
    if (!Number.isFinite(priorIndexed) || priorIndexed <= 0) return true;
    if (priorIndexed >= 8 && nextCount * 3 < priorIndexed) return false;
    return true;
}
