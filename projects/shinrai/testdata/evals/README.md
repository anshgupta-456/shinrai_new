# EVALS — the P9·3 gates (real data, measured, recorded)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Doctrine: smoke tests prove wiring; EVALS prove quality. Baselines get recorded
> here (and in docs/EVALS.md at GA); regressions block merges.

## Gates + current state
| gate | corpus | metric | baseline | status |
|---|---|---|---|---|
| ingest format pass-rate | doc-corpus + synth (19 formats) | PASS/format | **18 PASS + 1 by-design** (ingest/eval/format-sweep-20260611.md) | ✅ recorded |
| Brain JA retrieval | **JDocQA** (30 OCR'd docs, 60 JA questions, real chain) | doc-level hit@k via GBrain /search | **hit@1 0.85 · hit@4 0.933 · hit@8 0.967** (2026-06-12, evals/jdocqa_trust_eval.py) | ✅ recorded |
| TRUST bbox accuracy | JDocQA originals | IoU vs cited bbox | **BLOCKED on data**: bbox rects never published; source-PDF zip dead (403) → official form request (founder item). Page-anchored citations verified live via PageEvidence | ⏸ founder-gated |
| OCR scanned-JA (stress) | **NDL pdmocrdataset-part1** (PDM, 1870–1940 vertical print) | order-insensitive char-bigram R/P/F1 (CER ill-defined: no reading order in boxes) | **80/80 pages, R 0.095 · P 0.090 · F1 0.088** — honest stress floor; PaddleOCR-jpn is modern-print-tuned. Modern-doc recall baseline stays ingest/eval (s104 0.858) | ✅ recorded |
| JA ASR CER | in-house recording (zero license risk) | CER vs reference | char-perfect on the P9·1 sample | ✅ spot baseline |
| grading self-consistency | JMMLU CC-BY-SA subset (verify first) | N-pass score agreement | — (live finding 2026-06-12: children grade leniently — watanabe 3/3, truth 1/3) | ▶ THE motivating case |
| email triage precision | EnronSent (verify terms first) | urgent/normal/spam precision | — | P9·4 (ships with read tools) |

## Run ledger
- 2026-06-12 (audit loop): **NDL OCR eval 80/80** (after 2 real product fixes the eval itself
  surfaced: wrapped images now rasterize at NATIVE dpi — the 300dpi re-render 413'd every
  image > ~2.9MP; OCR transport cap env-tunable 64MB — 20MB starved legit 50MPix renders).
  **JDocQA retrieval 60q/30docs: hit@1 0.85 · hit@4 0.933 · hit@8 0.967** through sidecar OCR
  → GBrain (Sudachi FTS5 + bge-m3 RRF → rerank). Results: WS ~/.shinrai/{ndl-ocr,jdocqa-trust}-eval.json.
- 2026-06-11: format sweep — 12 native PASS → 3 format bugs fixed → 18/19 (svg refused by design).
- 2026-06-12: delegate grading batch exposed the lenient-grading failure mode (the human
  approval gate caught it). Self-consistency (N temperature-varied passes → agreement →
  「要確認」flag) is the planned fix — implement Core-side, never re-vendor MoA.
