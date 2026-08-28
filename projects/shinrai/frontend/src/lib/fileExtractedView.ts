/**
 * fileExtractedView.ts — when FileViewer should offer the Extracted tab.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Images are OCR'd at ingest, but they are also "renderable" originals.
 * Gating the tab on GBrain `chunks_indexed` hid OCR text whenever indexing
 * failed or the selected row was a stale pre-index snapshot.
 */
// Extension is REQUIRED here, unlike every other sibling import in src/lib.
// Those are all `import type`, which type-stripping erases, so Node never
// resolves them. `parseFileMeta` is a value: the import survives to runtime and
// `node --test` cannot resolve an extensionless specifier. `tsc` then rejected
// the extension (TS5097) until `allowImportingTsExtensions` was set in
// tsconfig.json - see the note there. Duplicating parseFileMeta to dodge this
// was the other option, and a second meta parser is exactly the D-003 defect.
import { parseFileMeta } from "./fileQuality.ts";

const IMAGE = /\.(png|jpe?g|gif|webp|tiff?)$/i;
const TEXTUAL = /\.(txt|md|csv|json|log)$/i;
const RENDERABLE = /\.(pdf|png|jpe?g|gif|webp|tiff?)$/i;

function asCount(v: unknown): number {
    if (typeof v === "number" && Number.isFinite(v) && v > 0) return v;
    if (typeof v === "string" && v.trim() !== "") {
        const n = Number(v);
        if (Number.isFinite(n) && n > 0) return n;
    }
    return 0;
}

function blobExtOf(name: string, meta: Record<string, unknown>): string {
    const fromMeta = typeof meta.blob_ext === "string" ? meta.blob_ext.trim() : "";
    const fromName = name.includes(".") ? name.slice(name.lastIndexOf(".")) : "";
    const raw = (fromMeta || fromName).toLowerCase();
    if (!raw) return "";
    return raw.startsWith(".") ? raw : `.${raw}`;
}

export function fileHasExtractedView(row: { name: string; meta?: string }): boolean {
    const meta = parseFileMeta(row.meta);
    if (typeof meta.minutes_md === "string" || typeof meta.feedback === "string") {
        return false;
    }
    const ext = blobExtOf(row.name, meta);
    const hasBlob = typeof meta.blob_ext === "string" && meta.blob_ext.length > 0;
    const extracted =
        typeof meta.extracted_text === "string" && meta.extracted_text.trim().length > 0;
    if (extracted || asCount(meta.chunks_indexed) > 0 || TEXTUAL.test(ext)) return true;
    // Images go through OCR; office docs are extractable even when they don't
    // render as a page image. PDFs still need real indexed/stored text.
    if (IMAGE.test(ext) && hasBlob) return true;
    return Boolean(hasBlob && !RENDERABLE.test(ext));
}
