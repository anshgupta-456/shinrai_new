/**
 * tokenStore.ts — AES-256-GCM encryption for OAuth refresh tokens at rest.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { createCipheriv, createDecipheriv, createHash, randomBytes } from "node:crypto";

function encryptionKey(): Buffer {
    const secret = process.env.SHINRAI_MOAT_SECRET;
    if (!secret || secret.length < 32) {
        throw new Error("SHINRAI_MOAT_SECRET must be >= 32 chars for token encryption");
    }
    return createHash("sha256").update(secret).digest();
}

/** Encrypt plaintext for storage in google_accounts.encrypted_refresh. */
export function encryptSecret(plaintext: string): string {
    const iv = randomBytes(12);
    const cipher = createCipheriv("aes-256-gcm", encryptionKey(), iv);
    const enc = Buffer.concat([cipher.update(plaintext, "utf8"), cipher.final()]);
    const tag = cipher.getAuthTag();
    return Buffer.concat([iv, tag, enc]).toString("base64url");
}

/** Decrypt a blob from google_accounts.encrypted_refresh. */
export function decryptSecret(blob: string): string {
    const buf = Buffer.from(blob, "base64url");
    const iv = buf.subarray(0, 12);
    const tag = buf.subarray(12, 28);
    const enc = buf.subarray(28);
    const decipher = createDecipheriv("aes-256-gcm", encryptionKey(), iv);
    decipher.setAuthTag(tag);
    return Buffer.concat([decipher.update(enc), decipher.final()]).toString("utf8");
}
