# EVALS — the P9·3 gates (real data, measured, recorded)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Doctrine: smoke tests prove wiring; EVALS prove quality. Baselines get recorded
> here (and in docs/EVALS.md at GA); regressions block merges.

## Gates + current state
| gate | corpus | metric | baseline | status |
|---|---|---|---|---|
| ingest format pass-rate | doc-corpus + synth (19 formats) | PASS/format | **18 PASS + 1 by-design** (ingest/eval/format-sweep-20260611.md) | ✅ recorded |
| Brain JA retrieval | SME corpus (102 JA-gov PDFs, ~743 seeded chunks) | top-k hit on JA query | qualitative ✓ (page-anchored) | ▶ quantify with JDocQA |
| TRUST bbox accuracy | **JDocQA** (answer clues carry page+bbox) | clue-page match / IoU vs cited bbox | — | ▶ build after fetch |
| OCR CER (scanned JA) | **NDL pdmocrdataset-part1** (PDM) | char error rate vs ground truth | — | ▶ build after fetch |
| JA ASR CER | in-house recording (zero license risk) | CER vs reference | char-perfect on the P9·1 sample | ✅ spot baseline |
| grading self-consistency | JMMLU CC-BY-SA subset (verify first) | N-pass score agreement | — (live finding 2026-06-12: children grade leniently — watanabe 3/3, truth 1/3) | ▶ THE motivating case |
| email triage precision | EnronSent (verify terms first) | urgent/normal/spam precision | — | P9·4 (ships with read tools) |

## Run ledger
- 2026-06-11: format sweep — 12 native PASS → 3 format bugs fixed → 18/19 (svg refused by design).
- 2026-06-12: delegate grading batch exposed the lenient-grading failure mode (the human
  approval gate caught it). Self-consistency (N temperature-varied passes → agreement →
  「要確認」flag) is the planned fix — implement Core-side, never re-vendor MoA.
