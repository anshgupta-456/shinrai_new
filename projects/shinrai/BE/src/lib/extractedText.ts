/**
 * extractedText.ts — OCR/sidecar text persisted on the file row.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * GBrain /document/text is fail-soft empty when indexing is off or down.
 * The Files Extracted tab used to hide in that case even after a successful
 * sidecar/OCR parse. Store the concatenated chunk text on file meta so the
 * teacher can read it, and so /text can fall back without GBrain.
 */
export const EXTRACTED_TEXT_MAX = 100_000;

function chunkText(raw: unknown): string {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return "";
    const o = raw as Record<string, unknown>;
    const t = typeof o.text === "string" ? o.text : typeof o.content === "string" ? o.content : "";
    return t.replace(/\[Non-Text\]/gi, "").trim();
}

/** Concatenate ingest/OCR chunks for display. Empty / placeholder chunks drop. */
export function extractedTextFromChunks(
    chunks: readonly unknown[],
    max = EXTRACTED_TEXT_MAX,
): string {
    const parts: string[] = [];
    for (const chunk of chunks) {
        const t = chunkText(chunk);
        if (t) parts.push(t);
    }
    return parts.join("\n\n").slice(0, max);
}

function metaObject(meta: unknown): Record<string, unknown> {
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

/** Read persisted OCR/sidecar text from a file-row meta blob. */
export function extractedTextFromMeta(meta: unknown): string {
    const t = metaObject(meta).extracted_text;
    return typeof t === "string" ? t.replace(/\[Non-Text\]/gi, "").replace(/\n{3,}/g, "\n\n").trim() : "";
}
