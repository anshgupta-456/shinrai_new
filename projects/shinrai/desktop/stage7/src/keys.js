/**
 * Desktop MOAT keys (§15.2 / F11) — separated from credential encryption.
 * WDK ─HKDF("moat-sign-v1")──→ signing key
 * WDK ─HKDF("cred-enc-v1")──→ credential encryption key
 */
import { hkdf } from "../../stage1/src/keys.js";

export function moatSigningSecret(wdk) {
  // HMAC secret as hex string (≥32 chars) — same shape as SHINRAI_MOAT_SECRET
  return hkdf(wdk, "moat-sign-v1", 32).toString("hex");
}

export function credentialEncKey(wdk) {
  return hkdf(wdk, "cred-enc-v1", 32);
}
