---
title: FACTORY dataset registry
tags:
  - factory
  - planning
  - living-doc
---

# FACTORY dataset registry

**Living document.** Every corpus available for FACTORY evaluation, what it can and
cannot measure, and its licence/residency constraints. Add a row when a corpus is
created; never delete a row — mark it retired.

The load-bearing column is **ground truth**. A corpus without golden geometry can
measure *whether the pipeline finished*, never *whether it was right*.

Last updated: 2026-07-20.

## Corpora with ground-truth geometry

| Corpus | Samples | Ground truth | What it measures | Residency / licence | Notes |
|---|--------:|---|---|---|---|
| `handwritten-sketch` | 14 | Golden SketchIR + `expected.dims` + SCAD needles | Vision→EUD facet accuracy; the fast PR lane | In-repo | **Synthetic, printed text — not handwriting.** Name is misleading; n=14 is too small for gating (K-011) |
| `synth_sketch` | 72 (6 families × 12) | Golden SketchIR | Facet accuracy + `geometry_ok` at scale | Generated on demand | The honest baseline here is **47.6 %**, not the earlier 80.3 % |
| `synth_sketch_degraded` | 72 | Same golden as clean | **Robustness delta** — GT unchanged, input degraded | Generated | Well-designed: isolates degradation from correctness |
| Robustness variants | ×6 per corpus | Copied verbatim | Degradation curve (blur/rotate/lowres/noise/occlusion) | Generated | **Generator exists, never run** (K-017) |
| `eng` corpus | 12 | Golden geometry **+ material/tolerance/intent** | Only corpus with non-geometric GT | Generated | `score_engineering` is not wired into v2 |

## Corpora without ground-truth geometry

| Corpus | Samples | Ground truth | What it measures | Residency / licence | Notes |
|---|--------:|---|---|---|---|
| `ai-test-data` (AIテストデータ) | **68** + 1 guide | **None** | Quote-ready rate by tier; false-ready | **Customer-private, WS-only** | The release gate corpus. 30 easy / 26 standard / 12 complex. 27 multi-page (up to 21 pp). Substantially handwritten fax memos — the only corpus matching the real input distribution, and it has no labels (K-003) |
| ParaCAD | 100 | **None** | CV detector recall (92 %) | **Apache-2.0 — publishable** | Documented in-tree as "the honest gap". **Best labelling candidate:** real drawings, shareable licence |
| `trocr-engineering` | 2,000 crops (50-crop val) | Text labels only | Rotated dimension-text OCR — currently **14 %** vs a 10 % floor | CC-BY-4.0 | Text only, no geometry |
| `doclaynet` / `cord` | — | Layout / KV labels | Layout, not geometry | Registered, `enabled: false` | Not currently used |
| `rag-seed-jobs.json` | 8 | — | RAG seed quotes | In-repo | Not a geometry corpus |

## Gaps in corpus coverage

1. **No golden geometry on any real drawing.** The single most consequential gap
   (K-003). Both real corpora are unlabelled; both labelled corpora are synthetic.
   → **F-014**, prefer ParaCAD for shareability.
2. **No genuine handwriting anywhere in ground truth** (K-012). The product's real
   input is handwritten; every scoreable corpus is printed renders. You are optimising
   against the wrong distribution. → **F-031**.
3. **No multi-page/multi-view synthetic generator.** 40 % of the real corpus is
   multi-page and no labelled corpus exercises it, so P5.3-class work has nothing to
   score against.
4. **No golden fields for formed parts** (K-014) — no PCD/hole-pattern or bend-angle
   ground truth, despite sheet-metal bend having shipped. → **F-013**.
5. **Sample sizes too small to gate on.** n=14 for the PR lane gives a 95 % CI of
   roughly ±0.25 (K-011).

## Registration checklist for new corpora

- [ ] Sample count, and **scored** count if they differ (see L-004)
- [ ] Ground truth: none / golden IR / text-only — and the schema version
- [ ] Licence and data residency; may it leave the WS?
- [ ] Which metrics it can support, and which it explicitly cannot
- [ ] Generator or provenance, with the exact command to rebuild
- [ ] Registered in `benchmark/config/*.yaml` with an adapter
- [ ] NFC-normalised paths; "0 samples found" fails loudly (see L-002)
