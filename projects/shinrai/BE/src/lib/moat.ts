/**
 * moat.ts — the Core BE's path to the byte-intact moat verifier.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Loads the SHIPPED moat/hmac/agentApprovals.ts at runtime (never a copy — the
 * byte-parity gate slices that file's bytes). The import specifier is a
 * computed string ON PURPOSE: the moat file's helper bodies are deliberately
 * un-annotated raw JS (parity-sliced; see agentApprovals.types.ts) and must
 * not enter tsc's check graph. The type surface is declared here and the boot
 * self-test proves the runtime actually matches it.
 *
 * The Core VERIFIES tokens at landing and NEVER re-signs a stored token
 * (sacred invariant #1). signApprovalToken is used for: boot self-test, test
 * harnesses, and B6 first-sign of unsigned Hermes ActionIntents (Hermes holds
 * no MOAT_SECRET in that mode). Landing still verifies the stored token only.
 *
 * SHINRAI_MOAT_SECRET: per-deployment signing material. On the B6/Stage-7 path
 * desktop injects HKDF(WDK,"moat-sign-v1") hex here — never on a shared remote
 * Hermes home. Credential AES uses SHINRAI_CRED_ENC_KEY (F11) when set; see
 * cryptoKeys.ts. Unset → moatSecret() returns null and every approve path fails
 * closed (403), but the BE still boots so /health works.
 */
import type { ApprovalActionKind } from "../../../moat/hmac/agentApprovals.types.ts";

interface MoatRuntime {
    signApprovalToken(payload: Record<string, unknown>, secret: string): string;
    verifyApprovalToken(
        token: string,
        secret: string,
    ): { ok: boolean; payload?: Record<string, unknown> };
    APPROVAL_ACTION_KINDS: readonly ApprovalActionKind[];
}

// Computed specifier: tsx/node resolve it at runtime, tsc leaves it unchecked.
const MOAT_RUNTIME_SPECIFIER = "../../../moat/hmac/" + "agentApprovals.ts";
const moat = (await import(MOAT_RUNTIME_SPECIFIER)) as MoatRuntime;

export const signApprovalToken = moat.signApprovalToken;
export const verifyApprovalToken = moat.verifyApprovalToken;
export const APPROVAL_ACTION_KINDS = moat.APPROVAL_ACTION_KINDS;

/** The deployment moat secret, or null (fail-closed) when unset/empty. */
export function moatSecret(): string | null {
    const s = process.env.SHINRAI_MOAT_SECRET;
    if (!s || s.length === 0) return null;
    if (s.length < 32) {
        throw new Error("SHINRAI_MOAT_SECRET must be at least 32 characters");
    }
    return s;
}

/**
 * The VERIFIED body of a signed draft, flattened to string leaves — or null for
 * anything unverifiable.
 *
 * This existed twice before it existed here: `agentRuntime.advisoryBodyOf` (for
 * the advisory checks) and `approvals.displayBodyOf` (for the card), differing
 * only in whether fields were truncated. A third copy was about to be written
 * for the Education routines, and D-003 already priced what duplicated readers
 * of a moat payload cost: the two drifted, and a row whose evidence quote was
 * NOT found rendered clean. One copy, three callers.
 *
 * NEVER an authorization path. Verifying here is a READ: it proves the body
 * being displayed or reasoned about is the body that was SIGNED. Landing still
 * happens solely in `POST /agent/approve`, and Core never re-signs.
 *
 * @param maxFieldLen truncate each value (the card's need); omit for full values.
 */
export function verifiedDraftBody(
    token: string,
    opts: { secret?: string | null; maxFieldLen?: number } = {},
): Record<string, string> | null {
    const secret = opts.secret !== undefined ? opts.secret : moatSecret();
    if (secret === null || secret === undefined) return null;
    const verdict = verifyApprovalToken(token, secret);
    if (!verdict.ok || verdict.payload === undefined) return null;
    const raw = verdict.payload["body"];
    if (typeof raw !== "string") return null;
    try {
        const parsed = JSON.parse(raw) as unknown;
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
        const out: Record<string, string> = {};
        for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
            if (v === undefined || v === null) continue;
            const s = String(v);
            out[k] = opts.maxFieldLen === undefined ? s : s.slice(0, opts.maxFieldLen);
        }
        return out;
    } catch {
        return null;
    }
}

/**
 * Boot self-test: mint+verify a throwaway token round-trip, and prove a
 * wrong-secret verify REJECTS. Throws on any failure — a BE whose verifier is
 * broken must not come up looking healthy. No-op (returns false) when the
 * secret is unset; the caller warns.
 */
export function moatBootSelfTest(): boolean {
    const secret = moatSecret();
    if (secret === null) return false;
    const expiresAt = new Date(Date.now() + 60_000).toISOString();
    const token = signApprovalToken(
        {
            action_kind: APPROVAL_ACTION_KINDS[0],
            tenant_id: "boot-self-test",
            product: "corporate",
            nonce: "boot-self-test",
            expires_at: expiresAt,
        },
        secret,
    );
    const good = verifyApprovalToken(token, secret);
    if (!good.ok) throw new Error("moat boot self-test FAILED: round-trip verify rejected");
    const bad = verifyApprovalToken(token, secret + "x");
    if (bad.ok) throw new Error("moat boot self-test FAILED: wrong-secret verify ACCEPTED");
    return true;
}
