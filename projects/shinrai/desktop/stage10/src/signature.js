/**
 * Publisher signature — verified before load (§13.2).
 * Stage 10 gate uses HMAC-SHA256 with a pinned test publisher key (no secrets in git).
 */
import crypto from "node:crypto";

/** Test-only publisher key material (not a product secret). */
export const TEST_PUBLISHER_SECRET = "shinrai-stage10-plugin-publisher-test-key";

export function signManifest(manifest, secret = TEST_PUBLISHER_SECRET) {
  const body = canonicalSignBody(manifest);
  return crypto.createHmac("sha256", secret).update(body, "utf8").digest("hex");
}

export function verifySignature(manifest, secret = TEST_PUBLISHER_SECRET) {
  const expected = signManifest(
    { ...manifest, signature: undefined },
    secret
  );
  const got = Buffer.from(String(manifest.signature || ""), "utf8");
  const exp = Buffer.from(expected, "utf8");
  if (got.length !== exp.length) return false;
  return crypto.timingSafeEqual(got, exp);
}

function canonicalSignBody(m) {
  // Sign identity + caps only (hooks/resources are local policy, not publisher identity).
  return JSON.stringify({
    id: m.id,
    version: m.version,
    tier: m.tier,
    sha256: m.sha256,
    capabilities: m.capabilities || {},
  });
}

export function assertVerified(manifest, secret = TEST_PUBLISHER_SECRET) {
  if (!verifySignature(manifest, secret)) {
    const err = new Error("bad signature / unknown publisher");
    err.code = "plugin.bad_signature";
    throw err;
  }
}
