# VENDOR.md — hermes-agent, stripped for SHINRAI
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · vendored 2026-06-10

**Pin:** `nousresearch/hermes-agent` @ `68a997fed4a1747f1e5d8973cc16859c10d849d5` (see `.VENDOR_COMMIT`).

**Latest upstream evaluated (2026-06-13):** 
- b4065af (gateway): soft-release evicted agent LLM client pools on RSS/memory pressure so sockets/buffers are freed promptly without tearing down sandboxes/browsers/bg processes. Relevant for long-lived gateway instances with frequent /new or handover churn — we can monitor our own runtime memory similarly.
- 04a58a0 (gateway): bust agent cache on auxiliary/compression config edits so new models take effect.
- Desktop perf, incremental markdown, workspace reordering, profile backfills.
No changes requiring re-vendor in the areas we kept (api_server seam, tool discovery, etc.). The full deletion+overlay list in this file would have to be re-applied on any rebase. Email/MIME inspiration (multipart text/html vs text/plain preference, threaded rendering) was taken from patterns that existed in the (now-deleted for on-prem) upstream messaging platforms before the strip.

SHINRAI continues to use the vendored runtime + our additive overlays (moat mint tools, read tools, persona mesh, etc.). Useful upstream fixes are tracked here for future consideration without pulling cloud surfaces.
Upstream license: MIT. SHINRAI code lives ONLY in `../shinrai/` — never patch core here where a
seam exists. Every deviation from upstream is listed below; keep this ledger exact when rebasing.

## Why this exists
The SHINRAI on-prem invariant: **no cloud path may even exist in the shipped artifact** — not
disabled, not key-gated: absent. Plus the moat doctrine: hermes hooks are fail-open, so no SHINRAI
security property may depend on hermes internals.

## DELETED (directories/files removed outright — import-graph verified)
- **Cloud model providers**: `plugins/model-providers/*` except `custom/` (27 dirs: anthropic, gemini,
  bedrock, openrouter, xai, … — registry-discovered, zero static imports).
- **Messaging platforms**: `gateway/platforms/*` except `api_server.py`, `base.py`, `helpers.py`,
  `_http_client_limits.py`, `__init__.py` (telegram/slack/matrix/whatsapp/wecom/… ~20 adapters).
- **Plugin backends**: `plugins/{browser,context_engine,dashboard_auth,disk-cleanup,google_meet,
  hermes-achievements,image_gen,kanban,memory,observability,platforms,security-guidance,spotify,
  teams_pipeline,video_gen}`; `plugins/web/*` except `searxng/` (the sole on-prem web backend).
- **Surfaces**: `apps/`, `web/`, `website/`, `infographic/`, `ui-tui/`, `tui_gateway/`,
  `acp_adapter/`, `acp_registry/`, `docs/`, `assets/`, `packaging/`, `nix/`, `scripts/`,
  `tests/` (SHINRAI gates live in the project, not the vendor), `.github/`, `plans/`,
  `datagen-config-examples/`, `docker/` + Dockerfiles + compose files.
- **Tools (cloud/dual-use)**: `computer_use_tool.py` + `computer_use/`, `code_execution_tool.py`,
  browser cluster (`browser_{cdp_tool,dialog_tool,supervisor,camofox,camofox_state}.py`,
  `agent/browser_{registry,provider}.py`), `mcp_oauth.py`, `mcp_oauth_manager.py`,
  `x_search_tool.py`, `mixture_of_agents_tool.py`, `openrouter_client.py`, `fal_common.py`,
  `image_generation_tool.py`.
- **Modules**: `mini_swe_runner.py`, `batch_runner.py`, `toolset_distributions.py` (datagen engine).
- **Catalogs**: `optional-skills/`, `optional-mcps/`, bundled `skills/*` (SHINRAI seeds its own
  JA/EN skills).

## STUBBED (file replaced by a no-op that registers NOTHING — capability ceases to exist)
- `tools/terminal_tool.py` — shell/terminal removed; preserves the import surface
  (run_agent/tool_executor/file_tools/thread_context/delegate_tool); `check_terminal_requirements()
  = False` also disables all file tools (their check_fn delegates here). Env creation raises.
- `tools/browser_tool.py` — browser removed; `cleanup_browser`/diagnostics inert.
- `tools/tts_tool.py` — TTS removed (every upstream backend is cloud; the Edge default even
  pip-installed itself silently at first use). SHINRAI voice = faster-whisper ASR + the 26B.
- `tools/managed_tool_gateway.py` — the Nous cloud tool-relay removed; every resolver answers
  unavailable (fixes tts/transcription/modal/setup/nous_subscription importers in one seam).

## SURGICAL EDITS (minimal in-place patches, fail-closed)
1. `hermes_cli/runtime_provider.py` — **the OpenRouter silent fallback is removed**: an
   unresolved endpoint now raises (was: defaulted to `https://openrouter.ai/api/v1`); an
   `openrouter.ai` host is refused outright.
2. `agent/models_dev.py` — the unauthenticated `models.dev` network fetch removed (metadata comes
   from config.yaml `model.context_length` + the local endpoint).
3. `tools/lazy_deps.py` — **runtime pip-install removed**: a missing optional dep now raises
   `FeatureUnavailable` instead of silently installing from PyPI (zero-egress + supply-chain).
4. `tools/web_tools.py` — cloud web-provider re-exports replaced with inert fallbacks;
   `_get_backend()` returns `searxng` only; availability/env tables searxng-only.
5. `agent/web_search_registry.py` — `_LEGACY_PREFERENCE = ("searxng",)`.
6. `model_tools.py` — ACP edit-approval guard collapses to a no-op via ImportError guard
   (acp_adapter deleted; fail-closed branch for write_file/patch retained when present).
7. `tools/mcp_tool.py` — OAuth 401-recovery falls through to the generic error path via
   ImportError guard (mcp_oauth deleted; no token auto-refresh).
8. `hermes_cli/web_server.py` — `_DASHBOARD_EMBEDDED_CHAT_ENABLED = False` (tui_gateway deleted;
   the documented seam gating /api/pty, /api/ws, /api/pub).
9. `hermes_cli/tools_config.py` — `IMAGEGEN_BACKENDS = {}` (FAL catalog removed).
9b. `hermes_cli/tools_config.py` — `_pip_install` neutered (adversarial-verify finding): the
    second runtime installer (post-setup hooks for kittentts/piper/ddgs/langfuse fetched from
    PyPI + a hardcoded github.com wheel URL) now returns a failed CompletedProcess and performs
    NO network install — symmetric with the `lazy_deps.ensure` zero-egress edit. Operator
    provisioning of those optional providers degrades to a "bake at build time" message. The
    original body is kept as `_pip_install_DISABLED_upstream` (unreferenced) for rebase diffing.
10. (P4·5) **SHINRAI overlay hooks — three ADDITIVE try-import seams**, all collapsing to
    vanilla hermes when the overlay package is absent from PYTHONPATH (fail-closed: the
    mint-only write tools simply don't exist):
    - `model_tools.py` — after `discover_builtin_tools()`: `import shinrai.tools` (registers
      the 10 mint-only write tools; their ONLY effect is an HMAC approval draft).
    - `toolsets.py` — after the `TOOLSETS` literal: `TOOLSETS.update(SHINRAI_TOOLSETS)`
      (surfaces shinrai_inbox/calendar/meetings/files/brain/grading/exams + shinrai_god).
    - `agent/tool_guardrails.py` — after `MUTATING_TOOL_NAMES`: union with
      `SHINRAI_MINT_TOOL_NAMES` (ADVISORY loop hygiene only — the moat gate is Core's
      verified `POST /agent/approve`, never this set).
11. (P4·5) `gateway/platforms/api_server.py` — `POST /v1/runs` additionally binds the
    BE-supplied `user_id` body field into the session contextvars (`HERMES_SESSION_USER_ID`)
    so mint tools read the TENANT from the key-gated run context, never from model input;
    and the `tool.completed` callback additionally pushes one `tool.result` frame when an
    allowlisted SHINRAI mint tool returns an approval draft (additive; `tool.completed`
    itself unchanged).
11b. (P9·4) **SHINRAI READ overlay hooks — two ADDITIVE try-import seams** (same fail-closed
    shape as #10; absent overlay → vanilla):
    - `model_tools.py` — after the shinrai.tools seam: `import shinrai_read.tools` (registers
      the 5 READ-class tools: email_list/email_search/email_read/calendar_list/calendar_propose;
      data arrives ONLY via the Core BE's service-key-gated /internal/read channel,
      UNTRUSTED-fenced + threat-prescanned; no write surface).
    - `toolsets.py` — after the SHINRAI_TOOLSETS merge: `TOOLSETS.update(SHINRAI_READ_TOOLSETS)`
      (surfaces shinrai_inbox_read / shinrai_calendar_read — names DISTINCT from the mint
      toolsets so update() never overwrites them and constrained runs can carry reads sans writes).
11c. (P9·4 live incident) `tools/registry.py` `_module_registers_tools` — skips `._*` AppleDouble
    artifacts and treats UnicodeDecodeError/ValueError like OSError (return False). A Mac tar
    sync sprayed 32k `._*.py` resource-fork files over the WS tree and discovery died on the
    first one, failing EVERY turn. Deploy hygiene fix is separate (COPYFILE_DISABLE=1); this
    makes discovery robust regardless.
11d. (hard-web-gate) `gateway/platforms/api_server.py` — `_run_sync`, ONE ADDITIVE try-import seam
    right after `set_session_vars(...)`: `from shinrai.runtime_hooks import
    configure_session_from_run_body; configure_session_from_run_body(body)`. Binds the BE-supplied
    `web_enabled` body field (key-gated; model never controls it) into an OVERLAY ContextVar set
    EVERY run (no cross-run leak on reused worker threads). `web_research` checks `web_disabled()`
    fail-closed → a prompt-injected "call web_research" from untrusted content reaches NO network.
    A SEPARATE overlay ContextVar (not hermes `_VAR_MAP`) keeps it fully additive. Same fail-closed
    shape as #10/#11: ImportError or ANY throw → vanilla (web enabled, identical to upstream).
    Absent body field → enabled (backward-compatible for cron/kaizen/extraction runs).
11e. (2026-07-02 memory incident) `gateway/platforms/api_server.py` — `POST /v1/runs` session
    RESUME: when the caller supplies a `session_id` that already exists in SessionDB and sends
    no explicit `conversation_history`/`previous_response_id`, hydrate the persisted transcript
    via `_conversation_history_for_session` (the exact loader `/v1/chat/completions` already
    uses). Upstream runs always started with history=0 — hermes PERSISTED every turn but never
    REPLAYED it on the runs API, so Core-BE chat turns (stable per-(tenant,chat) session ids)
    had no in-context memory; the model either denied knowing or confabulated. Explicit
    history/previous_response_id still take precedence; `_flush_messages_to_session_db`'s
    `start_idx = len(conversation_history)` guarantees hydrated rows are never re-persisted.
    Empty `conversation_history: []` (key present) also suppresses hydrate (local-first turn 1).
11f. (2026-08-04 local-first / P3 SessionDB write-suppress) `api_server._create_agent` gains
    `attach_session_db` (default True). `_handle_runs` passes `attach_session_db=False` whenever
    the request body includes `conversation_history` (including `[]`). Agent gets `session_db=None`
    → no `create_session` / `append_message` for that turn. Appliance path unchanged (no history
    key → SessionDB hydrate+persist as before). Core local-first always sends the key.
11h. (2026-08-04 local-first / P3 SessionDB ephemeral) After a history-supplied `/v1/runs` turn,
    `_purge_after_stateless_run` best-effort `delete_session(session_id)`. When
    `SHINRAI_SESSIONDB_EPHEMERAL=1` (mk-home writes this under `SHINRAI_LOCAL_FIRST=1`) and no
    other runs are active, close SessionDB and unlink `$HERMES_HOME/state.db` (+ WAL/SHM).
    Multi-turn recall then depends only on Core-supplied `conversation_history` (catalog SoR).
    2026-11-08 (runtimes on the shared GPU server, Core `SHINRAI_RUNTIME_STATELESS=1`): the same idle
    ephemeral purge also unlinks the regular files in `$HERMES_HOME/sessions/` — `request_dump_*.json`
    holds a whole failed request — never through a symlinked dir
    (`shinrai/tests/test_stateless_purge.py`). mk-home writes the flag when `SHINRAI_SESSIONDB_EPHEMERAL=1`.
11g. (2026-08-04 B6 ActionIntent wedge) Mint tools may emit unsigned `__shinrai_action_intent__`
    when `SHINRAI_MOAT_UNSIGNED_INTENT=1` (`shinrai/tools/_mint.py` — no `MOAT_SECRET` read).
    `api_server` tool.result pushes `action_intent` (parallel to `approval_draft`). Core first-signs
    with `SHINRAI_MOAT_SECRET` (`BE/src/lib/actionIntent.ts`), persists, FE still sees
    `approval_draft`. Landing verify unchanged (never re-sign). Appliance default: flag off →
    Hermes still signs with home `MOAT_SECRET`.
12. `pyproject.toml` — cloud extras removed (anthropic/exa/firecrawl/parallel-web/fal/edge-tts/
    bedrock/azure-identity/acp/computer-use/messaging-SDKs/…); `messaging` extra = aiohttp only
    (api_server's HTTP server); `hermes-acp` script dropped; py-modules/packages.find pruned.
    `MANIFEST.in` grafts for optional catalogs dropped.
13. (2026-08-23 E2.3 schema diet) `tools/tool_search.py::_core_tool_names()` — ADDITIVE: unions
    `shinrai.mint_toolsets.SHINRAI_NEVER_DEFER` + `shinrai_read.toolsets.SHINRAI_READ_NEVER_DEFER` into
    the never-deferred set alongside `toolsets._HERMES_CORE_TOOLS`. Both imports are independent and
    defensive → absent overlay = vanilla hermes, unchanged. WHY: progressive disclosure is live in
    `auto` mode on every home (`model_tools.get_tool_definitions` → `assemble_tool_defs`), and every
    generic platform tool a SHINRAI home enables (clarify/delegate_task/memory/todo/session_search/
    skills_*/web_search) is ALREADY in `_HERMES_CORE_TOOLS` — so the deferrable set in a SHINRAI home
    was exactly the 20 SHINRAI tools. Crossing the threshold would have hidden `exam_publish` /
    `grading_commit` behind `tool_search`→`tool_describe`→`tool_call`, lengthening the mint path on
    the model whose tool-call variance E2.3 exists to reduce, and adding a schema-transcription step
    — the same class of defect as E-R01 (an exam landing with no title and zero questions). The union
    never weakens hermes's own pin. Guarded by `shinrai/tests/test_tool_search_diet.py` (29 tests,
    mutation-proven: dropping the pin fails 14) and by `ops/ws-tool-audit.py --schemas`, which
    reports the per-product schema budget and FAILS if any SHINRAI tool is classified deferrable.
    NOTE: the bridge itself is moat-SAFE — `agent/tool_executor.py` unwraps `tool_call` to the
    underlying name BEFORE the `tool.completed` callback, so `api_server`'s
    `tool_name in _SHINRAI_MINT_TOOL_NAMES` gate still matches and the `approval_draft` frame is
    still pushed. The pin is about tool-call RELIABILITY, not about a broken moat.
14. (2026-08-25 E2.5) `agent/context_compressor.py::_prune_old_tool_results` — ADDITIVE: before
    summarising a tool result or truncating tool-call arguments, asks
    `shinrai.compression_pins.is_protected_message`. Mint JSON (`__shinrai_approval_draft__`,
    `grading_commit` / `exam_publish`) and TRUST bbox citations stay verbatim. ImportError or
    any throw → vanilla prune. WHY: a 90-turn grading marathon would otherwise compress the
    only bytes that make the teacher's seal honest.

## KEPT deliberately (inert without profiles/SDKs/keys — documented decision)
- `agent/anthropic_adapter.py`, `agent/bedrock_adapter.py`, `agent/gemini_*`, `agent/azure_identity_adapter.py`:
  module-level-imported by `agent/account_usage.py` (gateway chain) or lazily by the loop. With the
  provider profiles deleted, the SDKs not installed, lazy-install dead, and the registry resolving
  ONLY `custom`, no execution path can construct a cloud client. Excising them is a high-churn core
  refactor that would cost upstream-rebase ability for zero additional safety.
- `tools/xai_http.py` (~100 lines, stdlib-only, no network at import) — imported by
  transcription_tools; inert without credentials.
- `tools/transcription_tools.py` — local faster-whisper path is the only viable backend
  (cloud paths require keys + SDKs that don't exist; lazy-install is dead).
- `hermes_cli/auth.py` PROVIDER_REGISTRY constants — resolution short-circuits `custom` before
  consulting it; auto-extension from profiles yields nothing (only `custom`, which is skip-listed).

## DEVIATION NOTE — api_server "trim"
The vendor plan said "trim api_server to /v1/runs + SSE". Upstream `gateway/platforms/api_server.py`
(4,316 lines) already: binds `127.0.0.1` by default, REFUSES startup without `API_SERVER_KEY`
(even on loopback), Bearer-gates every route, caps bodies at 10MB, and fail-closes CORS. The
extra surfaces (/v1/chat/completions, /v1/responses, /api/sessions, /api/jobs) are key-gated
loopback HTTP over data the runtime already holds — Core is the only key-holder. Physically
forking the file would cost upstream-rebase ability for zero additional isolation, so the trim
is operational (loopback + key + Core-only client) rather than a source fork. Revisit at P8 if
the hardening pass wants the routes compiled out.

## VERIFICATION GATES (re-run after any vendor change)
```bash
cd projects/shinrai/agents/hermes && export HERMES_HOME=$(mktemp -d)
.venv/bin/python -c "import run_agent, model_tools, toolsets, cli, mcp_serve, utils, \
  gateway.run, gateway.platforms.api_server, cron.scheduler, cron.jobs, hermes_cli.main"
.venv/bin/python -c "import providers; assert sorted(p.name for p in providers.list_providers())==['custom']"
.venv/bin/python -c "import model_tools; ns={t['function']['name'] for t in model_tools.get_tool_definitions()}; \
  assert not ns & {'terminal','execute_code','computer_use','text_to_speech','x_search','image_generate','moa'}; \
  assert not any(n.startswith('browser_') for n in ns)"
.venv/bin/python -m compileall -q agent tools gateway cron providers hermes_cli plugins run_agent.py cli.py model_tools.py toolsets.py
```
