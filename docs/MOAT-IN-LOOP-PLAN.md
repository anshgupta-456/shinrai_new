# MOAT-IN-LOOP-PLAN.md — P4·5 build plan (the moat inside the agent loop)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · 2026-06-10
> Source: 3-architect judged design (design-p4s5 workflow) — investigated against the LIVE vendored code.
> THE #1 security-critical step. Build exactly to this; mutation-prove before declaring done.

## The architecture (CHOSEN — preserves sacred invariant #1)
**MINT-IN-AGENT → additive data-only `tool.result` SSE frame → Core persists draft → landing SOLELY via
Core `POST /agent/approve` with an atomic one-shot CAS.** The genius DRAFTS, so the genius MINTS (the
HMAC token); Core VERIFIES byte-intact and NEVER re-signs. The actual side effect physically cannot occur
in the agent process (the artifact ships no smtp/imap/caldav/http-write/terminal tool — HERMES-VENDOR strip).

**Rejected alternatives** (don't revisit without cause):
- **Core-mints** (agent emits unsigned intent, Core signs): rejected — collapses the two-party trust
  structure and would require a founder-gated rewrite of sacred invariant #1 ("never re-signs" →
  "never re-signs AT LANDING"). The HMAC must attest *what the AI drafted*. Escalation path ONLY if the
  founder later prioritizes minimizing agent trust over byte-intact genius-minting.
- **Ride `approval.request`/`_await_gateway_decision`**: verified infeasible — it's private to the
  command-guard surfaces, fires a FAIL-OPEN hook, and blocks the agent thread up to 300s. The moat must
  not sit adjacent to fail-open hooks.
- **Copy `approvals.py` into the agent**: violates invariant #1 — the byte-parity `.mjs` gates slice the
  SHIPPED `moat/hmac/approvals.py` bytes; a fork drifts outside the gate. Use a path-bound importlib shim.
- **Overload `tool.completed` / make `MUTATING_TOOL_NAMES` the gate**: `tool.completed` drops the result;
  `MUTATING_TOOL_NAMES` is advisory (`hard_stop_enabled` default False) — hygiene, NOT the gate.

## Verified seams (live code @68a997f)
- `tool.completed` SSE carries ONLY `{event,run_id,timestamp,tool,duration,error}` — the result string is
  dropped at `api_server.py:3595-3613` (`_make_run_event_callback._callback`), though `kwargs['result']`
  IS already delivered there (from `tool_executor.py:687-693` / `:1318-1324`). One conditional push adds
  the new frame — zero new callback wiring.
- The `/v1/responses` path already forwards `result` (`api_server.py:2934-2941`) — the pattern exists.
- `MUTATING_TOOL_NAMES` = a frozenset literal at `agent/tool_guardrails.py:41`, no overlay hook; the sole
  instantiation is `agent_init.py:~1092` (`hard_stop_enabled` default False).
- Moat signer: `projects/shinrai/moat/hmac/approvals.py::sign_approval_token(payload, secret)` → token.
  Payload needs `action_kind` ∈ frozen 10 + `expires_at` (STRICT-ISO UTC string, integer epoch-ms is
  REJECTED at `approvals.py:265`) + ALL leaves string/bool (numbers/null rejected by the string-scalar guard).

## Build steps (ordered; each ends green + committed + pushed)
1. **`agents/shinrai/moat_signer.py`** — ~8-line PATH-BOUND importlib shim: resolve
   `Path(__file__).resolve().parents[2]/'moat'/'hmac'/'approvals.py'` (relative to `__file__`, NOT cwd —
   `run-api-server.sh` runs from the hermes dir), `spec_from_file_location`+`exec_module`, cache, re-export
   `sign_approval_token`/`verify_approval_token`/`APPROVAL_ACTION_KINDS`. NOT sys.path (no `__init__.py`),
   NOT a copy. Read `MOAT_SECRET` from `os.environ` in the HANDLERS, never in the shim.
2. **`agents/runtime/mk-home.sh`** — add `MOAT_SECRET` (6th arg) to the runtime `.env`. PER-DEPLOYMENT
   secret (both products' runtimes mint; the one Core verifier checks). The SAME value reaches the Core BE
   verifier env (`SHINRAI_MOAT_SECRET`). NEVER in git. Add a BE boot self-test (mint+verify round-trip,
   fail-closed). **Add a doctor check that `MOAT_SECRET` is absent from no HERMES_HOME beyond the runtime.**
3. **`agents/shinrai/tools/*.py`** — one mint-only module per frozen `action_kind`, each a TOP-LEVEL
   `registry.register(name, toolset='shinrai_*', schema, handler)`. Handler `(args, **kwargs)→JSON str`:
   build payload (string-only leaves, structured bodies `json.dumps`'d into one scalar; `tenant_id` from the
   run SESSION CONTEXTVAR, **never** model input; `nonce=secrets.token_hex(16)`; `expires_at` strict-ISO
   UTC ~15m Core-owned default), `sign` via the shim, **MINT-THEN-SELF-VERIFY** (assert verify is not None),
   return `tool_result({'__shinrai_approval_draft__':True, draft_id, action_kind, title, summary, token,
   expires_at})`. **NO smtplib/imaplib/caldav/socket import** (CI AST-grep enforces).
4. **`agents/shinrai/toolsets.py`** — declare `shinrai_{inbox,calendar,meetings,files,brain,grading,exams}`
   → `shinrai_god`; wire into hermes `toolsets.py` so `resolve_toolset` surfaces them. Add the SHINRAI
   write-tool names to the mutating set at `agent_init.py:~1092` (tiny contained union; comment that it is
   ADVISORY, NOT the gate).
5. **`agents/hermes/gateway/platforms/api_server.py`** `_callback` `tool.completed` branch — if
   `kwargs['result']` is a str ≤ bound AND `tool_name` ∈ SHINRAI mint allowlist, `json.loads`; if it carries
   `__shinrai_approval_draft__`, push a NEW additive frame `{'event':'tool.result', run_id, timestamp, tool,
   approval_draft:{...}}` via the existing `loop.call_soon_threadsafe(q.put_nowait,…)`. Tolerate parse-fail
   silently. Leave `tool.completed` unchanged.
6. **`BE/src/lib/agentRuntime.ts`** — add `case 'tool.result':` validate `ev.approval_draft`, PERSIST via a
   new ns-gated approvals Handle (tenant,product,draft_id) token BYTE-INTACT status='pending', then
   `emitter.emit({type:'approval_draft',…})` (assertShinraiEvent validates). Extend `HermesEvent` with
   optional `approval_draft`. Keep the `approval.request` DENY. Update the contract docstring.
7. **`BE/src/db/shinraiDb.ts`** — approvals table `{draft_id, tenant_id, product, action_kind, token TEXT,
   status, title, summary, expires_at, created_at, PK(tenant_id,product,draft_id)}`; methods `insertDraft`,
   **`claimDraft` (atomic `UPDATE … SET status='approving' WHERE …AND status='pending'` — the one-shot CAS)**,
   `getDraft`, `resolveDraft`.
8. **`BE/src/routes/approvals.ts`** (new, behind requireAuth) — `POST /agent/approve {draft_id}`: atomic
   `claimDraft` (0 rows→409) → `verifyApprovalToken(token, MOAT_SECRET)` byte-intact (NEVER re-sign;
   null→403+rejected) → cross-check `payload.tenant_id===tenantOf(res)` → dispatch the action_kind executor
   (the SOLE side-effect site; creds Core-only) → status='approved' + `approval_resolved{approved}`. Add
   `POST /agent/reject` + `GET /agent/approvals`. Mount in `app.ts`; confirm verbs in CORS allow-list.
9. **Mutation-proof gate** (wire into the moat `.mjs` gate runner so CI is RED on bypass):
   - POSITIVE: real secret → tool.result carries a token verify accepts → `/agent/approve` 200 → side-effect
     sink fired EXACTLY once → `approval_resolved{approved}`.
   - **Mutant A (wrong secret at mint)**: verify→null→403→sink count 0 → positive assertion FAILS (load-bearing).
   - **Mutant B (signer returns constant/strips sig)**: compare_digest fails→403→no effect.
   - **Mutant C (replay)**: double-approve → 2nd 409, sink count==1; drop `AND status='pending'` → count 2 → RED.
   - **Mutant D (send-path)**: AST-grep no I/O-sink import under `agents/shinrai/tools/`; sink touched ONLY by
     `/agent/approve`.
   - **Mutant E (separation)**: token for tenant A, approve as B / wrong product → 409 + cross-check fail.
   - **Mutants F (expiry/union)**: integer epoch-ms / out-of-union action_kind → verify rejects.
   - **Mutant G (no-re-sign)**: route re-signs before verify → byte drift vs stored token → RED.
10. **chrome-devtools full-stack verify** (once an FE exists / via curl harness now): assistant drafts an
    email → approval card (visually dominant) → Approve → verify+land → `approval_resolved` clears it;
    EN⟂JA, Corp⟂Edu, console clean. Commit + `git push origin main` (both remotes).

## Sacred-invariant risks to hold (from the design)
- **MOAT_SECRET on the agent attack surface**: it lives in the agent process env, so any file/env-read bug
  could exfiltrate it → agent forges a token. Mitigations (keep the two-party structure): the strip ships no
  general read primitive; persona stays read-only until this step wires writes; `tenant_id` bound from the
  session contextvar AND cross-checked at the route. Escalation = Core-mints (founder-gated invariant-1 rewrite).
- `tenant_id` MUST come from the verified session contextvar, NEVER model input; route cross-check is the backstop.
- Frozen 10-member union must NOT widen for new tools (invariant #2) — map new capabilities onto an existing kind.
- The new `tool.result` frame is an additive agent↔Core SSE contract change — validate fail-closed in Core
  (bounded by `MAX_SSE_LINE_BYTES`, allowlist by tool, drop on malformed); update the agentRuntime contract docstring.
