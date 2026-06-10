# PM DECISIONS — 2026-06-10 (founder delegated all decisions; recorded for the audit trail)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

1. **LFM2.5-8B-A1B: DROPPED (founder-stated).** The model lineup is EXACTLY TWO product LLMs:
   **Gemma 4 26B-A4B QAT** (genius/orchestrator, all text + tools) and **Gemma 4 12B QAT + mmproj**
   (multimodal: vision + audio assist). No vLLM slot, no fast tier. ASR stays on GPU; multimodal keeps
   -c 32768; genius keeps -np 4. The 43.5/48GB ledger stands with ≥4.5GB headroom.
2. **AGPL exclusions: ACCEPTED.** No PyMuPDF, no Ghostscript in shipped SKUs → svg/eps/ps/ai uploads
   unsupported (clear user-facing error). No Artifex license. pypdfium2 covers crops/rendering.
3. **Graph layer: gated by the golden eval, automatically.** JA+EN golden extraction eval on the 26B
   decides; degraded mode (dense+BM25+RRF+rerank, no graph) ships first regardless — it is already
   a first-class RAG. No further sign-off needed.
4. **Per-tenant hermes runtime: APPROVED.** One hermes process + HERMES_HOME per tenant×product
   (separation by construction). Budget: ~1.5GB RAM/process; appliance SKU sizing derives from it.
5. **Brand engraving: metadata-only re-save** of the Apache-2.0 QAT artifacts at P8
   (GGUF general.organization/description + model card + producer key) — satisfies invariant #7.

## SUPERSEDED — 2026-06-10 later (founder: "one model")
Decision #1 above is REFINED: not "two Gemmas" but ONE — the 26B-A4B QAT + mmproj is the SOLE brain
(text+vision+voice-understanding), the 12B tier is DROPPED. See the AGENTS §0 SINGLE-GENIUS banner +
deploy/llm-stack (`-c 524288 -np 2 --kv-unified --reasoning-budget -1`, measured 26.3/48GB). The
DESIGN-V2-SYNTHESIS §2 two-tier ledger is historical; the single-genius ledger in deploy/llm-stack/README.md
is current. ASR (faster-whisper) stays as the transcription UTILITY on CPU (not a competing LLM).

6. **NO TIERS — the tier abstraction is removed from the codebase, permanently (PM, 2026-06-10,
   on the founder's "do we even need tiers?" prompt).** Rationale: the 26B-A4B is an MoE with
   ~4B ACTIVE parameters — it decodes at near-small-model speed while carrying 26B knowledge,
   so it IS the fast model and the genius in one artifact; a separate small tier (Gemma E4B or
   any orchestrator model) would buy marginal first-token latency at the cost of VRAM, a second
   container, a second eval/regression matrix, and a contradiction of the single-genius doctrine.
   Consequences:
   - The **orchestrator is a ROLE, not a model**: persona + heuristic PLAN frames on our bus +
     persona/scope swap on the SAME endpoint (hermes one-loop design). ADR-0005's "clean
     orchestrator interface" seam is kept — as a seam, with no second-model plan behind it.
   - All tier vocabulary (fast/careful/genius as a CONTRACT, transport/tiers env-swap layer,
     the LFM2.5 slot, "Tier names not sizes") is deleted from docs/AGENTS/ROADMAP; `genius`
     survives only as the proper NAME of the one model's container/endpoint (llm-genius).
   - Aux/background calls (compression, summaries, reflection) → the same endpoint.
   - The `model_fallback` wire frame stays (append-only union; it reports endpoint degradation,
     not tier swapping).
   - **Tripwire to revisit:** if P8's 10-concurrent load verify shows p95 first-token latency
     beyond target, the FIRST lever is `-np 3/4` (22GB VRAM headroom); only if that fails does a
     small-tier discussion reopen — as a measured decision with the load data in hand.
