---
title: Authentication & the Moat
tags:
  - auth
  - moat
  - security
  - hmac
---

# Authentication & the Moat

SHINRAI has two distinct trust boundaries, and it is important not to conflate them:

1. **Authentication / tenancy** — *who is calling, and which namespace are they in?*
   (JWT + `(tenant, product)` gating.)
2. **The moat** — *nothing outward-facing executes without a verified human approval.*
   (HMAC approve-then-send.)

The moat is the **defensible core** of the product. It is why an enterprise can let the
AI touch email and calendars at all.

## Authentication (JWT + namespace)

```mermaid
graph LR
    U([User]) -->|email/password| FE[Frontend :3137]
    FE -->|/auth/login → HS256 JWT| BE[Core BE :3001]
    FE -->|Bearer JWT + x-shinrai-product| BE
    BE -->|verify signature| BE
    BE -->|product.ts currentProduct → 403 if unlicensed| NS["namespace (tenant, product)"]
```

- **Scheme:** Supabase-style **HS256 JWT** signed with the shared `SUPABASE_JWT_SECRET`.
  The frontend stores the session in `sessionStorage` (`shinrai.session`) and decodes only
  `exp`/`prd` client-side (unverified — the **backend verifies the signature**). See
  [Frontend](frontend.md).
- **Every request** carries `Authorization: Bearer <jwt>` and an `x-shinrai-product` header
  (`coreClient.ts`). On any `401` the frontend fail-closes globally (an `authBlocked` latch
  suppresses further agent calls until re-login).
- **Product gating:** `BE/src/lib/product.ts::currentProduct()` enforces
  `SHINRAI_ALLOWED_PRODUCTS`; a request for an unlicensed product gets **403**. Switching
  product re-mints a product-scoped token (`/auth/switch-product`).
- **Dev login:** `/api/dev-login` mints a JWT for allow-listed demo tenants
  (`tenant-corp-0001`, `tenant-edu-0001`, `tenant-factory-0001`), gated by
  `SHINRAI_ALLOW_DEV_LOGIN=1`. Never enable in production.

!!! info "The namespace is the tenancy unit"
    Every DB row and every GBrain file is PK-bound to `(tenant, product)`. A corporate
    request arriving with `x-shinrai-product: education` **dies twice**: 403 at
    `product.ts`, then 503 at `runtimeFor()` (no runtime configured). See
    [ADR-0005](../adr/0005-edu-corp-namespace-separation.md).

## The moat — HMAC approve-then-send

The invariant: **the AI drafts; a human approves; the backend cryptographically verifies
the approval binds *this exact* payload before executing.** The agent process has **no
outward I/O surface at all** — no SMTP/IMAP/CalDAV/HTTP-write sink ships in the package,
and a mutation-proof AST gate greps for I/O sinks. The side effect *cannot* happen in the
agent; it can only happen in Core BE's verified approve route.

```mermaid
sequenceDiagram
    participant A as Agent runtime
    participant BE as Core BE :3001
    participant M as moat/hmac/approvals.py
    participant EXT as External (SMTP/CalDAV/…)

    A->>A: write tool → _mint.mint_draft (never acts)
    A->>M: sign_approval_token(action_kind, payload, MOAT_SECRET)
    M-->>A: HMAC token (+ self-verify) · 15-min expiry
    A-->>BE: tool.result SSE frame { approval_draft, token }
    BE->>BE: persist token BYTE-INTACT, show draft to user
    Note over BE: user reviews the draft + its citations
    BE->>M: POST /agent/approve → verify_approval_token(token, SHINRAI_MOAT_SECRET)
    M-->>BE: OK iff token binds THIS payload & not expired
    BE->>EXT: execute (send / write) — only now
```

### The frozen action union

There are exactly **10 approvable action kinds** — `APPROVAL_ACTION_KINDS` in
`moat/hmac/approvals.py`, mirrored by `SHINRAI_MINT_TOOL_NAMES` on the agent side:

| Domain | Actions |
|---|---|
| Email | `email_send_reply_draft`, `email_send_new_draft` |
| Calendar | `calendar_create_event`, `calendar_update_event` |
| Tasks | `task_create`, `task_update` |
| Meetings | `meeting_minutes_writeback` |
| Files | `vault_put` |
| Education | `grading_commit`, `exam_publish` |

!!! danger "The union never widens without both sides + the parity gate"
    Adding an action requires editing `moat/hmac/approvals.py` **and**
    `shinrai/tools/` (a new `register_mint_tool`), keeping both in lockstep. The agent's
    `moat_signer.py` loads the **byte-intact** `moat/hmac/approvals.py` (not a copy), and a
    Node ⇄ Python **byte-parity test** (`moat/hmac/byte_parity_test.mjs`) proves the two
    implementations sign identical bytes. Core **verifies, never re-signs**.

### Why HMAC (not just a DB flag)

- `MOAT_SECRET` (agent) must equal `SHINRAI_MOAT_SECRET` (Core). The token is a MAC over
  the *canonical payload*, so a tampered draft fails verification.
- The 15-minute expiry bounds replay.
- Because signing and verifying are byte-identical across the Node BE and Python agent,
  there is no "the two services disagreed about what was approved" gap.

See [ADR-0004](../adr/0004-hmac-approve-then-send.md) for the decision rationale.

## Per-site secrets

Each client site mints **fresh** `SHINRAI_MOAT_SECRET` + `SUPABASE_JWT_SECRET` — never
reused across sites. The compose file fails closed at parse time if these are unset
(`${SUPABASE_JWT_SECRET:?…}`, `${SHINRAI_MOAT_SECRET:?…}`). See
[Deployment → Configuration](../deployment/configuration.md).

## The read channel

Agent reads of third-party content go through Core's service-key-gated `/internal/read`
channel (`SHINRAI_RUNTIME_SERVICE_KEY`), and the returned content is wrapped in
`<<<UNTRUSTED…>>>` fences and threat-scanned before the model ever sees it — so
prompt-injection in an email body cannot escalate into an action. See
[Agent Runtime → the read channel](agents.md#the-read-channel-untrusted-by-default).

## Failure modes & debugging

- Missing `SUPABASE_JWT_SECRET` → BE/FE fail closed (compose won't start).
- Missing/short `SHINRAI_RUNTIME_SERVICE_KEY` → `/internal/read` fail-closed 503.
- Missing `MOAT_SECRET` on the agent → mint tools error at mint time.
- `MOAT_SECRET` ≠ `SHINRAI_MOAT_SECRET` → every approval fails verification at
  `/agent/approve` (nothing lands). Check both env values match.
- Expired token (>15 min) → `/agent/approve` rejects; the user must re-request the draft.

## Related

- [Agent Runtime](agents.md) — the mint side of the moat.
- [Backend](backend.md) — the approve/verify side and JWT verification.
- [ADR-0004: HMAC approve-then-send](../adr/0004-hmac-approve-then-send.md)
- [ADR-0005: Edu ⊥ Corp namespace separation](../adr/0005-edu-corp-namespace-separation.md)
- [Deployment → Configuration](../deployment/configuration.md) · [Glossary](../glossary.md)
