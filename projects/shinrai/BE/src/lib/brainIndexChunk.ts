const META_BLOCK_TYPES = new Set([
    "table",
    "table_row",
    "prose",
    "list",
    "kv",
    "heading",
    "caption",
    "boilerplate",
]);
const META_SOURCE_LANES = new Set([
    "deterministic",
    "pixelrag",
    "unlimited-ocr",
    "qwen9b",
    "asr",
    "ocr",
]);
const META_JSON_MAX = 4000;
const META_STR_LISTS: Record<string, { maxN: number; maxLen: number }> = {
    numbers: { maxN: 32, maxLen: 32 },
    dates: { maxN: 16, maxLen: 32 },
    currencies: { maxN: 8, maxLen: 16 },
    units: { maxN: 16, maxLen: 32 },
    entities: { maxN: 16, maxLen: 80 },
};

function strList(raw: unknown, maxN: number, maxLen: number): string[] | undefined {
    if (!Array.isArray(raw)) return undefined;
    const out = raw
        .filter(
            (n): n is string =>
                typeof n === "string" && n.trim().length > 0 && n.length <= maxLen,
        )
        .slice(0, maxN)
        .map((n) => n.trim());
    return out.length ? out : undefined;
}

/** Known ingest chunk-meta keys only (Stage 3 + 5.2). Oversized / unknown → omit. */
export function sanitizeChunkMeta(raw: unknown): Record<string, unknown> | undefined {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return undefined;
    const o = raw as Record<string, unknown>;
    const out: Record<string, unknown> = {};
    if (typeof o.block_type === "string" && META_BLOCK_TYPES.has(o.block_type)) {
        out.block_type = o.block_type;
    }
    if (typeof o.row_label === "string" && o.row_label.trim()) {
        out.row_label = o.row_label.trim().slice(0, 500);
    }
    for (const [key, lim] of Object.entries(META_STR_LISTS)) {
        const list = strList(o[key], lim.maxN, lim.maxLen);
        if (list) out[key] = list;
    }
    if (typeof o.table_id === "number" && Number.isInteger(o.table_id) && o.table_id >= 0) {
        out.table_id = o.table_id;
    }
    if (typeof o.row_index === "number" && Number.isInteger(o.row_index) && o.row_index >= 0) {
        out.row_index = o.row_index;
    }
    if (typeof o.heading_local === "string" && o.heading_local.trim()) {
        out.heading_local = o.heading_local.trim().slice(0, 200);
    }
    if (o.lang === "ja" || o.lang === "en") out.lang = o.lang;
    if (typeof o.source_lane === "string" && META_SOURCE_LANES.has(o.source_lane)) {
        out.source_lane = o.source_lane;
    }
    if (
        typeof o.position_ratio === "number" &&
        Number.isFinite(o.position_ratio) &&
        o.position_ratio >= 0 &&
        o.position_ratio <= 1
    ) {
        out.position_ratio = Math.round(o.position_ratio * 10000) / 10000;
    }
    if (typeof o.chunks_total === "number" && Number.isInteger(o.chunks_total) && o.chunks_total >= 1) {
        out.chunks_total = o.chunks_total;
    }
    if (typeof o.char_density === "number" && Number.isInteger(o.char_density) && o.char_density >= 0) {
        out.char_density = o.char_density;
    }
    if (typeof o.ocr_confidence === "number" && Number.isFinite(o.ocr_confidence)) {
        out.ocr_confidence = Math.min(1, Math.max(0, o.ocr_confidence));
    }
    if (Object.keys(out).length === 0) return undefined;
    if (JSON.stringify(out).length > META_JSON_MAX) return undefined;
    return out;
}

/**
 * Map one ingest/OCR chunk onto the GBrain /index payload.
 *
 * Sidecar chunks already carry `section_id` / `section_path` (docx, markdown,
 * and heuristic PDF headings). Dropping those fields at the BE made the entire
 * document-first section trail dead on the live index path (audit B2).
 */
export function toBrainIndexChunk(
    raw: Record<string, unknown>,
    index: number,
    bbox: number[] | null = null,
): {
    index: number;
    content: string;
    char_start: number;
    char_end: number;
    page_start: number;
    page_end: number;
    bbox: number[] | null;
    section_id?: string;
    section_path?: string;
    primary_content?: string;
    meta?: Record<string, unknown>;
} | null {
    const content =
        typeof raw.text === "string"
            ? raw.text
            : typeof raw.content === "string"
              ? raw.content
              : "";
    if (!content.trim()) return null;
    const page = typeof raw.page_start === "number" ? raw.page_start : 1;
    const section_id =
        typeof raw.section_id === "string" && raw.section_id.trim()
            ? raw.section_id.trim().slice(0, 256)
            : undefined;
    const section_path =
        typeof raw.section_path === "string" && raw.section_path.trim()
            ? raw.section_path.trim().slice(0, 2048)
            : undefined;
    const primary_content =
        typeof raw.primary_content === "string" && raw.primary_content.trim()
            ? raw.primary_content.trim().slice(0, 20_000)
            : undefined;
    const meta = sanitizeChunkMeta(raw.meta);
    return {
        index,
        content,
        char_start: typeof raw.char_start === "number" ? raw.char_start : 0,
        char_end: typeof raw.char_end === "number" ? raw.char_end : 0,
        page_start: page,
        page_end: typeof raw.page_end === "number" ? raw.page_end : page,
        bbox,
        ...(section_id ? { section_id } : {}),
        ...(section_path ? { section_path } : {}),
        ...(primary_content ? { primary_content } : {}),
        ...(meta ? { meta } : {}),
    };
}
