/**
 * Desktop mint handler factory — owns HMAC mint with HKDF(WDK,"moat-sign-v1").
 * Electron main registers the returned function into Core via setMoatMintHandler
 * (in-process embed) or an IPC shim. Core never first-signs when
 * SHINRAI_MOAT_MINT_EXTERNAL=1.
 *
 * Intent validation + token shape match Core `signActionIntentWithSecret`
 * (Hermes `draft_[32hex]` envelopes). MoatRuntime.mint remains the ULID path
 * for pure-desktop orchestrator (Stage 8 mintBridge).
 */
import { moatSigningSecret } from "./keys.js";
import { loadShippedMoat } from "./loadMoat.js";

const DRAFT_TOKEN_MAX_BYTES = 8192;
const DRAFT_TEXT_MAX = 4000;

/**
 * @param {Buffer} wdk
 * @returns {(raw: unknown, tenant: string, product: string) => object | null}
 */
export function createDesktopMintHandler(wdk) {
  const secret = moatSigningSecret(wdk);
  const moat = loadShippedMoat();
  const kinds = new Set(moat.APPROVAL_ACTION_KINDS);

  return function desktopMintActionIntent(raw, tenant, product) {
    if (typeof raw !== "object" || raw === null) return null;
    const d = raw;
    if (d.__shinrai_action_intent__ !== true) return null;
    if ("token" in d && d.token != null && d.token !== "") return null;

    const { draft_id, action_kind, title, summary, expires_at, tenant_id, nonce, body } = d;
    if (typeof draft_id !== "string" || !/^draft_[0-9a-f]{32}$/.test(draft_id)) return null;
    if (typeof action_kind !== "string" || !kinds.has(action_kind)) return null;
    if (typeof tenant_id !== "string" || tenant_id !== tenant) return null;
    if (d.product !== product) return null;
    if (typeof title !== "string" || typeof summary !== "string") return null;
    if (typeof expires_at !== "string" || expires_at.length > 64) return null;
    if (typeof nonce !== "string" || nonce.length < 16 || nonce.length > 128) return null;
    if (typeof body !== "string" || body.length > 100_000) return null;

    const payload = {
      action_kind,
      tenant_id,
      product,
      draft_id,
      nonce,
      expires_at,
      title: title.slice(0, 300),
      summary: summary.slice(0, 2000),
      body,
    };
    const token = moat.signApprovalToken(payload, secret);
    if (!moat.verifyApprovalToken(token, secret).ok) return null;
    if (token.length > DRAFT_TOKEN_MAX_BYTES) return null;

    return {
      draft_id,
      action_kind,
      title: title.slice(0, DRAFT_TEXT_MAX),
      summary: summary.slice(0, DRAFT_TEXT_MAX),
      token,
      expires_at,
    };
  };
}
