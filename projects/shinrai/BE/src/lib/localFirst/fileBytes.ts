/**
 * localFirst/fileBytes.ts — resolve original bytes from workspace CA blobs.
 */
import type { FileRow } from "../../types/shinraiDb.d.ts";
import type { Product } from "../product.ts";
import { getBlob } from "./blobStore.ts";
import { ensureWorkspace } from "./workspace.ts";

export type LocalFileMeta = {
    blob_hash?: string;
    blob_ext?: string;
    local_first?: boolean;
};

export function parseFileMeta(meta: string): LocalFileMeta {
    try {
        const o = JSON.parse(meta || "{}") as Record<string, unknown>;
        return {
            blob_hash: typeof o.blob_hash === "string" ? o.blob_hash : undefined,
            blob_ext: typeof o.blob_ext === "string" ? o.blob_ext : undefined,
            local_first: o.local_first === true,
        };
    } catch {
        return {};
    }
}

function extFromName(name: string): string | null {
    const dot = name.lastIndexOf(".");
    if (dot < 0) return null;
    const ext = name.slice(dot).toLowerCase();
    return /^\.[a-z0-9]{1,16}$/.test(ext) ? ext : null;
}

/** Read original file bytes from local CA store when meta carries blob_hash. */
export function localFileBytes(
    tenant: string,
    product: Product,
    row: FileRow,
    env: NodeJS.ProcessEnv = process.env,
): { bytes: Buffer; ext: string } | null {
    const meta = parseFileMeta(row.meta);
    if (!meta.blob_hash) return null;
    const ws = ensureWorkspace(tenant, product, env);
    const bytes = getBlob(ws.blobs, meta.blob_hash);
    if (!bytes) return null;
    const ext = meta.blob_ext || extFromName(row.name);
    if (!ext) return null;
    return { bytes, ext };
}
