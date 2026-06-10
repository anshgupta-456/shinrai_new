/**
 * google-token.smoke.mjs — AES-256-GCM round-trip for OAuth refresh tokens.
 */
import assert from "node:assert/strict";

process.env.SHINRAI_MOAT_SECRET = "test-moat-secret-0123456789abcdef";

const { encryptSecret, decryptSecret } = await import("../src/lib/google/tokenStore.ts");

const plain = "refresh_token_example_abc123";
const blob = encryptSecret(plain);
assert.notEqual(blob, plain);
assert.equal(decryptSecret(blob), plain);
assert.throws(() => decryptSecret("bad"));

console.log("google-token.smoke: 1/1 OK");
