/**
 * Content-addressed blob store (§7.1).
 * Path: blobs/sha256/ab/cd/<hash>
 * AEAD: AES-256-GCM key=HKDF(WDK,"blob:"+hash) nonce=hash[0..12]
 * Write order: temp → fsync → atomic rename; catalog row AFTER blob.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { hkdf } from "../../stage1/src/keys.js";

function blobKey(wdk, hashHex) {
  return hkdf(wdk, `blob:${hashHex}`, 32);
}

function blobPath(blobsRoot, hashHex) {
  const a = hashHex.slice(0, 2);
  const b = hashHex.slice(2, 4);
  return path.join(blobsRoot, "sha256", a, b, hashHex);
}

export function contentHash(bytes) {
  return crypto.createHash("sha256").update(bytes).digest("hex");
}

/**
 * @returns {{ hash: string, path: string, wrote: boolean }}
 */
export function putBlob(blobsRoot, wdk, plainBytes) {
  const hash = contentHash(plainBytes);
  const dest = blobPath(blobsRoot, hash);
  if (fs.existsSync(dest)) {
    return { hash, path: dest, wrote: false };
  }
  fs.mkdirSync(path.dirname(dest), { recursive: true, mode: 0o700 });
  const key = blobKey(wdk, hash);
  const nonce = Buffer.from(hash.slice(0, 24), "hex").subarray(0, 12);
  const cipher = crypto.createCipheriv("aes-256-gcm", key, nonce);
  const ct = Buffer.concat([cipher.update(plainBytes), cipher.final()]);
  const tag = cipher.getAuthTag();
  const packed = Buffer.concat([tag, ct]); // nonce derived from hash
  const tmp = `${dest}.tmp-${process.pid}-${Date.now()}`;
  const fd = fs.openSync(tmp, "w", 0o600);
  try {
    fs.writeFileSync(fd, packed);
    fs.fsyncSync(fd);
  } finally {
    fs.closeSync(fd);
  }
  fs.renameSync(tmp, dest);
  return { hash, path: dest, wrote: true };
}

export function getBlob(blobsRoot, wdk, hashHex) {
  const dest = blobPath(blobsRoot, hashHex);
  if (!fs.existsSync(dest)) return null;
  const packed = fs.readFileSync(dest);
  const tag = packed.subarray(0, 16);
  const ct = packed.subarray(16);
  const key = blobKey(wdk, hashHex);
  const nonce = Buffer.from(hashHex.slice(0, 24), "hex").subarray(0, 12);
  const decipher = crypto.createDecipheriv("aes-256-gcm", key, nonce);
  decipher.setAuthTag(tag);
  return Buffer.concat([decipher.update(ct), decipher.final()]);
}

export function blobExists(blobsRoot, hashHex) {
  return fs.existsSync(blobPath(blobsRoot, hashHex));
}

/** Orphan GC: blobs with no document reference → trash/ */
export function gcOrphanBlobs(blobsRoot, trashDir, referencedHashes) {
  const root = path.join(blobsRoot, "sha256");
  if (!fs.existsSync(root)) return { moved: 0 };
  const refs = new Set(referencedHashes);
  let moved = 0;
  for (const a of fs.readdirSync(root)) {
    const aDir = path.join(root, a);
    if (!fs.statSync(aDir).isDirectory()) continue;
    for (const b of fs.readdirSync(aDir)) {
      const bDir = path.join(aDir, b);
      if (!fs.statSync(bDir).isDirectory()) continue;
      for (const name of fs.readdirSync(bDir)) {
        if (name.includes(".tmp-")) continue;
        if (!refs.has(name)) {
          fs.mkdirSync(trashDir, { recursive: true, mode: 0o700 });
          const dest = path.join(trashDir, name);
          fs.renameSync(path.join(bDir, name), dest);
          moved += 1;
        }
      }
    }
  }
  return { moved };
}
