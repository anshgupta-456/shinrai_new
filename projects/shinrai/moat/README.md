# Moat — HMAC approve-then-send primitives

The cryptographic core of SHINRAI's defensibility: **the AI drafts; a human approves;
Core verifies the approval binds this exact payload before anything sends.**

`hmac/` contains:

| File | Role |
|---|---|
| `agentApprovals.ts` | Node signer/verifier — Core BE loads this (verify-only in production) |
| `agentApprovals.types.ts` | the frozen public type surface, incl. the **10-member `ApprovalActionKind` union that never widens** |
| `approvals.py` | Python twin — the agent's mint tools load this file **byte-intact** via `moat_signer.py` |
| `byte_parity_test.mjs` / `save_generator_byte_parity_test.mjs` | cross-language gates proving Node and Python sign identical bytes |

Token: `b64url(canonicalJson(payload)) + "." + b64url(HMAC_SHA256(secret, b64url_payload))`.
Verification recomputes the MAC over the **received** payload string (never a
re-serialization), timing-safe compare, action-kind + strict ISO-8601 expiry checks —
fail-closed on every malformed input.

⚠ **Formatting is load-bearing.** The parity gates slice `canonicalJson` and the scalar
guard out of these files by marker comments and eval them as plain JS — do not reformat,
re-indent, or "clean up" those bodies. Do not widen the action union without an ADR,
both-language changes, and green parity gates.

Docs: [architecture/authentication](../../docs/architecture/authentication.md) ·
[ADR-0004](../../docs/adr/0004-hmac-approve-then-send.md)
