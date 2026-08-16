---
title: Phase 6 Stage 7 — MOAT desktop signer + OAuth brief
description: Executable brief for desktop MOAT mint/approve and RFC 8252 OAuth.
date: 2026-08-03
last_updated: 2026-08-03
---

# Stage 7 — MOAT desktop signer + OAuth

| Field | Value |
|---|---|
| Authority | [desktop-runtime](../architecture/desktop-runtime.md) §15 · §1.4 · §29 |
| Code | `projects/shinrai/desktop/stage7/` |
| Venue | **Laptop/desktop** |
| Gate | Byte-parity 20/20; mint→approve→execute once; replay 409; F11 key split; RFC 8252 loopback+PKCE |
| Evidence | `stage7/results/stage7-gate-win32-2026-08-04.json` (**38/38**) · `stage7-electron-core-win32-2026-08-04.json` (**5/5**) |

## Delivered

- Shipped `moat/hmac/agentApprovals.ts` loaded by the same slice+eval technique as `byte_parity_test.mjs` (no drift copy)
- Desktop mint: `HKDF(WDK,"moat-sign-v1")` → self-verify → store token byte-intact → UI gets `draft_id` only
- CAS approve: pending→approving; VERIFY never re-sign; workspace/product/action_kind cross-check; one-shot execute; replay → 409
- F11 split: `HKDF(WDK,"cred-enc-v1")` encrypts OAuth tokens; moat key cannot open ciphertext
- **KeyBroker → Core env:** `brokerCoreEnvFromWorkspace` injects `MOAT_SECRET` + `CRED_ENC_KEY` + `MOAT_MINT_EXTERNAL` (never raw WDK)
- **Desktop mint handler:** `createDesktopMintHandler(wdk)` signs Hermes ActionIntents; Core refuses first-sign when external
- **Core spawn:** `spawnCoreWithBrokeredEnv` fork stand-in + Electron `utilityProcess` (`gate:electron-core`)
- B11 OAuth: `127.0.0.1:<ephemeral>` loopback + PKCE S256 (no client secret)

## Measured (win32)

| Check | Result |
|---|---|
| Byte-parity | 20/20 |
| Mint → approve once | PASS |
| Replay approve | 409 / NOT_PENDING |
| Moat ≠ cred keys | PASS |
| Loopback + PKCE | PASS |

## Run

```bash
cd projects/shinrai/desktop/stage7
npm install
npm run gate
```

Requires `python3` (or `python`/`py`) on PATH for the parity oracle.
