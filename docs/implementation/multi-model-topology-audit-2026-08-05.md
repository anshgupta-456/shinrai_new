---
title: Multi-model inference topology — architecture audit
description: >-
  Read-only audit of remaining work to finish the documented multi-model
  topology after Era B Spark cutover. No redesign; no OAD; no Spark ABI/residency
  changes. Founder constraints honored.
date: 2026-08-05
last_updated: 2026-08-06
status: audit
authority: >-
  inference-topology.json · product-ws-to-spark-local-matrix ·
  inference-topology-server-local · Arch Rev §7 · era-b-cutover-status-2026-08-05
---

# Multi-model inference topology — architecture audit

| Field | Value |
|---|---|
| Scope | Originally read-only; programme M1–M6 later closed the additive gaps below |
| Constraint | No redesign · no new OAD · no Spark runtime/ABI/residency/scheduler/admission changes · no Hermes replacement · preserve Era B cutover |
| Era B status | Genius `:8910` · Spark embed/rerank · OCR/ASR/ingest · Hermes↔genius · Core↔Spark **complete** |
| Programme (2026-08-06) | **M1–M6 done** — see [era-b-cutover-status §0](era-b-cutover-status-2026-08-05.md#0-done-till-now-executive-ledger) |
| Question (historical) | What remains to finish the **documented** multi-model topology? |

**One-line verdict (updated 2026-08-06):** Under Era B / B1 law, **Genius is the sole Spark-resident LLM**. Programme **M1–M6 are complete** (env hygiene, Factory CAD + integration, optional Qwen, Meetings additive, SIL cutover wiring). Fast-lane stays collapsed; mmproj/spark-vision remains Spark-blocked; `SIL_ORCHESTRATOR` stays opt-in. Full done-ledger: [era-b-cutover-status §0](era-b-cutover-status-2026-08-05.md#0-done-till-now-executive-ledger).

~~**Original audit verdict (2026-08-05):**~~ Genius sole Spark LLM; Conductor classifier-only; Fast-lane collapsed; Qwen optional unset; mmproj engine-blocked; Factory CAD down on audited laptop — **superseded by programme M1–M6**.

---

## SECTION 1 — Current inference topology (as implemented)

### Runtime graph (Era B laptop cutover)

```text
FE (:3137 optional)
  └─► Core BE (:3001)
        ├─► Hermes corporate (:8801) ──Bearer──► Genius OpenAI proxy (:8910)
        │                                         └─► Spark genius engine (loopback :8082)
        ├─► llm.ts utility / Conductor planTurn
        │     └─► geniusUrl()  [SHINRAI_FASTLANE_URL unset → no Qwopus]
        ├─► GBrain (:8210) ──Bearer──► Spark (:8900) embed + rerank
        ├─► Ingest sidecar (:8209) + Unlimited-OCR (:9010)   [tunnel]
        ├─► ASR (:8211)                                       [tunnel]
        └─► Factory API (:8420)  [M2/M4 — laptop product CPU when compose up]
              ├─ render (:8421) / compile (:8422)  [product CPU — not tunneled]
              └─ FACTORY_* LLM URLs → :8910 genius (when Factory process up)
        └─► SIL (:8700 optional)  [M6 — SIL_ORCHESTRATOR=1 only]
              └─ SIL_SPARK_* → :8900 · SIL_PRODUCT_OCR_URL → Unlimited-OCR
```

### Component status (implemented cutover)

| Node | Role today | Endpoint |
|---|---|---|
| Frontend | UI | `:3137` (optional for API smokes) |
| Backend (Core) | Auth, routes, moat, SparkClient, Conductor classify | `:3001` |
| Hermes | Agentic tools + chat Thinker | `:8801` → `:8910` |
| Spark gateway | embed / rerank / genius generate | `:8900` |
| Genius proxy | OpenAI chat+tools for Hermes/BE/Factory | `:8910` |
| GBrain | Hybrid retrieval | `:8210` → Spark backends |
| OCR | Product doc parse + bbox | `:9010` |
| ASR | Meetings transcript | `:8211` |
| Embed / Rerank | Dense + rerank | Spark aliases |
| Factory CAD | SketchIR / render / compile | `:8420–8422` **M2/M4 proven** (laptop product CPU) |
| Qwopus | — | **unset / collapsed** (M1 + M4 Path A) |
| Qwen9B | — | **optional** — M3 fail-soft; warm via tunnel when needed |
| Meetings | ASR + minutes | **M5 additive** TranscriptIR / omnisearch |
| SIL | Optional `:8700` | **M6** `SIL_SPARK_*` wired; strangler opt-in |

Authority snapshot: [era-b-cutover-status-2026-08-05.md](era-b-cutover-status-2026-08-05.md).

---

## SECTION 2 — Original intended topology (from docs only)

### Binding (Era B / Arch Rev §7 / topology JSON) — **this is law for Spark**

```text
SERVER (Spark / H200)
  B1 pinned: genius(26B) · embed · rerank
  genius OpenAI proxy :8910
  product OCR: Unlimited-OCR
  ASR: whisper sibling
  vision: genius mmproj WHEN WIRED; Factory Qwen = optional H200 sidecar
  max_llm_residents = 1
  Fast-lane collapses to genius under cutover
  superseded: co-resident 4B+12B; Qwopus as Spark residency
```

Sources: [inference-topology-server-local.md](inference-topology-server-local.md) · [product-ws-to-spark-local-matrix.md](product-ws-to-spark-local-matrix.md) · `projects/spark/config/inference-topology.json` · Arch Rev §7.

### Logical roles (still documented; physical residency differs)

| Role | Documented meaning | Physical under Era B |
|---|---|---|
| **Conductor (BE)** | Classify `{web, ground, complexity}` with OR-bias heuristics | Software; Worker LLM = fast-lane **or** genius fallback |
| **Fast lane (Qwopus)** | Cheap utility / synth Worker | **Collapsed → genius** (not Spark-resident) |
| **Reasoning / Thinker** | Genius 26B hermes agentic loop | Spark genius via `:8910` |
| **Vision (product caption)** | `spark-vision` MCP → genius mmproj | Declared; mmproj not wired |
| **Vision (Factory VLM)** | Optional Qwen9B sidecar / Pipeline A first | Optional; fail-soft |
| **Embedding** | bge-m3 | Spark `embed` |
| **Reranker** | bge-reranker-v2-m3 | Spark `rerank` |
| **OCR** | Unlimited-OCR (not Spark `/v1/ocr`) | H200 `:9010` |
| **ASR** | Whisper lane | H200 `:8211` |

### Historical Era A (WS) — **not binding for Spark residency**

WS `ws-llm-switch.sh product`: genius `:8003` + qwopus `:8004` + qwen9b `:8009` co-resident. Topology JSON marks Qwopus-as-Spark-residency **superseded**; WS remains a **product exception** on a non-Spark GPU box only.

### Conductor chain (docs vs myth)

Documents do **not** specify:

```text
Conductor → Fast lane → Reasoning → Vision → Embed → Rerank → OCR
```

as a **sequential model pipeline**. Binding docs specify:

- Conductor **classifies** turn needs (web/ground/complexity).
- Thinker = genius hermes (unchanged).
- Worker LLM for Conductor/utility = fast-lane **if present**, else genius.
- Embed/rerank/OCR/ASR are **parallel infrastructure**, not Conductor children.
- Factory Pipeline A → optional VLM → QA genius is a **Factory** spine, separate from chat Conductor.

---

## SECTION 3 — Gap analysis (per documented model)

| Model / surface | Implemented? | Wired on cutover? | Env | Health | Tunnel | Server | Client | Consumers | Routing now | Missing |
|---|---|---|---|---|---|---|---|---|---|---|
| Genius | Yes | **Yes** | `SHINRAI_GENIUS_URL=:8910` | proxy `/health` | 8910 | Spark+proxy | Hermes, BE llm, Factory QA | Chat, tools, minutes, QA | All agentic + fallback utility | Sustained ops only |
| Fast-lane Qwopus | Code yes | **No (collapsed)** | unset by design | `:8004` scripts exist | No | `ws-qwopus-fastlane.sh` (WS) | `llm.ts` when URL set | Conductor, triage, suggest, web_research synth | Falls back to genius | **Spark residency forbidden without OAD**; optional non-Spark sidecar not in Era B matrix |
| Conductor (BE) | Yes | Yes (as classifier) | `SHINRAI_CONDUCTOR` | N/A | N/A | N/A | `chats.ts` | Chat turns | Classifies only; complexity unused | Not a model gap |
| Factory Conductor | Yes | Points at genius | `FACTORY_CONDUCTOR_URL` | via genius | via 8910 | — | Factory pipeline | Worker pick | gemma on cutover | Qwen worker when sidecar warm |
| Qwen9B | Code yes | **No** | commented | `:8009` | `vision-tunnel.sh` only (not default) | `ws-qwen9b-vision.sh` | Factory extract, PixelRAG, BE qwen9bDoc | Sketch VLM, doc fusion | Fail-soft | Warm sidecar + env + tunnel |
| mmproj / spark-vision | Partial | **No** | — | — | — | Spark argv **no `--mmproj`** | Stage9 MCP stub | caption_image | Hermetic mock | Manifest field + argv (Spark change — blocked by constraints) |
| Embed | Yes | Yes | `SHINRAI_EMBED_BACKEND=spark` | Spark health | 8900 | Spark | GBrain | RAG | Live | — |
| Rerank | Yes | Yes | `SHINRAI_RERANK_BACKEND=spark` | Spark health | 8900 | Spark | GBrain | RAG | Live | — |
| OCR | Yes | Yes | `SIL_PRODUCT_OCR_URL` | `:9010` | 9010 | H200 | ingest/Core | Docs | Live | — |
| ASR | Yes | Yes | `SHINRAI_ASR_URL` | `:8211` | 8211 | H200 | meetings | Transcript | Live | — |
| Factory CAD API | Yes (code) | **Not running** on laptop audit | `SHINRAI_FACTORY_URL` | `:8420` | No (laptop CPU) | compose factory | BE factory routes | Sketch | Down | Start product-plane `:8420–8422` |

---

## SECTION 4 — Conductor audit

| Question | Finding |
|---|---|
| Exists? | **Yes** — `projects/shinrai/BE/src/lib/conductor.ts` |
| Always call Genius? | **On Era B yes** — uses `llmComplete({fast:true})`; with `SHINRAI_FASTLANE_URL` unset → `geniusUrl()` (`:8910`) |
| Can dispatch models? | **No** — outputs `{web, ground, complexity, source}` only |
| Routing policy | OR-bias with heuristics; `SHINRAI_CONDUCTOR=0` → heuristic only |
| Used for | `webEnabled`, `groundInBrain`; `complexity` logged only |
| Chat Thinker | Always genius hermes (`runtimeFor(product)` without `{fast}`) |
| Missing for multi-model? | Nothing required by docs for Conductor-as-dispatcher — **that was never the design**. Separate Factory `factory_conductor.py` picks VLM worker. |

Citations: `conductor.ts`; `chats.ts` planTurn call site; `llm.ts` fastlaneUrl fallback; `agentRuntime.ts` always genius for chat.

---

## SECTION 5 — Fast lane (Qwopus) audit

| Question | Finding |
|---|---|
| Code present? | **Yes** — `llm.ts`, hermes `web_tools._fastlane_synth`, `ops/ws-qwopus-fastlane.sh`, compose `llm-qwopus`, Option B `*_FAST` runtimes API |
| Can be started? | On WS GPU box: yes. On Spark B1: **not as Spark resident** |
| Env present on cutover? | **Explicitly unset** — `h200-spark-product-cutover-env.sh`, `laptop-hermes-cutover-up.sh`, compose spark-cutover empties fast-lane |
| Routing disabled? | Utility `fast:true` still coded; resolves to genius. Chat→`:8803/8804` **unused** (SessionDB split fix) |
| Why disabled? | Arch Rev §7 / B1 `max_llm_residents=1`; topology JSON `superseded_do_not_enable`; matrix “Collapsed → genius” |
| What remains? | Under **no new OAD**: keep collapsed **or** document a non-Spark sidecar (not currently in Era B matrix — would be product-exception ops, not Spark law). Re-opening Spark co-residency = **new OAD** (forbidden here). |

---

## SECTION 6 — Qwen9B / Factory vision audit

| Item | Finding |
|---|---|
| Implementation | `extract_sketch.py` (`FACTORY_QWEN9B_VL_URL`), `factory_conductor.py`, `factory_ocr.py` / PixelRAG, BE `qwen9bDoc.ts` / `pixelragDoc.ts` |
| Ports | Qwen OpenAI `:8009`; Factory CAD `:8420` API, `:8421` render, `:8422` compile |
| Cutover env | `FACTORY_*` genius/QA/designer/conductor → `:8910`; Qwen lines **commented** |
| Tunnel | Default cutover tunnel **omits** `:8009` and `:8420–8422`; optional `ops/vision-tunnel.sh` for `:8009` |
| Consumers | Factory VLM fallback when Pipeline A conf &lt; 0.72; PixelRAG page fusion; BE ingest doc lane |
| Designer / QA | `FACTORY_DESIGNER_URL` / `FACTORY_QA_URL` → genius on cutover (**wired**) |
| Missing | Warm Qwen process (WS or H200 sidecar) + uncomment env + tunnel `:8009` if remote; start Factory CAD stack on laptop for Sketch |

---

## SECTION 7 — Vision projector (mmproj / spark-vision)

| Item | Declared | Implemented | Gap |
|---|---|---|---|
| Genius modalities include vision | Yes (`model.yaml`, topology JSON) | Manifest only | Engine boots text-only |
| `--mmproj` in Spark argv | Required | **No** — `plugins/args.py` Known gap | Manifest schema field missing |
| MCP `spark-vision` / `caption_image` | Yes (Stage 9) | Hermetic mock + payload to `/v1/generate` | Live needs mmproj genius |
| Product OCR | Unlimited-OCR | Yes | Separate from spark-vision (correct) |
| Factory image understanding | Own HTTP VLMs | Pipeline A + optional Qwen/genius | Not spark-vision |

**Constraint clash:** Closing mmproj requires Spark **manifest schema + argv** changes. This audit’s rules forbid Spark runtime modifications → treat as **blocked / separate founder gate**, not part of product-plane cutover remaining work.

---

## SECTION 8 — Routing policy (from architecture only)

| Request class | Documented path |
|---|---|
| Chat / agentic tools | Core → Hermes genius runtime → `:8910` → Spark genius |
| Fast utility (triage, suggest, Conductor classify, summaries) | `llmComplete({fast:true})` → Qwopus **if** `SHINRAI_FASTLANE_URL` set; else genius |
| Web-research synth | Hermes `web_research` → fast-lane synth if URL set; else degrade |
| Reasoning / deep JA | Genius only (no Qwopus for grading/minutes) |
| Retrieval | GBrain → Spark embed + rerank |
| OCR / doc ingest | Unlimited-OCR (+ optional Qwen PixelRAG) → GBrain index |
| Meeting transcription | ASR `:8211` → transcript; minutes via genius |
| Factory sketch | Pipeline A → optional VLM (qwen9b/gemma) → QA/designer genius → render/compile `:8421/:8422` |
| Product vision caption | `spark-vision` → genius **when mmproj wired** |
| Spark `/v1/ocr` | **Not** product default (P5-C4) |

No document authorizes Conductor to swap the hermes Thinker model mid-turn.

---

## SECTION 9 — Infrastructure audit

| Model / service | Docker/compose | Bringup | Tunnel | Env | Health | Metrics |
|---|---|---|---|---|---|---|
| Genius | Spark + `h200-genius-openai-proxy` | `h200-server-bringup` | 8910 | cutover env | proxy + Spark | Spark metrics |
| Embed/Rerank | Spark B1 | same | 8900 | spark backends | `/health/ready` + Bearer | same |
| OCR/ASR/Ingest | H200 siblings | same | 9010/8211/8209 | cutover | port audit | process logs |
| Qwopus | `llm-qwopus` / `ws-qwopus-fastlane.sh` | WS switcher | — | unset on cutover | `:8004/v1/models` | — |
| Qwen9B | `ws-qwen9b-vision.sh` | WS / optional | vision-tunnel only | commented | `:8009` | — |
| Factory CAD | `deploy/product` factory/render/compile | compose up | **none** (laptop) | `SHINRAI_FACTORY_URL` etc. | `:8420/health` | — |
| Hermes | process / mk-home | `laptop-hermes-cutover-up.sh` | — | genius key in config | `:8801/health` | logs |

Gaps: no H200 Qwen in `h200-server-bringup.sh`; Factory ports not in cutover tunnel (by design); compose base vs spark-cutover default clash for `FACTORY_VISION_BACKEND` / stale `SHINRAI_QWEN9B_DOC_URL`.

---

## SECTION 10 — Missing implementation — dependency graph

Order that **respects** no-OAD / no-Spark-runtime / preserve cutover:

```text
M0  Document honesty
      └─ Audit published (this file); Era B status already exists

M1  Env hygiene (product plane)
      └─ Clear/override stale llm-qwen9b DNS on cutover Core
      └─ Document Factory CAD local bringup beside cutover

M2  Factory CAD product plane (:8420–8422)
      └─ Start compose factory/render/compile on laptop
      └─ Point SHINRAI_FACTORY_URL; prove /health
      └─ Depends on: local Docker/CPU only (not H200)

M3  Optional Qwen9B sidecar (architecture-allowed)
      └─ Confirm GGUF on H200 or WS
      └─ Bringup script (existing ws-qwen9b OR H200 sibling)
      └─ Tunnel :8009 if remote (vision-tunnel)
      └─ Set FACTORY_QWEN9B_* + SHINRAI_QWEN9B_DOC_URL
      └─ Prove Pipeline A skip + VLM fallback + PixelRAG fail-soft

M4  Fast-lane decision gate (NO implementation without founder choice)
      ├─ Path A (default under constraints): KEEP COLLAPSED — done
      └─ Path B (requires NEW OAD — out of scope): Spark co-resident Qwopus
      └─ Path C (product exception, not in Era B matrix): non-Spark H200/WS
            sidecar + set SHINRAI_FASTLANE_URL — founder must explicitly
            authorize as ops exception; not Spark residency law

M5  mmproj / spark-vision (BLOCKED by “no Spark runtime mods”)
      └─ Requires manifest projector field + args.py --mmproj
      └─ Separate founder gate / possible narrow Spark PR — not this programme

M6  Conductor complexity consumer (optional polish)
      └─ Docs allow advisory complexity; no model switch required
      └─ Only if product wants UI/logging use — not multi-model blocker
```

---

## SECTION 11 — Bug / debt audit (multi-model blockers)

| Finding | Severity | Notes |
|---|---|---|
| Era B unset fast-lane → all `fast:true` → genius | By design | Not a bug; latency regression vs Era A |
| Chat never uses `runtimeFor({fast:true})` | Intentional (SessionDB) | Option B API/tests still present — dead product path |
| Stale `SHINRAI_QWEN9B_DOC_URL=http://llm-qwen9b:8080` on compose | Medium | Fail-soft noise if container absent under cutover |
| Compose `FACTORY_VISION_BACKEND=qwen9b` vs cutover `gemma` | Medium | Overlay recreate required |
| Factory `:8420–8422` down on laptop | High for Sketch | Product gap, not Spark |
| Hermes comments still say “E4B Worker” | Doc drift | `conductor.ts` header |
| mmproj declared unreachable | High for spark-vision | Known gap in args.py / model.yaml |
| Dual `:8422` (compile vs TRELLIS mesh window) | Ops hazard | Mutual exclusion |
| Legacy llm-stack references in RUNBOOK / AGENTS | Low | Historical Era A |
| `complexity` unused for routing | Low | Matches “advisory” design |

---

## SECTION 12 — Implementation roadmap (milestones)

Constraints for every milestone: preserve Era B cutover; no Spark ABI/residency/OAD; additive only.

### Milestone M1 — Cutover env hygiene

| Field | Content |
|---|---|
| Objective | Eliminate stale Qwen DNS and document Factory CAD local requirement |
| Files | `ops/h200-spark-product-cutover-env.sh`, `deploy/product/docker-compose.spark-cutover.yml`, `docs/implementation/era-b-cutover-status-2026-08-05.md` |
| Why | Prevent silent PixelRAG timeouts against missing `llm-qwen9b` |
| Tests | Cutover env dry-run; Core boot log has no repeated qwen DNS errors |
| Verification | `grep` cutover env: Qwen URLs empty or explicit; FE/ingest smokes still green |
| Rollback | Revert env fragment |
| Risks | Low |
| Acceptance | Cutover Core starts without qwen9b connection attempts when Qwen optional-off |
| Dependencies | None |
| **Status 2026-08-06** | hygiene **9/9** (M6 SIL row added); see [m1-env-hygiene-report-2026-08-05.md](m1-env-hygiene-report-2026-08-05.md) |

### Milestone M2 — Factory CAD ports on product plane

| Field | Content |
|---|---|
| Objective | Bring `:8420/:8421/:8422` healthy on laptop (or appliance CPU) |
| Files | `deploy/product/docker-compose.yml` factory services; BE `.env` `SHINRAI_FACTORY_URL`; ops runbook note |
| Why | Era B matrix keeps CAD on laptop; Sketch dead without them |
| Tests | `curl :8420/health`; existing factory smokes if available |
| Verification | One sample job create or `/samples` 200 |
| Rollback | `compose stop factory factory-render factory-compile` |
| Risks | Disk/CPU; `:8422` clash with mesh window |
| Acceptance | Factory API health 200; Core factory proxy reaches sidecar |
| Dependencies | M1 optional |
| **Status 2026-08-05** | **DONE** — [m2-factory-cad-report-2026-08-05.md](m2-factory-cad-report-2026-08-05.md); live `LAPTOP_FACTORY_CAD_PROVE_OK`; gate 6/6 (re-proved 2026-08-06 + Docker genius rewrite) |

### Milestone M3 — Optional Qwen9B sidecar (documented path)

| Field | Content |
|---|---|
| Objective | Warm Qwen as **non-Spark** sidecar; wire Factory/BE doc URLs |
| Files | `ops/ws-qwen9b-vision.sh` or H200 sibling; `ops/vision-tunnel.sh`; cutover env uncomment; Factory compose env |
| Why | Topology explicitly allows Factory Qwen sidecar |
| Tests | Factory VLM probe; PixelRAG unit/smoke; tier eval optional |
| Verification | `:8009/v1/models`; sketch low-conf path uses qwen; fail-soft when stopped |
| Rollback | Stop container; re-comment env; restart Factory/Core |
| Risks | VRAM on H200/WS; GPU contention with Spark B1 if same device — use separate GPU |
| Acceptance | With sidecar up: VLM fallback works; with sidecar down: Pipeline A / UOCR fail-soft unchanged |
| Dependencies | M2 for end-to-end Sketch; M1 for clean env |
| **Status 2026-08-06** | **DONE** — [m3-qwen9b-sidecar-report-2026-08-06.md](m3-qwen9b-sidecar-report-2026-08-06.md); `LAPTOP_QWEN9B_FAILSOFT_OK`; warm `:8009` via tunnel/`--up-local` |

### Milestone M4 — Fast-lane founder gate (no code until decision)

| Field | Content |
|---|---|
| Objective | Explicit decision record: keep collapsed vs product-exception sidecar vs future OAD |
| Files | Decision note in `era-b-cutover-status` or DECISIONS — **no wiring without choice** |
| Why | Binding docs collapse Spark residency; re-enable is not “finish deferred wiring” without authority |
| Tests | N/A until Path C/B chosen |
| Verification | Written decision |
| Rollback | N/A |
| Risks | Path B violates current constraints |
| Acceptance | Founder-signed choice among A/B/C in §10 |
| Dependencies | None |
| **Status 2026-08-06** | **Path A recorded** in [m4-factory-integration-report-2026-08-06.md](m4-factory-integration-report-2026-08-06.md) §11 — FastLane stays collapsed |

### Programme M4 — Factory Integration (user programme)

| Field | Content |
|---|---|
| Objective | Wire/prove Factory CAD + Core/Genius/OCR/Qwen matrix; sample IR→STEP e2e |
| Files | `ops/laptop-factory-integration-*.{ts,sh}`, tests, report |
| **Status 2026-08-06** | **DONE** — [m4-factory-integration-report-2026-08-06.md](m4-factory-integration-report-2026-08-06.md); `LAPTOP_FACTORY_INTEGRATION_PROVE_OK` |

### Programme M5 — Meetings pipeline (user programme)

| Field | Content |
|---|---|
| Objective | Additive TranscriptIR blob + dual-read + GBrain honesty + omnisearch + writeback meta |
| **Status 2026-08-06** | **DONE** — [m5-meetings-pipeline-report-2026-08-06.md](m5-meetings-pipeline-report-2026-08-06.md); `LAPTOP_MEETINGS_M5_PROVE_OK` |

### Programme M6 — SIL cutover wiring (user programme)

| Field | Content |
|---|---|
| Objective | Era B SIL env honesty + prove; no new recipes; strangler stays opt-in |
| **Status 2026-08-06** | **DONE** — [m6-sil-cutover-wiring-report-2026-08-06.md](m6-sil-cutover-wiring-report-2026-08-06.md); `LAPTOP_SIL_M6_PROVE_OK` |

### Milestone M5 — mmproj / spark-vision (out of programme unless Spark gate opened)

| Field | Content |
|---|---|
| Objective | Manifest projector path + `resolve_engine_argv --mmproj` + live `caption_image` |
| Files | Spark `model.yaml` schema, `plugins/args.py`, Stage9 live prove |
| Why | Topology declares vision primary = genius mmproj |
| Tests | GPU vision probe; Stage9 live (not hermetic only) |
| Verification | Multimodal `/v1/generate` returns grounded caption |
| Rollback | Boot without mmproj field |
| Risks | **Violates “no Spark runtime mods”** unless founder opens a narrow Spark exception |
| Acceptance | Explicit founder exception + green vision probe |
| Dependencies | Founder Spark exception |

### Milestone M6 — Conductor complexity (optional)

| Field | Content |
|---|---|
| Objective | Use `complexity` for logging/UX only — **not** model switch |
| Files | `chats.ts` / FE telemetry |
| Why | Field already produced; unused |
| Tests | Unit on plan logging |
| Verification | Log line present |
| Rollback | Revert logging |
| Risks | None if no model routing added |
| Acceptance | No genius/fast swap introduced |
| Dependencies | None |

---

## Constraints checklist (audit compliance)

| Rule | Honored? |
|---|---|
| No code changes in this deliverable | Yes |
| No redesign / no new OAD | Yes — roadmap refuses Spark co-resident Qwopus without OAD |
| No Spark runtime/ABI/residency/scheduler/admission | Yes — mmproj marked blocked |
| No Hermes replacement / no SIL redesign | Yes |
| Preserve Era B cutover | Yes — M1–M3 additive |

---

## Bottom line

**Already complete under Era B (2026-08-05):** Genius, Spark embed/rerank, OCR, ASR, ingest, Hermes↔genius, Core↔Spark, Conductor-as-classifier (running on genius).

**Programme closed (2026-08-05 → 2026-08-06):** M1 env hygiene · M2 Factory CAD · M3 Qwen sidecar · M4 Factory integration (+ FastLane Path A) · M5 Meetings additive · M6 SIL cutover wiring. Combined ledger: [era-b-cutover-status §0](era-b-cutover-status-2026-08-05.md#0-done-till-now-executive-ledger).

**Still open (not “remaining wiring” under current law):**

- Spark-resident Qwopus / `max_llm_residents>1` → **new OAD**.  
- Genius mmproj / live spark-vision → **Spark manifest+argv change** (forbidden until founder opens it).  
- Default `SIL_ORCHESTRATOR=1` / Product WS `llm-stack` teardown → operator go after sustained green.  
- Audit-track Conductor complexity polish → optional UX only.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
