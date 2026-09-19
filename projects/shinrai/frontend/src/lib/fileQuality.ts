/**
 * W2.4 — Files UI quality chip. Pure helper; never mutates file bytes.
 */
export type FileQuality = {
    ocr_used: boolean;
    degraded: boolean;
    warnings: string[];
    mean_confidence: number | null;
};

export type FileQualityChip = {
    kind: "ocr" | "degraded";
    label: string;
};

const LOW_OCR = 0.6;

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
    const degraded =
        warnings.includes("low_ocr_confidence") ||
        warnings.includes("sparse_pages") ||
        (mean !== null && mean < LOW_OCR);
    if (!ocr_used && !degraded && warnings.length === 0) return null;
    return { ocr_used, degraded, warnings, mean_confidence: mean };
}

export function qualityChip(q: FileQuality | null, ja: boolean): FileQualityChip | null {
    if (!q) return null;
    if (q.degraded) {
        const ocrish =
            q.ocr_used ||
            q.warnings.includes("low_ocr_confidence") ||
            (q.mean_confidence !== null && q.mean_confidence < LOW_OCR);
        return {
            kind: "degraded",
            label: ocrish
                ? ja
                    ? "OCR信頼度低"
                    : "Low-confidence OCR"
                : ja
                  ? "抽出品質低"
                  : "Low extraction quality",
        };
    }
    if (q.ocr_used) {
        return { kind: "ocr", label: ja ? "OCR" : "OCR" };
    }
    return null;
}
