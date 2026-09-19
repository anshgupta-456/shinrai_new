---
title: FACTORY model comparison
tags:
  - factory
  - planning
  - living-doc
---

# FACTORY model comparison

**Living document.** Candidates and measured results for the FACTORY vision/doc role.
Rows move from *candidate* to *measured* only when a run under
[E-4](factory-experiments.md#model-evaluations) exists; until then the columns are
explicitly labelled expectations, not results.

!!! success "First controlled comparative measurement: X-006 (2026-07-22)"
    Qwen3.5-9B vs Gemma-3-12B, same lane/prompts/corpora, model the only variable,
    scored against golden IRs under the [HITL contract](../evaluation/hitl-benchmark.md).
    **Qwen adopted for extraction** (macro-F1 0.92–0.99 vs 0.35–0.55; edits/drawing
    1.3 vs 5.1; fabrication flags 1 vs 9). Gemma is the stronger page *reader*
    (empty-OCR 12 % vs 36 %, 3.4× fewer image tokens) → candidate for the doc lane
    only, pending a hybrid A/B. Details:
    [vlm-comparison-2026-07-22](../evaluation/vlm-comparison-2026-07-22.md).

!!! warning "Scope of older rows"
    Performance columns below this box predate X-006 and remain **expectations**
    unless a run is cited.

## Deployment constraint

The binding constraint is **not** the H200 used for evaluation. Client boxes are
**RTX 6000 Ada 48 GB**, shared with embed, rerank and the product genius. A model that
only fits an H200 is not shippable. Every candidate is judged against the 48 GB budget.

## Measured (in production use)

| Model | Role | Measured facts | Source |
|---|---|---|---|
| **Gemma 4 26B-A4B QAT + mmproj** | The genius — correctness-critical JA, QA reverify, designer brief | Strongest JA depth measured in-house (beat a 4B on all 4 JA-depth probes, tied elsewhere); MoE ≈4B active ≈145 tok/s; **VLM bbox fails the TRUST bar** | Prior in-house A/B |
| **Qwen3.5-9B + mmproj** *(incumbent, excluded from new eval)* | Doc markdown + Factory extract on every drawing | 175 tok/s on H200 (Q4_K_M). Reads handwritten JA fax memos correctly. **Not the bottleneck** — 0/68 was structural, not model quality | [X-001](experiment-log.md) |

## Candidates (expectations — not yet measured)

| Model | Params / VRAM | Fits 48 GB client? | Licence | Why evaluate | Expected strength | Expected weakness |
|---|---|---|---|---|---|---|
| **Gemma 4 Vision (26B-A4B)** | ~28 GB w/ KV quant | ✅ (already deployed) | Gemma Terms | Already the genius; zero new ops or licence surface. **Evaluate first — if it wins, the change is free** | JA depth; multimodal + tools in one model | Not drawing-specialised; no bbox authority |
| **Pixtral 12B** | ~24 GB fp16 | ✅ | **Apache-2.0** | Native **multi-image** input — the one *structural* capability nothing else offers, and 40 % of the corpus is multi-page | Multi-view/multi-page reconciliation; cleanest licence | Weaker JA than Gemma; heavier than InternVL-8B for single-page work |
| **Molmo 7B-D** | ~16 GB | ✅ | Apache-2.0 | Trained with **pointing/localisation** supervision — the one *targeted* capability for Cluster B | Spatial localisation of holes/features | **No bbox authority without clearing an IoU gate** no VLM has yet cleared; weak JA expected |
| **InternVL3 8B** | ~10 GB (AWQ) | ✅ | Custom — re-check | Strong document/OCR benchmarks; an InternVL2.5-8B-AWQ path already exists in-tree, so integration is partly paid for | Dense annotation reading; small footprint | CJK handwriting less proven; licence review needed |
| **InternVL3 38B** | ~40 GB+ | ⚠ tight | Custom | Upper bound on the InternVL family | Highest document accuracy in family | Likely does not co-reside on a client box |
| **Llama 3.2 Vision 11B** | ~22 GB | ✅ | Llama Community | Control arm; mature tooling | Predictable ops | JA and document performance expected below field |

## Evaluation protocol

Fixed across candidates, or results are not comparable:

1. Same corpus (labelled real subset from E-3 + `synth_sketch` 72 golden).
2. Same prompts, same OCR lane, **pinned sampling** (temperature and seed fixed).
3. Same git SHA of the pipeline.
4. Report with bootstrap confidence intervals — a difference inside the CI is **not** a
   difference (D-008).
5. Score on `geometry_ok` and per-hole mm error, **never** on ready-rate.
6. **False-ready must be 0 for every candidate.** A model that raises ready-rate while
   producing false-ready is disqualified, not ranked lower.

## Decision record

| Date | Decision | Rationale |
|---|---|---|
| 2026-07-20 | **Do not swap models yet** | 0/68 was caused by a missing geometry lane, not model quality. The 9B read handwritten JA correctly. Swapping while the lane is missing changes nothing structural |
| 2026-07-20 | Evaluate Gemma 4 Vision first when eval begins | Already deployed and trusted; a win is free, and it is the natural control against the incumbent |
| _prior_ | 26B stays the genius; do not switch to a 4B | 4B tied on EN/grounding but lost all four JA-depth probes. Silent JA regression on grading/legal tone was judged unacceptable |
| _prior_ | No VLM draws bounding boxes | Zero-shot VLM bbox measured ≈1.5 % accuracy; deterministic extractors own coordinates (TRUST law) |
