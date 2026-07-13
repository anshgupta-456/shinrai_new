---
title: Agent Runtime (Hermes)
tags:
  - agents
  - hermes
  - runtime
  - moat
---

# Agent Runtime (Hermes)

The agent runtime is SHINRAI's **soul** — the tool-using assistant loop that turns a
user request into grounded, cited, *draft* actions. It is a **vendored fork of
`nousresearch/hermes-agent`** wrapped by a thin, additive SHINRAI overlay so it runs
**100 % on-prem with zero cloud egress**.

!!! abstract "One sentence"
    The agent never performs an outward action. Write tools **mint an HMAC-signed
    approval draft**; the side effect physically cannot occur in the agent process;
    landing happens only in Core BE's verified `POST /agent/approve`. That is
    [the moat](authentication.md).

## Purpose & responsibilities

- Run the conversation/tool loop against the **on-prem genius model** (OpenAI-compatible).
- Expose a stable Core ↔ runtime seam: `POST /v1/runs` + SSE `/v1/runs/{id}/events`.
- Enforce, by construction, the four SHINRAI invariants: **approve-then-send**,
  **Edu ⊥ Corp separation**, **on-prem only**, **untrusted-data fencing**.
- Provide bilingual (JA/EN) personas, mint-only write tools, read-only tools, and a
  fail-closed web gate.

## Layout

The tree separates the borrowed engine from the SHINRAI overlay:

| Folder | Role |
|---|---|
| `agents/hermes/` | Vendored engine — agent loop, providers, tools, gateway, cron, CLI. Never patched where a seam exists (`hermes/VENDOR.md`). |
| `agents/shinrai/` | The SHINRAI overlay — `soul/SOUL.md`, personas, **mint-only write tools**, moat signer shim, web gate, skills. Loaded via `PYTHONPATH` + hermes try-imports. |
| `agents/shinrai_read/` | Read-only overlay — email/calendar/web read tools, **UNTRUSTED-fenced**. |
| `agents/runtime/` | Per-`(tenant, product)` `HERMES_HOME` templating + boot scripts. |
| `agents/forge/` `kaizen/` `scout/` | Three offline **propose-only** self-improvement loops (not user agents). |

!!! note "Additive overlay, fail-closed"
    Every overlay seam is a `try`-import: if the `shinrai`/`shinrai_read` packages are
    not on `PYTHONPATH`, hermes collapses to vanilla behaviour and the mint allowlist
    becomes an empty frozenset — write tools disappear rather than run unsafely.

## Architecture

```mermaid
graph TB
    subgraph Core["Core BE :3001 (only key-holder)"]
        RUN[POST /v1/runs caller]
        APPROVE[POST /agent/approve]
        READCH[/internal/read channel/]
    end
    subgraph RT["Hermes runtime home (one per tenant×product)"]
        GW["api_server.py<br/>OpenAI-compatible gateway<br/>default :8642 · home port :8801-8805"]
        LOOP[AIAgent conversation loop]
        MINT["mint-only write tools<br/>_mint.py → HMAC draft"]
        READ["shinrai_read → UNTRUSTED fence"]
        WEB[web gate → SearXNG only]
    end
    LLM[llm-genius :8003 OpenAI-compatible]
    MOAT["moat/hmac/approvals.py<br/>(byte-intact, shared)"]

    RUN -->|Bearer API_SERVER_KEY| GW
    GW --> LOOP
    LOOP --> LLM
    LOOP --> MINT --> MOAT
    MINT -.->|__shinrai_approval_draft__ SSE frame| RUN
    RUN --> APPROVE
    APPROVE -->|verify token| MOAT
    LOOP --> READ -->|service key| READCH
    LOOP --> WEB
```

## The gateway (Core ↔ runtime seam)

Only one gateway platform is kept: the OpenAI-compatible HTTP server
`hermes/gateway/platforms/api_server.py` (`aiohttp`).

- **Default port `8642`** (`API_SERVER_PORT`); each runtime home is booted on an
  explicit port by `mk-home.sh` — Corporate `8801`, Education `8802`, fast lanes
  `8803/8804`, Factory `8805`.
- **Bearer auth** (`API_SERVER_KEY`) is mandatory — the server refuses to start without
  it, even on loopback. Core BE is the *only* key-holder.
- Key endpoints: `POST /v1/runs` (start → `202` + `run_id`), SSE
  `GET /v1/runs/{id}/events`, `POST /v1/runs/{id}/approval`, `POST /v1/runs/{id}/stop`,
  plus `/v1/chat/completions`, `/v1/models`, `/health`.
- `POST /v1/runs` binds the BE-supplied `user_id` into the `HERMES_SESSION_USER_ID`
  contextvar (**tenant — the model never controls it**) and binds the per-run web gate.

## The moat, agent side (mint-only write tools)

The 10 write tools are the entire outward-action surface, and none of them *act* —
they only **mint**:

```mermaid
sequenceDiagram
    participant A as Agent loop
    participant M as _mint.mint_draft
    participant S as moat_signer → approvals.py
    participant GW as api_server
    participant BE as Core BE
    A->>M: email_send_reply_draft(...)
    M->>M: read MOAT_SECRET (env, per-call), tenant (contextvar), product (env)
    M->>S: sign_approval_token(action_kind, payload)
    S-->>M: token + self-verify OK
    M-->>GW: tool_result { __shinrai_approval_draft__, draft_id, token, 15-min expiry }
    GW-->>BE: additive tool.result SSE frame (approval_draft)
    Note over BE: Core persists token byte-intact,<br/>lands ONLY via verified POST /agent/approve
```

The **10 frozen write tools** (`SHINRAI_MINT_TOOL_NAMES` == `APPROVAL_ACTION_KINDS`,
one module each in `shinrai/tools/`):

`email_send_reply_draft` · `email_send_new_draft` · `calendar_create_event` ·
`calendar_update_event` · `task_create` · `task_update` · `meeting_minutes_writeback` ·
`vault_put` · `grading_commit` · `exam_publish`.

Plus `agent_handover` (not a mint tool — emits a `__shinrai_handover__` marker for
same-namespace page-to-page handoff).

!!! danger "The union is frozen — never widen casually"
    Adding a write tool requires adding its name to **both** `SHINRAI_MINT_TOOL_NAMES`
    and `moat/hmac/approvals.py::APPROVAL_ACTION_KINDS`. `moat_signer.py` loads the
    **byte-intact** `moat/hmac/approvals.py` (not a copy) so the Node/Python byte-parity
    gate keeps covering exactly the bytes the agent mints. See
    [Authentication & the Moat](authentication.md).

## Personas & toolsets

Six persona YAMLs (`shinrai/personas/`): `assistant` (god-mode home), `orchestrator`
(routing + handover), `inbox`, `calendar`, `grading`, `exams`. Each ships a long
`system_message` (sent as `/v1/runs` instructions, layered on `soul/SOUL.md`) carrying
the binding **language policy**, **approve-then-send** rules, **untrusted-fence** read
doctrine, **per-message web gate**, agent-mesh roster, and presentation rules.

Toolsets (`shinrai/tools/toolsets.py` → `SHINRAI_TOOLSETS`): `shinrai_inbox`,
`shinrai_calendar`, `shinrai_meetings`, `shinrai_files`, `shinrai_brain` (RAG,
read-only, `tools=[]` pending P4-7), `shinrai_grading`, `shinrai_exams` (Education-only),
`shinrai_mesh`, `shinrai_god`. Read toolsets use **deliberately distinct names**
(`shinrai_inbox_read`, …) so `TOOLSETS.update` never overwrites the write list —
letting an untrusted-content run carry reads *without* writes.

## The read channel (untrusted by default)

`shinrai_read/tools/_read.py::core_read` GETs the Core BE service-key-gated
`/internal/read` channel (`SHINRAI_CORE_INTERNAL_URL`, default
`http://127.0.0.1:3001/internal/read`) with headers `x-shinrai-service-key`
(`SHINRAI_RUNTIME_SERVICE_KEY`, ≥32 chars), `x-shinrai-tenant`, `x-shinrai-product`.
Returned third-party content is wrapped in `<<<UNTRUSTED-EMAIL-CONTENT…>>>` fences,
capped, and run through `scan_threats()` (prompt-injection pre-scan). Fails **closed**
on any missing key/tenant/product.

## Per-agent home (Edu ⊥ Corp by construction)

Memory, skills, `state.db`, and cron are process-global in hermes, so isolation is
achieved by **one process + one `HERMES_HOME` per `(tenant, product)`**:

- `runtime/mk-home.sh` instantiates a home, substitutes the genius endpoint/model,
  expands `__PRODUCT_TOOLSETS__` with the product's write-toolset allow-list (this is
  where Edu ⊥ Corp is enforced), copies `SOUL.md` + skills, writes a `chmod 600` `.env`,
  and prints the API key for Core to wire in.
- `runtime/run-api-server.sh` boots one runtime: sets `HERMES_HOME` + `PYTHONPATH`
  (so hermes discovers the overlay), then `python -m hermes_cli.main gateway run --replace`.

## Self-improvement loops (propose-only)

`forge` (code), `kaizen` (config), and `scout` (direction) all run on-prem models, build
in a **detached git worktree**, never touch `main`, and emit branches/reports for human
git review — the human merge *is* the approval. See
[Developers → Adding a Pipeline](../developers/adding-pipeline.md) for how `forge`'s
gate loop mirrors the real verification gates.

## Configuration

| Env var | Purpose |
|---|---|
| `API_SERVER_KEY` | Bearer key gating the gateway (mandatory) |
| `API_SERVER_PORT` | Gateway port (default 8642; homes use 8801-8805) |
| `SHINRAI_PRODUCT` | `corporate` \| `education` \| `factory` — binds the home's product |
| `MOAT_SECRET` | HMAC signing secret; must equal Core's `SHINRAI_MOAT_SECRET` |
| `SHINRAI_RUNTIME_SERVICE_KEY` | Service key for the `/internal/read` channel (≥32 chars) |
| `SHINRAI_CORE_INTERNAL_URL` | Core internal read base (default `http://127.0.0.1:3001/internal/read`) |
| `SEARXNG_URL` | On-prem SearXNG for the web gate |
| `HERMES_SESSION_USER_ID` | Tenant contextvar (bound by Core per run, not env) |
| `HERMES_MAX_ITERATIONS` | Loop budget (default 90) |

## Failure modes & debugging

- **Fail-closed everywhere:** missing `MOAT_SECRET` → mint tools error; missing service
  key/tenant/product → read tools refuse; gateway refuses to start without `API_SERVER_KEY`.
- **Mint self-verify:** if the signer produces a token the verifier rejects, mint returns
  an error at *mint* time (surfaces early, not at landing).
- **Web gate:** `web_enabled=false` in the run body → `web_disabled()` makes web tools
  refuse; if the seam import throws, web stays **enabled** (vanilla) — watch for silent
  re-enable.
- **CoT-leak defense:** `think_scrubber` strips streaming chain-of-thought.
- Loop transcripts land under `proposals/<ts>/`; parse failures leave `*-UNPARSEABLE*.txt`.

## Known gaps / TODO

!!! warning "TODO – requires architectural clarification: factory product in mint/read cores"
    `shinrai/tools/_mint.py` and `shinrai_read/tools/_read.py` hardcode
    `_VALID_PRODUCTS = ("corporate", "education")` and fail closed otherwise, but
    `runtime/mk-home.sh` also provisions a **`factory`** home. A factory home would make
    **both** mint and read tools refuse (`SHINRAI_PRODUCT not set (fail-closed)`). Verify
    the mint/read cores are updated for `factory` before relying on a factory agent home.

!!! warning "TODO – shinrai_brain RAG tools not yet implemented"
    The `shinrai_brain` toolset is declared but `tools=[]` (pending P4-7). Agent reads
    currently flow through the Core `/internal/read` channel; direct GBrain RAG tools are
    future work.

## Related

- [Authentication & the Moat](authentication.md) — the Core side of approve-then-send.
- [Backend](backend.md) — Core BE, which calls `/v1/runs` and lands approvals.
- [Chat pipeline](../pipelines/chat.md) — how a turn flows end to end.
- [GBrain](gbrain.md) — the retrieval brain agents ground against.
- [Glossary](../glossary.md) · [ADR-0004](../adr/0004-hmac-approve-then-send.md) · [ADR-0005](../adr/0005-edu-corp-namespace-separation.md)
