/**
 * local-first-key-split.smoke.mjs — F11 Stage-7 key inject into Core.
 *
 * Desktop derives moat-sign + cred-enc from WDK via HKDF; Core receives both
 * as env. Proves: AES round-trip on CRED_ENC_KEY, moat cannot open ciphertext,
 * Core HKDF matches desktop/stage7/keys.js, rotating moat keeps vaults readable.
 */
import assert from "node:assert/strict";
import { createCipheriv, createDecipheriv, createHash, randomBytes } from "node:crypto";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
    CRED_ENC_KEY_ENV,
    credentialEncKeyFromWdk,
    credentialEncKeyHexFromWdk,
    credentialEncryptionKey,
    hasCredentialEncryption,
    isCredentialKeySplit,
    moatSigningSecretFromWdk,
} from "../src/lib/cryptoKeys.ts";
import { encryptSecret, decryptSecret } from "../src/lib/google/tokenStore.ts";
import {
    APPROVAL_ACTION_KINDS,
    moatSecret,
    signApprovalToken,
    verifyApprovalToken,
} from "../src/lib/moat.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const desktopKeys = require(
    path.join(__dirname, "../../desktop/stage7/src/keys.js"),
);

const prev = {
    MOAT: process.env.SHINRAI_MOAT_SECRET,
    CRED: process.env[CRED_ENC_KEY_ENV],
};

let failures = 0;
function check(name, fn) {
    try {
        fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

function restore() {
    if (prev.MOAT === undefined) delete process.env.SHINRAI_MOAT_SECRET;
    else process.env.SHINRAI_MOAT_SECRET = prev.MOAT;
    if (prev.CRED === undefined) delete process.env[CRED_ENC_KEY_ENV];
    else process.env[CRED_ENC_KEY_ENV] = prev.CRED;
}

const wdk = randomBytes(32);
const moatHex = moatSigningSecretFromWdk(wdk);
const credHex = credentialEncKeyHexFromWdk(wdk);

console.log("local-first-key-split.smoke");

check("Core HKDF matches desktop stage7 keys.js", () => {
    assert.equal(moatHex, desktopKeys.moatSigningSecret(wdk));
    assert.equal(
        credentialEncKeyFromWdk(wdk).toString("hex"),
        desktopKeys.credentialEncKey(wdk).toString("hex"),
    );
    assert.notEqual(moatHex, credHex);
});

check("inject split keys → AES round-trip + split flag", () => {
    process.env.SHINRAI_MOAT_SECRET = moatHex;
    process.env[CRED_ENC_KEY_ENV] = credHex;
    assert.equal(isCredentialKeySplit(), true);
    assert.equal(hasCredentialEncryption(), true);
    assert.equal(moatSecret(), moatHex);
    const blob = encryptSecret("oauth-refresh-token");
    assert.equal(decryptSecret(blob), "oauth-refresh-token");
    // Key material itself is the HKDF output, not SHA256(moat)
    assert.equal(
        credentialEncryptionKey().toString("hex"),
        credHex,
    );
    assert.notEqual(
        credentialEncryptionKey().toString("hex"),
        createHash("sha256").update(moatHex).digest().toString("hex"),
    );
});

check("F11: moat material cannot open credential ciphertext", () => {
    process.env.SHINRAI_MOAT_SECRET = moatHex;
    process.env[CRED_ENC_KEY_ENV] = credHex;
    const blob = Buffer.from(encryptSecret("secret-pat"), "base64url");
    const wrongFromMoatHex = Buffer.from(moatHex.slice(0, 64), "hex");
    const wrongFromSha = createHash("sha256").update(moatHex).digest();
    for (const wrong of [wrongFromMoatHex, wrongFromSha]) {
        try {
            const iv = blob.subarray(0, 12);
            const tag = blob.subarray(12, 28);
            const enc = blob.subarray(28);
            const decipher = createDecipheriv("aes-256-gcm", wrong, iv);
            decipher.setAuthTag(tag);
            decipher.update(enc);
            decipher.final();
            throw new Error("wrong key opened ciphertext");
        } catch (e) {
            if (e.message === "wrong key opened ciphertext") throw e;
            // expected auth failure
        }
    }
});

check("moat sign/verify with injected HKDF secret", () => {
    process.env.SHINRAI_MOAT_SECRET = moatHex;
    process.env[CRED_ENC_KEY_ENV] = credHex;
    const secret = moatSecret();
    assert.ok(secret && secret.length >= 32);
    const token = signApprovalToken(
        {
            action_kind: APPROVAL_ACTION_KINDS[0],
            tenant_id: "t-key-split",
            product: "corporate",
            nonce: "n1",
            expires_at: new Date(Date.now() + 60_000).toISOString(),
        },
        secret,
    );
    const good = verifyApprovalToken(token, secret);
    assert.equal(good.ok, true);
    const bad = verifyApprovalToken(token, secret + "x");
    assert.equal(bad.ok, false);
});

check("rotate moat secret keeps vault readable (same CRED_ENC_KEY)", () => {
    process.env.SHINRAI_MOAT_SECRET = moatHex;
    process.env[CRED_ENC_KEY_ENV] = credHex;
    const blob = encryptSecret("survives-moat-rotation");
    process.env.SHINRAI_MOAT_SECRET = moatSigningSecretFromWdk(randomBytes(32));
    assert.equal(decryptSecret(blob), "survives-moat-rotation");
});

check("legacy path: no CRED_ENC_KEY → SHA256(MOAT) still works", () => {
    delete process.env[CRED_ENC_KEY_ENV];
    process.env.SHINRAI_MOAT_SECRET = "legacy-appliance-moat-secret-32chars!!";
    assert.equal(isCredentialKeySplit(), false);
    const blob = encryptSecret("legacy-token");
    assert.equal(decryptSecret(blob), "legacy-token");
    assert.equal(
        credentialEncryptionKey().toString("hex"),
        createHash("sha256")
            .update("legacy-appliance-moat-secret-32chars!!")
            .digest()
            .toString("hex"),
    );
});

restore();

if (failures > 0) {
    console.error(`FAILED: ${failures}`);
    process.exit(1);
}
console.log("ALL GREEN");
