/**
 * cryptoKeys.ts — F11 key split for moat sign vs credential AES (desktop Stage-7).
 *
 * Desktop derives from WDK (keychain-bound):
 *   HKDF(WDK, "moat-sign-v1") → SHINRAI_MOAT_SECRET (hex, HMAC)
 *   HKDF(WDK, "cred-enc-v1")  → SHINRAI_CRED_ENC_KEY (hex of 32 raw bytes)
 *
 * Core never holds the WDK. Desktop (or a test harness) injects the two
 * derived materials. When CRED_ENC_KEY is unset, appliance path keeps the
 * legacy AES key = SHA256(MOAT_SECRET) so existing vaults keep working.
 *
 * Labels and HKDF params must stay byte-identical to
 * `desktop/stage7/src/keys.js` + `desktop/stage1/src/keys.js`.
 */
import { createHash, hkdfSync } from "node:crypto";

export const CRED_ENC_KEY_ENV = "SHINRAI_CRED_ENC_KEY";
export const MOAT_SIGN_INFO = "moat-sign-v1";
export const CRED_ENC_INFO = "cred-enc-v1";

/** Same HKDF as desktop stage1 `hkdf()` — empty salt, UTF-8 info label. */
export function hkdfLabel(ikm: Buffer, info: string, length = 32): Buffer {
    return Buffer.from(hkdfSync("sha256", ikm, Buffer.alloc(0), Buffer.from(info), length));
}

/** Desktop injects this as SHINRAI_MOAT_SECRET (hex ≥32 chars). */
export function moatSigningSecretFromWdk(wdk: Buffer): string {
    return hkdfLabel(wdk, MOAT_SIGN_INFO, 32).toString("hex");
}

/** Desktop injects this as SHINRAI_CRED_ENC_KEY (hex of 32 bytes). */
export function credentialEncKeyFromWdk(wdk: Buffer): Buffer {
    return hkdfLabel(wdk, CRED_ENC_INFO, 32);
}

export function credentialEncKeyHexFromWdk(wdk: Buffer): string {
    return credentialEncKeyFromWdk(wdk).toString("hex");
}

/**
 * Parse SHINRAI_CRED_ENC_KEY: 64-char hex (preferred) or base64/base64url of 32 bytes.
 */
export function parseCredentialEncKey(raw: string): Buffer {
    const s = raw.trim();
    if (/^[0-9a-fA-F]{64}$/.test(s)) {
        return Buffer.from(s, "hex");
    }
    let buf: Buffer;
    try {
        buf = Buffer.from(s, "base64url");
        if (buf.length !== 32) buf = Buffer.from(s, "base64");
    } catch {
        throw new Error(`${CRED_ENC_KEY_ENV} must be 64-char hex or base64 of 32 bytes`);
    }
    if (buf.length !== 32) {
        throw new Error(`${CRED_ENC_KEY_ENV} must decode to exactly 32 bytes`);
    }
    return buf;
}

/** True when AES for vaults can run (split key or legacy moat secret). */
export function hasCredentialEncryption(): boolean {
    const split = process.env[CRED_ENC_KEY_ENV];
    if (split && split.trim().length > 0) return true;
    const moat = process.env.SHINRAI_MOAT_SECRET;
    return Boolean(moat && moat.length >= 32);
}

/**
 * AES-256-GCM key for OAuth/IMAP/GitHub vaults.
 * Prefer explicit CRED_ENC_KEY (F11); else legacy SHA256(MOAT_SECRET).
 */
export function credentialEncryptionKey(): Buffer {
    const split = process.env[CRED_ENC_KEY_ENV];
    if (split && split.trim().length > 0) {
        return parseCredentialEncKey(split);
    }
    const secret = process.env.SHINRAI_MOAT_SECRET;
    if (!secret || secret.length < 32) {
        throw new Error(
            "SHINRAI_CRED_ENC_KEY or SHINRAI_MOAT_SECRET (>=32 chars) required for credential encryption",
        );
    }
    return createHash("sha256").update(secret).digest();
}

/** True when F11 split is active (cred key independent of moat secret). */
export function isCredentialKeySplit(): boolean {
    const split = process.env[CRED_ENC_KEY_ENV];
    return Boolean(split && split.trim().length > 0);
}
