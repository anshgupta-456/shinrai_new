/**
 * localFirst/blobStore.ts — content-addressed blobs under workspace/blobs/sha256/…
 * Plain (unencrypted) for Core wedge; desktop AEAD remains Stage-4 path.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

function blobPath(blobsRoot: string, hashHex: string): string {
    return path.join(blobsRoot, "sha256", hashHex.slice(0, 2), hashHex.slice(2, 4), hashHex);
}

export function contentHash(bytes: Buffer): string {
    return crypto.createHash("sha256").update(bytes).digest("hex");
}

export function blobExists(blobsRoot: string, hashHex: string): boolean {
    return fs.existsSync(blobPath(blobsRoot, hashHex));
}

/**
 * @returns {{ hash: string, path: string, wrote: boolean }}
 */
export function putBlob(
    blobsRoot: string,
    plainBytes: Buffer,
): { hash: string; path: string; wrote: boolean } {
    const hash = contentHash(plainBytes);
    const dest = blobPath(blobsRoot, hash);
    if (fs.existsSync(dest)) {
        return { hash, path: dest, wrote: false };
    }
    fs.mkdirSync(path.dirname(dest), { recursive: true, mode: 0o700 });
    const tmp = `${dest}.tmp-${process.pid}-${Date.now()}`;
    fs.writeFileSync(tmp, plainBytes, { mode: 0o600 });
    fs.renameSync(tmp, dest);
    return { hash, path: dest, wrote: true };
}

export function getBlob(blobsRoot: string, hashHex: string): Buffer | null {
    const dest = blobPath(blobsRoot, hashHex);
    if (!fs.existsSync(dest)) return null;
    return fs.readFileSync(dest);
}
