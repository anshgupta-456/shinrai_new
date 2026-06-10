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
 * The Core VERIFIES tokens the agent minted and NEVER re-signs (sacred
 * invariant #1). signApprovalToken is exposed ONLY for the boot self-test +
 * test harnesses, never for landing.
 *
 * SHINRAI_MOAT_SECRET: per-deployment, same value as the runtime homes'
 * MOAT_SECRET. Unset → moatSecret() returns null and every approve path
 * fails closed (403), but the BE still boots so /health works.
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
