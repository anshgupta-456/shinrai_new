# Adversarial verification — P4·4 (hermes vendor + BE seam)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · 2026-06-10
> 4 adversary fleets (cloud-egress · BE separation · BE fail-closed · moat/events regression),
> each finding independently adjudicated (re-reproduced or refuted). 19 claimed → **4 confirmed real, 15 refuted.**

## Confirmed + FIXED
1. **session_id collision (medium, separation invariant).** `${tenant}--${chatId}` is ambiguous:
   (t="a--b",c="c") and (t="a",c="b--c") collide. Within a product all tenants share one hermes
   process, so session_id is the SOLE in-hermes tenant wall — a `--`-bearing subject (on-prem JP
   SSO NameID/email/slug) could let one tenant resume another's conversation/memory. Not reachable
   under stock Supabase UUIDs (single hyphens), but a latent separation defect.
   **FIX:** `sessionKey()` = length-prefixed SHA-256 (injective in (tenant,chatId); also strips
   CR/LF/NUL). Doc comment corrected: one hermes per PRODUCT, session_id is the tenant key.
   Regression: turn.smoke "sessionKey is injective".

2. **Unbounded SSE read buffer (medium, fail-closed/resource).** A buggy/compromised loopback
   runtime streaming bytes without a newline grows `buf` until the 10-min turn timeout → can OOM
   the Core BE (holds both products' sessions). The runtime is an untrusted protocol peer.
   **FIX:** `MAX_SSE_LINE_BYTES = 2MB` guard in the read loop → terminate run_error{runtime_protocol}
   + stop the run. Regression: turn.smoke "oversized un-newlined SSE line".

3. **`tools_config._pip_install` not neutered (low, residual cloud egress).** A SECOND runtime
   installer (post-setup hooks: kittentts/piper/ddgs/langfuse from PyPI + a github.com wheel URL)
   survived the strip — operator-provisioning path, NOT the /v1/runs turn path.
   **FIX:** neutered to a failed CompletedProcess (no network); documented in VENDOR.md #9b.

4. **Protocol violations mislabeled + spurious /stop (low, correctness).** A numeric run_id was
   assigned before validation → fired a /stop on a bogus id; an `onAssistantFinal` store throw
   relabeled a SUCCESSFUL turn as run_error.
   **FIX:** validate run_id before assigning runId (ProtocolError → code runtime_protocol);
   terminate run_finished BEFORE onAssistantFinal and isolate the callback in try/catch.
   Regression: turn.smoke "malformed run_id → runtime_protocol, NO spurious /stop".

## Refuted (15) — confirmed CORRECT by adjudication
- provider registry == ['custom']; no deleted provider rediscoverable; lazy_deps pip-install dead on every path.
- anthropic/bedrock/gemini/azure adapters genuinely inert (SDKs absent + lazy-install dead + profiles deleted).
- /v1/runs body cannot inject provider/base_url; OpenRouter + models.dev egress removed (raises).
- product derived ONLY from X-Shinrai-Product header; duplicate-header rejected; default-DENY.
- runtimeFor fail-closed 503; corporate cannot resolve education URL.
- 404-as-separation runs BEFORE any runtime traffic (no TOCTOU); loadPersona key guard blocks traversal.
- onAssistantFinal persists to the correct ns handle; DB plane structurally ns-locked (separation.smoke).
- JWT fail-closed, HS256-pinned (no alg-confusion).
- terminal-frame-exactly-once on EVERY failure mode; no double-terminal; timeout aborts the run; disconnect stops it.
- adapter emits NO approval_draft/token/sign; routes 100% through the validating emitter; all 8 frame types valid.
- NO-TIERS honored (no model-routing); moat byte-parity 20/20; frozen 10-member union intact; P4·4 touched only the adapter.

## Gate re-run after fixes
moat byte-parity 20/20 + save-gen 6/6 · BE tsc clean · store + separation + turn(10/10) smokes green ·
hermes import gates green · live e2e EN+JA against the 26B.
