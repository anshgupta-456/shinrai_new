---
title: Evaluation Pipeline
tags:
  - evaluation
  - pipeline
  - quality
date: 2026-07-25
last_updated: 2026-07-25
---

# Evaluation Pipeline

How quality is measured across SHINRAI — as a *pipeline* of gates a change must pass,
from unit tests to model benchmarks to a live browser proof. The metric definitions live
in [Evaluation → Metrics](../evaluation/metrics.md); Factory corpora in
[Evaluation → Datasets](../evaluation/datasets.md); Corporate document RAG in
[Corporate RAG eval](../evaluation/corporate-rag-eval.md).

!!! info "Last reviewed"
    **2026-07-25** — added Corporate RAG harness (`evaluation/`) alongside Factory gates.

## The ladder

```mermaid
graph LR
    A[unit + contract tests<br/>per service] --> B[service evals<br/>real engines, golden corpora]
    B --> C[model benchmarks<br/>factory_bench · eud_accuracy]
    C --> D[browser smoke on the live app<br/>ops/browser-*-verify.mjs]
    D --> E[ship]
```

| Rung | Runs where | Gate examples |
|---|---|---|
| Unit/contract | any machine, no models | moat byte-parity, ingest contract snapshot, GBrain DI-fake suite, kernel pytest |
| Service eval | workstation, live engines | ingest JA bigram recall ≥ 0.907, OCR ≤ 15 s/page; factory 14-fixture sketch gate (`ir,ocr,api,hybrid`) |
| Model benchmark | workstation GPU | `factory_bench.py` per-feature P/R/F1 + pipeline outcomes per VLM; `eud_accuracy.py` facet scores |
| Browser | live deployment | one flow per product tier; factory upload → `ready` via the real UI |

## Corporate document RAG (`evaluation/`)

Isolated HTTP-client harness for **Corporate + Education** ingest → GBrain → assistant
(not Factory sketch). Two primary lanes:

| Lane | Config | What it proves |
|---|---|---|
| `scanned_docs` | `config.yaml` | Multi-page **OCR** PDFs → chunk → embed → retrieval + answer |
| `text_reports` | `config.no-ocr.yaml` | 100×25pp **`.txt`** reports — plain-text ingest, no OCR |

Runbook: [Corporate RAG eval](../evaluation/corporate-rag-eval.md). Scoring fixes (2026-07-24):
[rag-retrieval-eval-fixes](../evaluation/rag-retrieval-eval-fixes-2026-07-24.md).

Local artifacts (`outputs/`, `logs/`, `questions.csv`) are gitignored — regenerate on the WS.

## What makes a factory eval case

A case = **input drawing + golden IR** (+ optional engineering ground truth):

```text
factory/eval/corpus/<case>.png          # the drawing (synthetic or real JA)
factory/eval/corpus/<case>.ir.json      # golden SketchIR (golden-geometry.schema.json)
```

The bench replays the *full* pipeline (OCR → Pipeline A/VLM → merge → verify → emit)
under identical conditions per model and scores:

- **Geometry**: per-feature precision/recall/F1 (`score_geometry`, tol 0.02)
- **Outcome**: `ready` / `clarify` / `wrong_cad` / `verify_fail` — *`wrong_cad` is the
  failure that matters most; `clarify` is a correct refusal*
- **Pipeline A** — whether a deterministic candidate IR was produced (Qwen still always looks)
- Tier splits: easy / standard / complex

## Self-improvement loops feed on evals

The propose-only loops close the circle: `forge` runs the real per-surface gates inside
its worktree before keeping a branch; `kaizen` distills run logs into config proposals;
`scout` proposes eval-worthy directions. Human review merges. See
[Agent Runtime → self-improvement loops](../architecture/agents.md#self-improvement-loops-propose-only).

## Where the numbers currently stand

| Measure | Value | Source |
|---|---|---|
| Ingest JA char-bigram recall gate | ≥ 0.907 (passing) | `ingest/eval/run_eval.py` |
| Corporate RAG (`text_reports`, n=495) | Recall@5 **90.3 %** · answer acc **31.3 %** | [results 2026-07-25](../evaluation/corporate-rag-results-2026-07-25.md) |
| EUD facet accuracy (image-only, 12B stand-in) | 65.8 % | `factory/eval/eud_accuracy.py` |
| TrOCR real-crop OCR recall | ~14 % (7/50) — tracked gap | `FACTORY_TROCR_MIN_PASS=10%` gate |
| Factory synthetic corpus | 14/14 `status=ready` (M0 exit gate) | `run_sketch_eval.py` |

## Related

- [Corporate RAG eval](../evaluation/corporate-rag-eval.md) — ingest + GBrain + answer harness
- [Evaluation → Benchmarks](../evaluation/benchmarks.md) — how to run each harness
- [Evaluation → Datasets](../evaluation/datasets.md) · [Evaluation → Metrics](../evaluation/metrics.md)
- [Developers → Testing](../developers/testing.md) — the developer-facing gate list
