---
title: "ADR-0004: HMAC approve-then-send (the moat)"
tags:
  - adr
  - moat
  - security
  - hmac
---

# ADR-0004: HMAC approve-then-send (the moat)

- **Status:** Accepted (implemented in `moat/hmac/` + `BE/src/routes/approvals.ts` + `agents/shinrai/tools/_mint.py`; plan `docs/MOAT-IN-LOOP-PLAN.md`)
- **Date:** 2026-06 (sacred invariant since the rebuild)
- **Deciders:** Founder

## Context

SHINRAI's agent touches email, calendars, grading records, and quotes for conservative
Japanese enterprises. One hallucinated `send` is an unrecoverable trust failure. "The
model asks nicely before acting" is not a guarantee — prompt injection, tool-call bugs,
or a compromised loop could all bypass a politeness convention. The guarantee has to be
**physical and cryptographic**, and it has to hold across two languages (Node BE,
Python agent).

## Decision

**The agent can only mint; Core can only verify and execute.**

- Agent write tools are **mint-only**: `_mint.mint_draft` builds a canonical payload and
  signs it with `HMAC_SHA256(MOAT_SECRET, b64url(canonicalJson(payload)))`, producing a
  token with a 15-minute expiry. The agent package ships **no SMTP/IMAP/CalDAV/HTTP-write
  surface at all**, enforced by an AST gate — the side effect *cannot* occur there.
- Core BE persists the token **byte-intact**, shows the draft to a human, and lands it
  only in `POST /agent/approve`: one-shot CAS (`pending→approving`) → verify the
  **stored** token (recomputing HMAC over the received b64url string, never a
  re-serialization; timing-safe compare) → namespace cross-check →
  `dispatchAction` — the **sole side-effect site**, running with Core-held credentials.
- The action union is **frozen at 10 kinds** and never widens casually
  (invariant #2). Node and Python implementations are proven byte-identical by parity
  gates (`byte_parity_test.mjs`); canonical JSON formatting is load-bearing.
- Core **verifies, never re-signs** (invariant #1). Hermes-native approval semantics
  (once/session/always) are explicitly denied.

## Consequences

- A tampered or replayed draft fails verification; an approval is provably an approval
  of *this exact payload*.
- Prompt injection can at worst mint a draft a human will see — it cannot send.
- Indeterminate executor failures leave the draft in `approving` for an operator —
  fail-closed rather than retry-into-double-send.
- Cost: every new outward capability is an ADR-level change (both languages + parity
  gates + Core executor), by design.

## Alternatives considered

- **DB-flag approvals** (a `status` column, no crypto) — rejected: any code path that
  can flip the flag can send; no payload binding.
- **Letting the agent hold credentials with a confirmation prompt** — rejected: the
  guarantee must not depend on the model's behavior.
- **Widening hermes' built-in approval modes** — rejected; "always allow" semantics are
  exactly the hole the moat exists to close.

## Related

- [Authentication & the Moat](../architecture/authentication.md)
- [Agent Runtime](../architecture/agents.md) — the mint side
- [Backend](../architecture/backend.md) — the verify/execute side
