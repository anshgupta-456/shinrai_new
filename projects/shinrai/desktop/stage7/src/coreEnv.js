/**
 * Core launch env fragment from a workspace WDK (Stage-7 / F11).
 *
 * Desktop main unwraps WDK via the keychain-bound device key, then injects
 * ONLY derived materials into the Core child — never the raw WDK.
 *
 *   SHINRAI_MOAT_SECRET   ← HKDF(WDK, "moat-sign-v1") hex
 *   SHINRAI_CRED_ENC_KEY  ← HKDF(WDK, "cred-enc-v1")  hex (32 bytes)
 */
import { credentialEncKey, moatSigningSecret } from "./keys.js";

export const CORE_MOAT_ENV = "SHINRAI_MOAT_SECRET";
export const CORE_CRED_ENV = "SHINRAI_CRED_ENC_KEY";

/**
 * @param {Buffer} wdk
 * @returns {{ SHINRAI_MOAT_SECRET: string, SHINRAI_CRED_ENC_KEY: string }}
 */
export function buildCoreKeyEnv(wdk) {
  if (!Buffer.isBuffer(wdk) || wdk.length !== 32) {
    throw new Error("wdk must be a 32-byte Buffer");
  }
  return {
    [CORE_MOAT_ENV]: moatSigningSecret(wdk),
    [CORE_CRED_ENV]: credentialEncKey(wdk).toString("hex"),
  };
}

/**
 * Merge key env into a base process env for spawning Core.
 * Strips any accidental WDK / device-key leakage keys from the child map.
 *
 * @param {NodeJS.ProcessEnv} [base]
 * @param {Buffer} wdk
 * @param {{ localFirst?: boolean, dataRoot?: string, externalMint?: boolean }} [opts]
 */
export function mergeCoreLaunchEnv(base = process.env, wdk, opts = {}) {
  const keys = buildCoreKeyEnv(wdk);
  const out = { ...base, ...keys };
  if (opts.localFirst !== false) {
    out.SHINRAI_LOCAL_FIRST = "1";
  }
  if (opts.externalMint !== false && opts.localFirst !== false) {
    // Desktop owns mint; Core registers createDesktopMintHandler at boot.
    out.SHINRAI_MOAT_MINT_EXTERNAL = "1";
  }
  if (opts.dataRoot) {
    out.SHINRAI_DATA_ROOT = opts.dataRoot;
  }
  // Never forward unwrap material into Core.
  delete out.SHINRAI_WDK;
  delete out.SHINRAI_WDK_HEX;
  delete out.SHINRAI_DEVICE_KEY;
  delete out.SHINRAI_DEVICE_KEY_HEX;
  return out;
}

/** True if env has both F11 materials (ready for Core vault + moat). */
export function hasCoreKeyEnv(env = process.env) {
  const moat = env[CORE_MOAT_ENV];
  const cred = env[CORE_CRED_ENV];
  return Boolean(moat && moat.length >= 32 && cred && /^[0-9a-fA-F]{64}$/.test(cred));
}
