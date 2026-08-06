/**
 * tokenStore.ts — AES-256-GCM encryption for OAuth refresh tokens at rest.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * F11: when SHINRAI_CRED_ENC_KEY is set (desktop HKDF(WDK,"cred-enc-v1")), AES
 * uses that key — never SHA256(MOAT_SECRET). Appliance path without CRED_ENC_KEY
 * keeps the legacy SHA256(MOAT_SECRET) derivation.
 */
import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import { credentialEncryptionKey } from "../cryptoKeys.ts";

function encryptionKey(): Buffer {
    return credentialEncryptionKey();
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
