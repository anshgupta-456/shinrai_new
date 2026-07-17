# SHINRAI ARCHITECT SYNTHESIS — three deliverables (2026-06-10)

> Sources: 6 verified analyst reports (hermes-soul · odysseus-skin · liteparse-engine · internal-rag-trust · sota-brain · ws-optimizer), reconciled against `docs/PRODUCT-DESIGN.md`, `ROADMAP.md`, `docs/ARCHITECTURE.md`. All REFUTED claims treated as false; corrections are baked in below and noted where load-bearing.

---

# DELIVERABLE 1 — PRODUCT-DESIGN v2 DELTA

Apply to `/Users/shivashish/Desktop/SHINRAI-WS/docs/PRODUCT-DESIGN.md`.

## 1.1 NEW §6 — THE TRUST PILLAR (bbox-anchored citations, end-to-end)

Append as a new top-level section:

```markdown
## 6. The TRUST pillar (信頼 made visible): bbox-anchored citations end-to-end
Every claim the agent makes can be traced answer → [n] → chunk → page → highlighted
rectangle on the rendered source. Both products: Corporate file citations AND
Education per-question grading evidence.

### 6.1 Canonical coordinate space (the #1 silent-breakage risk — one convention, one adapter per boundary)
- **Canonical: PDF points (1/72"), TOP-LEFT origin, `[x0,y0,x1,y1]`, displayed-page
  (rotation/cropbox-applied) space.** Rationale: 2 of 3 bbox producers are natively
  top-left (LiteParse TextItems, PaddleOCR pixel quads) and CSS overlay rendering is
  top-left — this is the minimal-conversion choice. (Deliberate deviation from
  internal-rag's bottom-left `[l,b,r,t]`; its FE y-flip math becomes a no-flip scale.)
- Exactly ONE conversion per boundary: ODL adapter flips bottom-left→top-left at
  ingest; PaddleOCR adapter scales render-DPI pixels→points; FE scales points→preview
  pixels (`dpi/72`). EVERY parser ships a render-verified golden overlay fixture test
  (render page PNG, draw bbox, pixel-assert the highlight sits on the phrase) — a wrong
  convention renders wrong without erroring, so only a visual test catches it.
- Design law (internal-rag Multimodal-Precise-Sourcing, verified): **deterministic
  extractors own bboxes; the VLM may only verify/SELECT among candidate boxes, never
  draw them** (zero-shot VLM bbox localization is catastrophically bad: ~1.5% acc).

### 6.2 Ingest produces the bbox spine (per-ns, fail-closed)
Per document, the ingest sidecar persists (internal-rag 4-table shape + tenant/product columns):
- `chunks(char_start, char_end, page_start, page_end, fts_shadow, embedding)` — span-tracked
  JA-aware chunker (internal-rag's, zero-dep, lifted verbatim).
- `document_regions(element_type, page, bbox, content)` — from LiteParse TextItems
  (native PDFs incl. scans w/ OCR layer) + ODL layout elements + PaddleOCR per-line
  boxes (scans).
- `document_tables(page, bbox, cells, markdown_text, raw_text)` — ODL lane.
- `document_assets(asset_type, page, bbox, caption, image_bytes)` — figures/charts,
  cropped via pypdfium2 (NOT PyMuPDF — AGPL; preserve the displayed-rect crop logic).
Plus per-page screenshot capability (LiteParse `screenshot()`, default 150 DPI,
pixel-budget-capped).

### 6.3 Answer-side citation chain (lifted VERBATIM from internal-rag — production-proven, model-agnostic)
- Context block plants `### [doc:<8hex>]` headers + `Passage N (pp.X-Y)` + tables;
  the genius cites `[doc:short_id]`.
- The resolution ladder (usecase.py:84-332,397-478,637-829): tolerant marker grammar
  (exact/comma-combined/prefix-truncated/single-file fallback) → per-marker best-chunk
  election by CJK-bigram+ASCII overlap of a 400-char claim window → table-over-chunk
  promotion → region bbox election by token overlap (returns None on zero overlap —
  NEVER mis-highlight) → unresolved markers stripped → whole-answer fallback.
- Wire shape = `AnswerCitation{document_id, title, chunk_id, chunk_index, page_start/end,
  char_start/end, evidence_type chunk|table, table_index, bbox|null}` — an additive
  member of the `agent_sources` bus frame. No answer-string re-parsing in the FE.
- For phrase-level anchoring on native PDFs, LiteParse `search_items()` (cited phrase →
  merged synthetic bbox, CJK-spaceless-safe) refines the elected region box.
- bbox degrades gracefully: bbox → page-only → file-only (docx/xlsx/Docling tables carry
  bbox=null; never gate a citation on bbox).

### 6.4 FE contract
Deep-link `?selected=<doc_id>&source_page=N&source_bbox=x0,y0,x1,y1&source_table=N` →
FilePreview fetches the server-rendered page PNG → percent-positioned overlay div
(top-left, scale dpi/72, validity gate: 4 finite numbers, x1>x0, y1>y0) → scrollIntoView.
Citation pills in the answer and the Sources panel both deep-link.

### 6.5 Education = the same chain on the scan path (NET-NEW, not a lift)
internal-rag's OCR path emits a single page-less segment with ZERO bboxes — scan-path
bbox citation does not exist upstream. SHINRAI builds it: the PaddleOCR-jpn adapter
(G3, recall 0.907) emits per-LINE text+bbox+page as region rows feeding the SAME
citation chain. Grading then renders: answer-sheet page PNG + per-question bbox
overlays + per-criterion rationale, each rationale citing the exact region(s) it
graded — teacher clicks a score → sees the highlighted handwriting that earned it.
Do not claim citation parity for scans until this is built and render-verified.

### 6.6 Citation verification (default-ON — the 信頼 differentiator)
Second-pass judge (Gemma 26B, json_schema/GBNF, on-prem = zero marginal cost) grades
each citation's 400-char claim window vs the cited chunk → per-citation
supported/partial/unsupported badge + aggregate trust score on the answer. Port
internal-rag's verifier; FIX its known regex gap (verifier must accept the same
tolerant marker grammar as the synthesizer). Token budget ≥4096 on every judge/synth
call (the proven Gemma-thinks-anyway gotcha; see §4 --reasoning-budget).
```

## 1.2 PARSING-ENGINE DECISION (rewrite §3.1 “Ingest spine”)

**Decision: HYBRID — LiteParse text+bbox+screenshot spine, ODL tables lane, PaddleOCR-jpn OCR engine, internal-rag persistence/citation logic. No single engine wins; each is best-in-class at exactly one layer and they compose cleanly.**

| Layer | Engine | Why (evidence) |
|---|---|---|
| PDF text + bbox + page PNG | **LiteParse 2.0.7 (pinned, Python binding, in-process)** — replaces pypdf | Per-TextItem x/y/w/h + `search_items()` phrase→bbox + screenshot API are exactly the TRUST primitives; Rust/PDFium; handles invisible-OCR-layer scans + buggy subset fonts. Apache-2.0 (record as Apache despite the cosmetic MIT pyproject mismatch). |
| Tables | **OpenDataLoader-PDF 2.4.7** (keep G1/G2 hardened spawn — ours is stricter than internal-rag's timeoutless Popen) | LiteParse has NO table extraction (OutputFormat = json\|text only — verified). Later: intersect ODL table regions × LiteParse textItems to bbox-anchor table CELLS. |
| OCR | **PaddleOCR-jpn (G3)** behind LiteParse's HTTP OCR seam (`ocr_server_url`, adapt G3 to `OCR_API_SPEC.md`: POST /ocr → `results[].{text,bbox,confidence,polygon}`; forward rec_polys for rotated/vertical JA; `language='ja'`) | One OCR engine serves both LiteParse's selective per-page OCR and the Education scan path. |
| Office/images→PDF | LiteParse's LibreOffice/ImageMagick subprocess funnel (timeout+kill_on_drop, throwaway LO profiles — already hardened upstream) | Broader coverage than the current spine; MPL/ImageMagick subprocess = no copyleft propagation. |
| Persistence + chunking + guards | **internal-rag lift**: 4-table schema, span-tracking JA chunker, 20MB cap, decompression-bomb guards (200MB/5000 members/5000 pages), NUL scrub, 3-mode router pattern | Production-proven on a 102-PDF JP corpus. |

**Hard gates baked into the decision:**
- **NO PyMuPDF** (AGPL — cannot ship commercial on-prem without an Artifex license) → pypdfium2 for crops/asset supplements. **NO Ghostscript** (AGPL) → svg/eps/ps/ai fail with LiteParse's clear error in shipped SKUs. **NO bundled Tesseract path** (downloads traineddata from GitHub at first use — egress violation) → build without the feature / pin `ocr_server_url`.
- **JA eval gate before the pypdf→LiteParse swap**: char-bigram recall vs the 0.907 PaddleOCR baseline (salvage/smoke_jp_scan.py harness) on horizontal JA business docs + scans + ≥1 tategaki sample (LiteParse handles rotation as 90/270° marginalia, NOT upright vertical CJK — untested upstream, zero JA fixtures). Verify `preserve_very_small_text=false` drops furigana cleanly.
- **Pixel-budget DoS guard in OUR sidecar** (LiteParse `render()` is uncapped; same class as the open G3 HIGH): reject/downscale when `w*h*(dpi/72)² > budget`, cap dpi + max_pages. Carry the G2 lessons: `run_in_threadpool` for the sync native parse; subprocess timeouts everywhere.
- Never cite a LiteParse speed number (repo has zero benchmarks — verified); benchmark on our corpus.

## 1.3 BRAIN STACK DECISION (rewrite §3.2–§3.4)

**Decision: build GBrain IN-HOUSE on the ns-gated store — adopt NO framework. Pattern-steal from four systems.** No surveyed system (June 2026) satisfies local-Gemma extraction + JA/EN + fail-closed per-tenant×product isolation + incremental-only + busy-GPU simultaneously. LightRAG has documented cross-tenant leakage (issues #1927/#2373 — disqualifying for the sacred invariant); Graphiti needs Neo4j/FalkorDB + is fragile on local-model structured output; HippoRAG is research-grade/dormant; LazyGraphRAG is still not in OSS graphrag (v3.1.0, 2026-05-28 — verified in-repo); mem0 OSS lost graph memory and is ADD-only (conflicts with our remember/forget semantics).

```markdown
### Graph layer (replaces §3.2)
- Fixed typed ontology (Pydantic): person · org · matter · document · date/event ·
  topic · statute — schema-constrained, never open-ended OpenIE (KAG lesson).
- Extraction: Gemma 26B via llama.cpp GBNF/json_schema constrained decoding (structurally
  schema-valid — neutralizes the local-model JSON failure mode) using LightRAG's
  delimiter tuple format + validating parser + one retry. ASYNC two-phase ingest:
  chunks searchable instantly; graph facts land from a concurrency-1 low-priority
  queue (env kill-switch, off-peak scheduling) so extraction never starves serving.
- Edges are bi-temporal (Graphiti pattern): valid_at/invalid_at + episode_id provenance
  + source; contradiction → INVALIDATE, never delete; every invalidation audit-logged.
  Query-time default filter: "as of now".
- Community/topic summaries: LazyGraphRAG economics — label-propagation/Leiden per-ns,
  dirty-flag, re-summarize ONLY changed communities nightly/idle on the 26B. Never
  full-corpus.
- Entity resolution JA+EN (the hardest sub-problem, no framework solves it): normalized
  keys (Sudachi normalization + kana/romaji folding) + conservative embedding-similarity
  merge. Wrong merges poison PPR — bias to under-merge.
- GO/NO-GO GATE: a 50–100-chunk JA+EN golden extraction eval from the real seeded
  corpora. If 26B-A4B underperforms (LightRAG guidance says ≥30B DENSE; our 3.8B-active
  MoE may behave smaller), ship DEGRADED MODE: hybrid vector+BM25+rerank without the
  graph — already a first-class RAG.

### Retrieval (replaces §3.3) — zero LLM calls at query time
(1) bge-m3 dense top-40 per ns-index · (2) BM25 over SQLite FTS5 on a Sudachi-wakati
(mode C, normalized) shadow column written at chunk time · fuse RRF k=60 (0.7/0.3) ·
(3) **Personalized PageRank** graph expansion (scipy/CPU, ms at SME scale; seeded from
entities matched in the fused set — replaces 1-hop) pulls bridging chunks ·
(4) bge-reranker-v2-m3 :8221 top-50 → 8 · doc-scoped when page-context pins a document ·
honest-skip on backend failure. SQLite-scale ceiling documented (~10^6 edges/ns).

### Agent memory (replaces §3.4)
- Episodic = chat/event stores + hermes salience recall (the shipped #18 pattern).
- Semantic = facts written into the SAME ns-gated graph, source=memory, bi-temporal
  validity (explicit forget/correction = invalidation, satisfied natively).
- Nightly "reflect" job (Hindsight pattern, on-prem 26B) distills episodes → semantic facts.
- ⚠ TRUST CORRECTION (refuted claim): hermes labels recalled memory AUTHORITATIVE, not
  untrusted. SHINRAI overrides: ALL graph/memory/summary-derived context is injected as
  fenced UNTRUSTED data (same as retrieved chunks) — LLM-generated facts/summaries are a
  prompt-injection laundering path (doc → fact → summary → prompt). Memory can never
  mint actions past the HMAC gate.
```

## 1.4 HERMES-PERSONA MAPPING — concrete module plan (expand §2)

**Vendored pinned fork of hermes-agent @68a997f; SHINRAI code lives ONLY in `plugins/` + `tools/` + toolset entries — never patch core files where a seam exists** (run_agent.py is a 5,348-line god-class; upstream merges are costly).

| SHINRAI concern | hermes module(s) — verbatim adopt | Notes |
|---|---|---|
| Persona-turn engine | `run_agent.AIAgent` + `agent/{conversation_loop,turn_context,turn_finalizer,tool_executor,iteration_budget,tool_guardrails,error_classifier,think_scrubber}` | Core calls `run_conversation()` per turn; the callback set (tool_start/progress/complete, thinking, stream_delta) is the adapter onto the ShinraiEvent SSE bus. `think_scrubber` = streaming Gemma CoT-leak defense at the delta level. |
| Personas | one `AIAgent` per (tenant, product, persona), shared SessionDB; persona = `system_message` + `enabled_toolsets`; `SOUL.md` = the shared bilingual 信頼 brand soul (language policy + moat doctrine — hermes prompts are EN-only, so the language policy MUST live in persona prompts, re-verified by lang smokes) | Toolsets: `shinrai_inbox · calendar · meetings · files · brain · grading · exams` composed into `shinrai_god` (Assistant page). Thread-local tool whitelist = the hard per-persona deny. |
| Handover | orchestrator routes the turn to the target persona-agent over shared history; **Core emits `agent_handover{from,to,reason}` + PLAN frames on OUR bus** — hermes needs no patch | One loop, persona+scope swap; no inter-bot protocol. |
| **THE MOAT (architectural, not a hook)** | hermes hooks/middleware are **FAIL-OPEN** (verified: plugins.py swallows hook errors; docs say middleware failures continue) → every SHINRAI write tool is a SHINRAI-authored handler whose ONLY behavior is minting the HMAC-signed `approval_draft` (`approvals.py` signer, byte-parity w/ Node); the side effect physically cannot occur in the agent process; landing happens solely in Core's verified `POST /agent/approve`. Hooks/middleware = defense-in-depth + audit tap only. **Mutation-prove the gate** like the existing moat smokes. | Declare every write tool in `MUTATING_TOOL_NAMES` (tool_guardrails — also protects the 26B from tool-call spirals). |
| Skills (self-improving) | `tools/{skills_tool,skill_manager_tool,skills_guard,skill_provenance}` + `agent/background_review.py` fork + in-loop nudge | `skills.guard_agent_created=ON` (default is OFF — flip it); skills are persistent prompt-injectable content; seed SHINRAI-authored JA/EN skills, drop bundled catalogs. |
| Memory | `tools/memory_tool.py` (MEMORY.md/USER.md frozen snapshot) + `session_search_tool` (FTS5, zero-LLM) | Per-tenant×product HERMES_HOME; re-fence as UNTRUSTED (see §1.3 correction). |
| Context compression | `agent/{context_engine,context_compressor}` — aux model = the 26B endpoint | Vital: with WS 32K/slot (P2) + persona-scoped toolsets, the prompt-budget risk is managed; measure prompt size per persona. |
| Model transport | `providers` framework, ONLY `plugins/model-providers/custom` kept (`llamacpp` alias) → `base_url=http://llm-genius:8080/v1`, config-only, no code | `custom_providers extra_body` for per-endpoint reasoning control (superseded server-side by `--reasoning-budget`, kept as belt-and-braces). |
| Automations | `cron/{scheduler,jobs}` + cronjob tools + webhook plumbing | **HARD RULE: cron personas get read+draft toolsets only** — hermes auto-approves its terminal gate in cron context; no terminal/execute_code tools exist in shipped SKUs, period. Injection scan stays ON. |
| Core↔runtime seam | `gateway/platforms/api_server.py` (trimmed): `/v1/runs` + SSE lifecycle + approval notify/resolve plumbing, **loopback/compose-net bound**, Core-side auth | Do NOT reuse once/session/**always** approval semantics for business actions — SHINRAI approvals are per-draft, one-shot, token-bound. |
| Batch fan-out | `tools/delegate_tool.py` | Education batch grading (per-sheet/per-question children, grading-only toolset) + Assistant gather steps. |
| Isolation | **One hermes runtime (process + HERMES_HOME) per tenant×product** — memory/skills/state.db/cron are process-global; sharing would violate Edu⟂Corp by construction | Budget RAM per Python process; model stays shared on llama.cpp. |

**STRIP (ship nothing of):** all cloud model adapters + credential/portal surfaces; all ~20 messaging platforms; cloud tool backends (keep web_search pinned to SearXNG only); terminal/execute_code/computer_use/browser; training/desktop/TUI/web surfaces; mcp_oauth; bundled skill catalogs; kanban plugin. On-prem invariant: no cloud LLM path may even exist in the artifact.

## 1.5 ODYSSEUS SKIN LIFT-LIST (expand §2 “From Odysseus”)

Stack mismatch is total (vanilla ES modules + FastAPI; 147 JS files, no bundler) — **every item is a React/Next rebuild of a PATTERN; zero code-lift. Budget P4 accordingly.** MIT — legally clean.

**Lift (rebuild in our editorial brand, bilingual + a11y-first from day one):**
1. **One-shell IA**: chat-first Assistant home + deep-linkable cockpit routes on one shell; sidebar ↔ 48px icon-rail collapse; per-route title/favicon. (App-router layouts, not modals.)
2. **Agent-thread trace** (their best material): vertical tool timeline w/ connector lines, live wave + elapsed ticker + stdout tail → ✓/✗ + collapsible output + diff chips — rebuilt persona-attributed.
3. **Thinking smooth-collapse** to “View thinking · Ns” w/ persisted duration; sub-20-char think noise deleted.
4. **ask_user HITL choice card** (pick-becomes-next-message) for clarification turns — visually SUBORDINATE to the HMAC approval card; the approval card remains the only execution path.
5. **PLAN frame → docked live plan window** — ⚠ REFUTED upstream: odysseus's `plan_update` FE is dead code (`_setStoredPlan` undefined; orphaned CSS) — **we BUILD this, we don't lift it.** Use the researchSynapse live-SVG stepper as the visual language (gather→produce→act, per-step persona attribution).
6. **Tool-effect → live page refresh** (agent creates event → calendar refetches; `ui_control`) — “agent acts, cockpit updates”.
7. **SSE vocabulary checklist** (32 typed events): adopt `tool_progress`, `memories_used`, `model_fallback`, `compacted`, `budget_exceeded`, `ui_control` as honest-transparency frames; add our own `agent_handover`, `agent_plan`, `approval_draft`, `agent_sources(+AnswerCitation)`.
8. **Shared rich-row list family** across Email/Chats/Files/Meetings + AI ambient signals (urgency-tinted dots) + “Tidy” affordances.
9. **Windowing behaviors only** (minimize-preserves-state, edge-dock reserving layout room, read-while-you-reply email split) as React layout state — NOT free-form draggable windows (JP SME clutter).
10. **Theming token discipline**: ~6 brand tokens (cream/ink/panel/border/terracotta/gold) + derived surfaces on Tailwind v4 vars + pre-paint inline FOUC-killer script; **ADD dark/light/system ourselves** (odysseus has no system mode), test both polarities against the brand palette.
11. Assistant-as-flagged-session + domain-grouped toolsets + scheduled check-ins → maps 1:1 onto persona scoping + cron automations.

**Refuse:** entire backend/auth/data layer; CDN KaTeX/Mermaid (zero-egress — self-host + add a no-external-origin CSP/lint gate); direct-write tools (send_email/shell) — moat violations; toggle-heavy settings culture (SHINRAI exposes exactly: language EN/JA + theme dark/light/system); their zero-i18n, retrofit-a11y markup.

## 1.6 §4 RUNTIME EDITS (small, precise)

- Add to §4: `doc-ingest :8209 — LiteParse(text+bbox+screenshots) + ODL(tables) + PaddleOCR-jpn(OCR, scan-path bbox)` and `brain :8210 — GBrain (graph + PPR + FTS5 + reflect)`.
- Replace the OCR line's implicit nothink mention anywhere in docs: **CoT control is now server-side `--reasoning-budget` on llama-server (retires the nothink-proxy class of hacks).**
- §3.1: replace “parse, JA-aware chunk, tables, OCR fallback” with the §1.2 hybrid engine table.
- §5: P4 gains “TRUST chain (§6) is a core P4 contract, not polish”; P5 gains “G6 = scan-path bbox regions (Education)”.

---

# DELIVERABLE 2 — P2 SERVING PLAN (workstation `shristyverse-win`, RTX 6000 Ada 48GB, 20 WSL2 cores, 96GB)

**Doctrine: ONE engine — llama.cpp `llama-server`, one pinned post-2026-06-05 `ghcr.io/ggml-org/llama.cpp:server-cuda` digest for genius/multimodal/embed/rerank — plus one faster-whisper container.** TEI/infinity rejected on verified grounds: llama.cpp natively serves `/v1/embeddings` (`--embedding --pooling`) and Jina-style `/v1/rerank` (`--rerank`, contract = the verified G4 `{query,documents,top_n}`); one image, one ops surface, 1.16GB FP16 GGUFs. (The analyst's “TEI fails ≥8K inputs” citation did not check out — the decision does NOT rest on it.) vLLM/SGLang for Gemma stays rejected (GGUF-blocked, no FP8 on Ada — prior adjudication). [SUPERSEDED 2026-06-10: NO TIERS — the LFM2.5 slot is deleted, DECISIONS #6.]

## 2.1 VRAM ledger (worst-case commitments)

| Service | Model | Weights | KV/buffers | Cap | Anchor |
|---|---|---|---|---|---|
| llm-genius :8003 | Gemma 4 26B-A4B q4_0 | 14.44 GB | ~3.3 GB KV q8_0 (4×32K, iSWA) + ~2.3 buffers | **22.0** | 22 GB measured live 2026-06-07 |
| llm-multimodal :8092 | 12B q4_0 + mmproj | 7.16 GB | KV q8_0 2×16K + vision/audio spikes | **11.0** | ~9 GB measured |
| embed :8220 | bge-m3 FP16 GGUF | 1.16 GB | ctx 8K | **2.5** | |
| rerank :8221 | bge-reranker-v2-m3 FP16 | 1.16 GB | ctx 8K | **2.5** | |
| mcp-asr :8207 | kotoba-v2 + large-v3-turbo CT2, int8_float16, both resident | ~3.5 GB | | **4.0** | turbo int8 ≈1.5 GB measured (SYSTRAN #1030) |
| CUDA ctx/fragmentation | | | | **1.5** | |
| **Total** | | | | **43.5 / 48 → ≥4.5 GB headroom** | day-1 actual likely ~39 GB |

Why KV is tiny: Gemma 4 iSWA — 1024-token sliding window, ~5:1 SWA:global layers (verified from the 31B config; window 1024 confirmed for 26B/12B) — only global layers scale with ctx. **NEVER pass `--swa-full`** (the single most expensive wrong flag). **No `--n-cpu-moe`** (everything fits; CPU offload is a measured net loss on the 265K).

## 2.2 Services + flags (compose `llm-stack-net`, all host ports 127.0.0.1-bound per the hardening doctrine, `restart: unless-stopped`, `/health` checks, `/mnt/d/models` mounted ro)

```yaml
# 1. llm-genius  127.0.0.1:8003 → 8080   (text + tools ONLY — no mmproj on the genius)
llama-server -m /models/gemma4-qat/gemma-4-26B_q4_0-it.gguf
  -ngl 999 -fa on -c 131072 -np 4 --kv-unified -ctk q8_0 -ctv q8_0
  -b 2048 -ub 2048 --cache-reuse 256 --reasoning-budget 2048
  --jinja --metrics --slots -t 6 -tb 6
# 2. llm-multimodal  127.0.0.1:8092 → 8080   (vision + audio assist)
llama-server -m /models/gemma4-qat/gemma-4-12b-it-qat-q4_0.gguf
  --mmproj /models/gemma4-qat/mmproj-gemma-4-12b-it-qat-q4_0.gguf
  -ngl 999 -fa on -c 32768 -np 2 -ctk q8_0 -ctv q8_0 --reasoning-budget 1024 --metrics -t 4
# 3. embed  127.0.0.1:8220 → 8080
llama-server -m /models/retrieval/bge-m3-FP16.gguf --embedding --pooling cls -c 8192 -ub 8192 -ngl 999 -np 4 -t 4
# 4. rerank  127.0.0.1:8221 → 8080
llama-server -m /models/retrieval/bge-reranker-v2-m3-FP16.gguf --rerank -c 8192 -ub 8192 -ngl 999 -t 4
# 5. mcp-asr  127.0.0.1:8207  — faster-whisper: device=cuda, compute_type=int8_float16,
#    HF_HOME=/models/asr; kotoba-whisper-v2.0-faster (JA) + large-v3-turbo-ct2 (EN),
#    language routed by tenant locale; ENV-switchable device=cpu (LFM2.5 contingency).
```

- `--reasoning-budget` (new first-class flag, verified on master) caps Gemma-4 CoT **server-side** — retires the nothink-proxy and fixes the “thinks despite reasoning_effort:none → empty content” bug class at the source. Keep synthesis/judge `max_tokens ≥ 4096` anyway.
- Concurrency: `-np 4` = 4 simultaneous generations @32K each; users 5–10 interleave via continuous batching + `--kv-unified`; `--cache-reuse 256` keeps grounding-prefix re-turns cheap. If P7 tail latency hurts: flip to `-np 8` (16K/slot, same KV budget) — grounding prompts must then fit 16K.
- KV q8_0: keep, but the “<0.1 ppl” figure was unsourced (refuted) → **chrome-verify JA output quality at bring-up; rollback = f16 KV (+~3 GB, still fits).** Never q4 KV.
- CPU pinning (cpuset, 20 cores): 0-5 llama.cpp host threads · 6-11 doc-ingest/PaddleOCR (OMP=3 ×2 workers) · 12-13 ASR (expands to 6-13 on CPU fallback) · 14-19 product plane (BE/FE/supabase/searxng/forgejo/cloudflared).

## 2.3 Download manifest (~27 GB total, ALL ungated — no HF token; sizes are integrity checks)

| Target | Repo / file | Bytes | License |
|---|---|---|---|
| /mnt/d/models/gemma4-qat/ | `google/gemma-4-26B-A4B-it-qat-q4_0-gguf` → `gemma-4-26B_q4_0-it.gguf` (note the odd underscore name) | 14,439,361,440 | **Apache-2.0, gated=False** (changed from Gemma 3's gated license — verified via HF API 2026-06-10) |
| 〃 | 〃 → `gemma-4-26B-it-mmproj.gguf` (ARCHIVE-ONLY; vision stays on the 12B tier) | 1,194,827,744 | 〃 |
| 〃 | `google/gemma-4-12B-it-qat-q4_0-gguf` → `gemma-4-12b-it-qat-q4_0.gguf` | 6,975,877,728 | 〃 |
| 〃 | 〃 → `mmproj-gemma-4-12b-it-qat-q4_0.gguf` | 175,115,264 | 〃 |
| /mnt/d/models/retrieval/ | `gpustack/bge-m3-GGUF` → `bge-m3-FP16.gguf` | ~1.16 GB | MIT, ungated |
| 〃 | `gpustack/bge-reranker-v2-m3-GGUF` → `bge-reranker-v2-m3-FP16.gguf` | ~1.16 GB | Apache-2.0, ungated |
| /mnt/d/models/asr/ | `kotoba-tech/kotoba-whisper-v2.0-faster` (full repo, model.bin 1.51 GB) | ~1.6 GB | MIT |
| 〃 | `deepdml/faster-whisper-large-v3-turbo-ct2` (model.bin 1.62 GB) | ~1.7 GB | MIT |
| /mnt/d/models/ocr/ | PaddleOCR japan det/rec/cls (baked into the doc-ingest image — runtime egress-free) | ~100 MB | Apache-2.0 |

Post-download, in order: (1) `rsync /mnt/d/models → /mnt/e/ai/models-archive/2026-06/` (the wipe lesson + the hedge against any future HF re-gating); (2) verify every file size against this manifest before first boot; (3) FP16 retrieval GGUFs deliberately — quality > the ~1 GB Q8_0 would save. Apache-2.0 also unblocks metadata-only brand engraving on re-saved copies (invariant #7, P8).

**Drive placement (per ARCHITECTURE.md doctrine, unchanged):** D: NVMe = served models (mmap'd; no `--mlock`, 96GB page cache holds the hot ~25GB) + docker-data + checkouts; E: = models-archive + datasets + restic DR; F: = second restic repo. New subdirs: `/mnt/d/models/{asr,ocr}`.

## 2.4 Bring-up verification (verify-state rule, in order)

1. Re-pin the server-cuda digest **fresh** (an old digest fails `unknown projector type: gemma4uv` AND lacks `--reasoning-budget`) → record in `.ws-image-digests.txt` + checksum the pdfium-binaries artifact for the ingest image.
2. Dump GGUF metadata from the boot log (n_head_kv/head_dim, layer_types) → re-run the KV ledger before locking `-c 131072 / -np 4` (geometry was inferred; the 22GB anchor bounds the error).
3. JA-quality spot-check under q8_0 KV; multi-turn soak (llama.cpp #22527: 31B SWA-checkpoint+FA illegal-memory-access — if the 26B crashes, first mitigation `-ctxcp 0`, then a newer build). Add the soak to the P7 10-concurrent load test.
4. ASR sanity: 60-min JA meeting ≈ real-time÷10+ on GPU; the documented contingency (ASR→CPU) costs ~2–6 min/hour on modern cores per the actual source (the “10–20 min” CPU penalty was refuted) — i.e. the LFM2.5 fallback is CHEAPER than previously believed.
5. **LFM2.5-8B-A1B does NOT fit the current ledger** (~10–11 GB on vLLM): requires ASR→CPU (+4 GB) + multimodal `-c 16384` + genius `-np 3`. Pre-agree with the founder BEFORE P4 bring-up.

---

# DELIVERABLE 3 — P4 BUILD SKELETON

## 3.1 Repo layout — `projects/shinrai` (one repo, pushed to Forgejo from commit 1)

```
projects/shinrai/
├── moat/                         # BYTE-CARRIED from the restored oracle — never refactored
│   ├── hmac/        approvals.py · agentApprovals.ts · byte_parity_test.mjs (18/18 gate)
│   ├── separation/  _registry.py · skuProfile.ts          (default-DENY)
│   └── models/      (REMOVED 2026-06-10 — NO TIERS, DECISIONS #6; one endpoint via env)
├── events/protocol.ts            # THE typed bus (~42 members, AG-UI-aligned) + NEW additive:
│                                 #   agent_handover · agent_plan · agent_sources{AnswerCitation[]}
│                                 #   tool_progress · memories_used · model_fallback · compacted · budget_exceeded
├── BE/                           # Express+TS core (auth, stores, approve/land, SSE emitter)
│   ├── src/{app.ts, routes/, db/ (6-pt ns-gated stores), lib/ (grounding, geniusAdapter), types/}
│   └── tests/contract/           # store + separation + pending-approvals smokes
├── frontend/                     # Next.js + Tailwind v4 — odysseus-informed shell, our brand
│   ├── src/app/(shell)/{assistant,email,calendar,meetings,files,brain,approvals,settings}/
│   ├── src/components/{trace/ (agent-thread, plan-window), approvals/, sources/ (bbox overlay),
│   │                   rows/ (shared rich-row), canvas/}
│   └── src/lib/{i18n (EN+JA catalogs), theme (tokens + pre-paint script), coreClient}
├── agents/                       # the hermes soul
│   ├── hermes/                   # vendored pinned fork @68a997f, stripped per the drop-list
│   ├── shinrai/                  # ALL our code: plugins/, tools/ (mint-only write tools),
│   │                             # toolsets.py (shinrai_* personas), soul/SOUL.md, personas/*.yaml
│   └── runtime/                  # per-tenant×product HERMES_HOME templates + pool supervisor
├── ingest/                       # doc-ingest sidecar (FastAPI :8209)
│   ├── adapters/{liteparse_text.py, odl_tables.py, paddleocr_jpn.py (OCR_API_SPEC server)}
│   ├── coords.py                 # THE single conversion module (ODL flip, pixel→pt) + overlay fixtures
│   ├── server.py · chunker.py · guards.py (pixel-cap, bombs, NUL, tenant fail-closed)
│   └── eval/                     # JA golden set + char-bigram recall harness (gate: ≥0.907)
├── brain/                        # GBrain service (FastAPI :8210)
│   ├── schema/ (chunks, regions, tables, assets, brain_nodes, brain_edges[bi-temporal])
│   ├── extract/ (GBNF ontology extractor + concurrency-1 queue)
│   ├── retrieve/ (rrf.py, fts_sudachi.py, ppr.py, rerank client)
│   ├── memory/ (reflect job) · summarize/ (dirty-community)
│   └── citations/ (resolution ladder port + AnswerCitation)
├── deploy/ (docker-compose.ws.yml, llm-stack/, Dockerfiles, BRING-UP.sh)
├── ops/ (model download manifest, campus-backup hooks)
└── docs/ (PRODUCT-DESIGN.md v2, ADRs, this synthesis)
```

## 3.2 First 10 build steps, in order (each ends green + committed + pushed)

1. **Moat carry + CI gates.** Scaffold the repo; byte-copy `moat/` from the restored oracle; `byte_parity_test.mjs` 18/18 + save-generator 6/6 green in CI; Forgejo remote + push. Nothing else starts until this is locked (P3 dependency).
2. **`events/protocol.ts`.** Regenerate the typed bus + the new additive frames (incl. `AnswerCitation` with bbox/page/evidence_type). The SSE emitter is the ONLY serializer; FE imports `@core-events`.
3. **BE skeleton.** Express+TS, requireAuth, ShinraiDB + the 6-pt ns-gated store pattern, `Cache-Control: no-store`, CORS allow-list; first stores (chats, files) + separation smokes non-vacuous both directions.
4. **Agents runtime, one persona end-to-end.** Vendor hermes, strip per drop-list; `custom` provider → `llm-genius:8080/v1`; trimmed `api_server` on loopback; BE adapter maps `/v1/runs` SSE → ShinraiEvent bus; one persona answers a grounded-free chat turn in the FE-less harness.
5. **The moat inside the loop.** SHINRAI write tools (email_send, calendar_create, task_create, minutes_writeback, grade_commit, exam_publish) as mint-only handlers → Core `POST /agent/approve` verify + land; **mutation-proof smoke** (neuter the signer → smoke must fail). Thread-whitelist per-persona deny wired.
6. **Ingest sidecar.** LiteParse + ODL + PaddleOCR adapters behind seams; `coords.py` canonical top-left PDF-points + the render-verified overlay fixture per parser; guards (pixel cap, bombs, threadpool, JVM timeout); `/ingest` returns chunks+tables+regions; JA golden eval harness runs in CI.
7. **Brain v1 (degraded mode first).** Chunk store + Sudachi FTS5 shadow + dense/BM25 RRF → rerank `/search`; BE `groundInBrain` → `agent_sources` with real citations. Graph tables + extraction queue land behind an env gate (off until the golden eval passes).
8. **FE shell.** Next.js one-shell IA + brand tokens + pre-paint theme script + i18n catalogs; Assistant home + agent dock; agent-thread trace + approval card + sources panel. **Chrome-verify: a live grounded·cited EN+JA answer, approval mint→approve→land, console clean.**
9. **TRUST chain.** Port the citation resolution ladder + verifier (default-ON, ≥4096 budget); FE deep-link + bbox overlay over the page PNG; `search_items` phrase refinement; degrade bbox→page→file. Verify a table-PDF and a scan both ground with visible highlights.
10. **Persona mesh + Education.** All page personas + orchestrator routing + visible `agent_handover`/PLAN frames; Education grading skeleton (scan → PaddleOCR bbox regions → per-question grade vs rubric → HITL approve with evidence overlays); Edu⟂Corp smokes bidirectional; chrome-verify the full handover demo on the live domain.

---

## FOUNDER-LEVEL DECISIONS (the only ones — everything else is resolved above)

1. ~~LFM2.5-8B-A1B~~ **RESOLVED 2026-06-10: NO TIERS (DECISIONS #6)** — no second model, ever; load pressure is answered by `-np` first (22GB headroom).
2. **AGPL exclusions confirmed for shipped SKUs**: no PyMuPDF (pypdfium2 swap) and no Ghostscript (svg/eps/ps/ai uploads unsupported) — accept the format gap or budget an Artifex license.
3. **Graph-layer go/no-go** after the JA+EN golden extraction eval on 26B-A4B (ship degraded hybrid-RAG mode if it fails the gate).
4. **Per-tenant runtime cost**: one hermes process + HERMES_HOME per tenant×product is the separation-by-construction design — approve the RAM/process budget per appliance SKU.
5. **Brand engraving (P8)**: confirm metadata-only re-save of the Apache-2.0 QAT artifacts (now legally clean) satisfies invariant #7.
