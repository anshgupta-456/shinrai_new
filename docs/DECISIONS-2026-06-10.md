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
