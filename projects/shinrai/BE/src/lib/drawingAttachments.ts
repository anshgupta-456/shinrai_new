/**
 * Drawing attachment detection — deck Use case ① Step 1–2.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { bareAddress } from "./google/triage.ts";

const DRAWING_EXT = new Set([".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".pdf"]);
const DRAWING_MIME = new Set([
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/tiff",
    "application/pdf",
]);

export type DrawingAttachment = {
    filename: string;
    mime: string;
    partnerHint: string | null;
};

export function isDrawingFilename(name: string): boolean {
    const lower = name.toLowerCase();
    const dot = lower.lastIndexOf(".");
    if (dot < 0) return false;
    return DRAWING_EXT.has(lower.slice(dot));
}

export function isDrawingMime(mime: string): boolean {
    const base = mime.split(";")[0]?.trim().toLowerCase() ?? "";
    return DRAWING_MIME.has(base);
}

/** True when an email attachment looks like a handwritten/scan drawing. */
export function isDrawingAttachment(filename: string, mime: string): boolean {
    return isDrawingFilename(filename) || isDrawingMime(mime);
}

/**
 * Infer partner/vendor folder name from From header (simple local-part or domain). The address is read the way the
 * inbox reads it (triage.ts bareAddress): the display name is the sender's to choose, so `"<sales@acme.co.jp>"
 * <x@evil.example>` files under evil-example, never under a partner it names.
 */
export function partnerFolderFromEmail(fromHeader: string): string {
    const addr = bareAddress(fromHeader);
    const domain = addr.split("@")[1] ?? addr;
    const slug = domain.replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    return slug || "unknown-partner";
}

export function filterDrawingAttachments(
    files: Array<{ filename: string; mime: string }>,
    fromHeader = "",
): DrawingAttachment[] {
    const partnerHint = fromHeader ? partnerFolderFromEmail(fromHeader) : null;
    return files
        .filter((f) => isDrawingAttachment(f.filename, f.mime))
        .map((f) => ({ filename: f.filename, mime: f.mime, partnerHint }));
}
