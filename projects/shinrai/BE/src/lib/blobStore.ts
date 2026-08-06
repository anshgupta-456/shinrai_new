/**
 * blobStore.ts — ns-gated original-file bytes (the TRUST primitive's substrate).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Originals live OUTSIDE the DB at <dataDir>/blobs/<tenant>/<product>/<file_id><ext>
 * so citation bboxes can be drawn over the real page. Paths are built from the
 * VERIFIED principal + a server-generated file_id — never from user input.
 */
import {
    createReadStream,
    existsSync,
    mkdirSync,
    readFileSync,
    statSync,
    unlinkSync,
    writeFileSync,
} from "node:fs";
import { join, dirname } from "node:path";
import { blobRootForProduct } from "./dbPaths.ts";

const SAFE_ID = /^[a-z0-9_:-]{1,64}$/i;
const SAFE_EXT = /^\.[a-z0-9]{1,8}$/i;
// Tenant ids are minted by us (the operator bootstrap and seed constants):
// lowercase alnum, dot, underscore, colon, hyphen. Defense-in-depth so a
// malformed/hostile `tid` claim can never escape the blob root via `..` or an
// absolute segment.
const SAFE_TENANT = /^[a-z0-9._:-]{1,128}$/i;

function blobPath(tenant: string, product: string, fileId: string, ext: string): string {
    if (!SAFE_ID.test(fileId) || (ext !== "" && !SAFE_EXT.test(ext))) {
        throw new Error("blobStore: unsafe id/ext");
    }
    if (!SAFE_TENANT.test(tenant) || tenant.includes("..")) {
        throw new Error("blobStore: unsafe tenant");
    }
    if (product !== "corporate" && product !== "education" && product !== "factory") {
        throw new Error("blobStore: unsafe product");
    }
    return join(blobRootForProduct(product), tenant, product, `${fileId}${ext.toLowerCase()}`);
}

export function extOf(filename: string): string {
    const m = /(\.[a-z0-9]{1,8})$/i.exec(filename);
    return m ? m[1].toLowerCase() : "";
}

export function putBlob(
    tenant: string,
    product: string,
    fileId: string,
    ext: string,
    bytes: Buffer,
): void {
    const p = blobPath(tenant, product, fileId, ext);
    mkdirSync(dirname(p), { recursive: true });
    writeFileSync(p, bytes);
}

export function blobInfo(
    tenant: string,
    product: string,
    fileId: string,
    ext: string,
): { path: string; size: number } | null {
    try {
        const p = blobPath(tenant, product, fileId, ext);
        if (!existsSync(p)) return null;
        return { path: p, size: statSync(p).size };
    } catch {
        return null;
    }
}

/** Read blob bytes (meetings TranscriptIR, etc.). null when missing/unsafe. */
export function readBlob(
    tenant: string,
    product: string,
    fileId: string,
    ext: string,
): Buffer | null {
    try {
        const info = blobInfo(tenant, product, fileId, ext);
        if (!info) return null;
        return readFileSync(info.path);
    } catch {
        return null;
    }
}

export function blobStream(tenant: string, product: string, fileId: string, ext: string) {
    return createReadStream(blobPath(tenant, product, fileId, ext));
}

export function deleteBlob(tenant: string, product: string, fileId: string, ext: string): void {
    try {
        const p = blobPath(tenant, product, fileId, ext);
        if (existsSync(p)) unlinkSync(p);
    } catch {
        /* best-effort — metadata row is the source of truth */
    }
}

export const MIME_BY_EXT: Record<string, string> = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
};
