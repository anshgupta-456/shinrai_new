---
title: Factory metric definitions
tags:
  - factory
  - evaluation
  - metrics
---

# Factory metric definitions

Precise definitions of every metric used by the FACTORY eval stack — geometry P/R/F1, the
engineering layer, the pipeline-outcome taxonomy, EUD facet scoring, and the ingest-side JA
bigram-recall gate. Implementations: `projects/shinrai/factory/eval/bench_metrics.py`,
`eval/eud_accuracy.py`, and `projects/shinrai/ingest/eval/ja_eval.py`. Harnesses that consume
them: [evaluation/benchmarks](benchmarks.md).

```mermaid
graph TD
    G[(golden SketchIR)] --> SG[score_geometry<br/>Counts → P/R/F1]
    P[(predicted SketchIR)] --> SG
    EGT[(eng ground truth)] --> SEN[score_engineering]
    EUD[(EUD)] --> SEN
    R[pipeline ValidationResult] --> PO[pipeline_outcome<br/>ready · clarify · wrong_cad · verify_fail]
    G --> PO
    SG --> AGG[aggregate → report_table]
    SEN --> AGG
    GT[(JA ground-truth text)] --> BR[bigram_recall ≥ 0.907<br/>ingest gate]
    HYP[(OCR hypothesis)] --> BR
```

## Counts, precision, recall, F1

Everything geometric aggregates through one dataclass, `Counts(tp, fp, fn)`
(`bench_metrics.py`), accumulated per feature per drawing and summed across a corpus
(`aggregate`), then printed by `report_table`:

- **precision** = `tp / (tp + fp)`; if there are no predictions at all, defined as `1.0` when
  there are also no misses, else `0.0`.
- **recall** = `tp / (tp + fn)`; defined as `1.0` when the golden set is empty.
- **F1** = `2PR / (P + R)`, `0.0` when `P + R = 0`.

**Numeric equality** is relative: `_num_eq(a, b, tol)` ⇔ `|a − b| / max(|a|, |b|, 1.0) ≤ tol`,
with **tol defaulting to 0.02** (2 %). Value lists are matched greedily (`_match_values`): each
golden number consumes the first tolerant match in the prediction; leftovers are FP, unmatched
goldens are FN.

## `score_geometry(golden, pred, tol=0.02)` {#score_geometry}

Per-feature `Counts` for the geometry layer of one drawing:

| Feature | Definition |
|---|---|
| `entity_kinds` | Multiset overlap of entity `kind` counters: TP = Σ min(golden_count, pred_count) per kind; FP/FN are the surpluses on each side |
| `holes` | Greedy tolerant match of hole **diameters** (features with `kind=hole`, diameter > 0) |
| `dims` | Greedy tolerant match of **all numbers**: every `dimensions[].value` plus entity intrinsics (`width`, `height`, `diameter`, `radius` > 0) |
| `extrude` | Binary presence+value of the primary op: the first `extrude.height` in golden vs pred — TP 1 iff pred exists and matches within tol; FP 1 iff pred exists but wrong; FN 1 iff missed. Only emitted when the golden has an extrude |

### `dims` counts DISTINCT numbers, from every field {#dims-double-counting}

`_all_numbers` collects from `dimensions[]`, entity intrinsics, `features[]` **and `ops[].height`**,
then returns the **distinct** values within tolerance. Both halves of that were a bug fix
(2026-07-17); the history is worth keeping because the failure was subtle and expensive.

!!! danger "The old metric punished the pipeline for reading a dimension correctly"
    Every synthetic drawing paints a thickness label (`sketch_synth._labels_for_ir` emits `t=15` /
    `厚=15` for every extrude, unconditionally). But the golden records that value **only** in
    `ops[].height`, and `_all_numbers` never read `ops[]`:

    ```
    GOLDEN disk_11:  dimensions:[d_dia=20]     entities: circle Ø20   ops: extrude 20
    PRED   disk_11:  dimensions:[t=20, d=20]   entities: circle Ø20   ops: extrude 20
                                  ^^^^ the correctly-read thickness -> scored a FALSE POSITIVE
    ```

    `t` and `d` are **different physical quantities** that both happen to be 20 here. The golden
    offered `[20, 20]`, the prediction `[20, 20, 20]`; two matched and the leftover — a *correct*
    number — became an FP. **Reading the thickness cost you; missing it was free.** A per-sample
    audit of a real run: **92 of 132 FPs (70 %) were duplicates of a correct number**, only 40 (30 %)
    genuine errors.

    Fixing this (with **no pipeline change**) took `geometry_ok` **36.6 % → 62.0 %** on identical
    predictions, and **86.1 %** once the corpus font bug was fixed too — see
    `docs/factory_eval_results.md` §20.

!!! warning "Why dedupe is required, not cosmetic"
    | Variant | P | R | F1 | fp | facet `dims` |
    |---|---|---|---|---|---|
    | old (read `dimensions[]` + entities only) | 0.74 | 0.82 | 0.78 | 86 | 40.3 % |
    | `+ops.height`, **no** dedupe | 0.75 | 0.81 | 0.78 | **101** ⬆ | 29.2 % ⬇ |
    | `+ops.height` on the golden only | 0.78 | 0.69 | 0.73 | 73 | 6.9 % ⬇ |
    | **`+ops` + dedupe (shipped)** | **0.86** | 0.82 | **0.84** | **31** | **48.6 %** |

    Adding `ops[].height` *without* dedupe measures **worse than doing nothing** — the prediction
    records thickness in both `dimensions[]` and `ops[]` against the golden's one, manufacturing a
    new FP per drawing. A number is the same physical fact wherever it is written, and golden and
    prediction do not share conventions; matching raw multisets scored *which field a producer chose*,
    not whether the number was right.

!!! info "Multiplicity is deliberately not preserved"
    Two distinct Ø6 holes contribute a single `6` here. That costs no signal: hole count is scored
    precisely by the `holes` and `hole_count` facets and entity counts by `entity_count`. This facet
    answers one question — *did we read the numbers on the drawing?*

!!! note "Historical numbers are not comparable"
    Everything in `factory_eval_results.md` §1–§19 was scored with the old extraction **and** on the
    8px corpus. The §20 baseline is the first trustworthy figure. Do not compare across that line.

## `score_engineering(eng_gt, eud)` {#score_engineering}

Per-feature `Counts` for the non-geometric layer. Requires the EUD (not SketchIR), because
material/tolerance/intent live there. Each facet is binary per drawing and only emitted when the
ground truth carries it:

| Feature | Hit condition |
|---|---|
| `material` | Whitespace-stripped, lower-cased substring containment between GT material and `eud.material` (falling back to `title_block.material`) |
| `tolerance` | GT tolerance string appears in the concatenated raw text of EUD annotations with `kind=tolerance` (with/without a leading `0.`) |
| `intent` | Some `eud.handwritten_notes[].operation` equals the GT handwritten operation |

## `pipeline_outcome(result, golden, tol=0.02)` {#pipeline_outcome}

Classifies one full-pipeline `ValidationResult` into the four official buckets:

| Label | Condition |
|---|---|
| `ready` | `result.ok` **and** `_geometry_correct` — the pipeline shipped a correct model |
| `wrong_cad` | `result.ok` but geometry wrong — **the worst bucket**: a confident wrong solid |
| `clarify` | not ok, with clarify codes — the designed fail-closed path |
| `verify_fail` | not ok, no clarify codes — verification rejected without a question |

`_geometry_correct` is deliberately coarse: entity-kind counters identical **and** hole count
identical **and** every golden number tolerantly present (`fn == 0` on the `dims` match).
`Outcome.pipeline_a` records whether deterministic Pipeline A handled the drawing (from
`ir.metadata.pipeline_a` / `source_stage == "pipeline_a"`), giving the **Pipeline A skip rate**.

!!! warning "wrong_cad is the metric that matters"
    The trust model is "`needs_clarify` over wrong CAD" ([architecture/factory](../architecture/factory.md)).
    A model that raises `clarify` more but never emits `wrong_cad` beats one with higher `ready`
    and non-zero `wrong_cad`.

## EUD facet scoring (`eud_accuracy.py`) {#eud-facet-scoring}

Scores the EUD → SketchIR path per facet; each drawing contributes pass/fail per facet **that
applies to it**, aggregate = per-facet pass rate + overall mean:

| Facet | Pass condition |
|---|---|
| `units` | Predicted units equal golden (`mm`/`in`) |
| `view` | Predicted view equals golden |
| `entity_kinds` | Entity `kind` counter matches |
| `entity_count` | Total entity count matches |
| `hole_count` | Count of `kind=hole` features matches |
| `dims` | Golden dimension values (incl. entity intrinsics and hole diameters) recovered within `--tol` (default 2 %, relative) |
| `primary_op` | The primary modeling op (kind + magnitude) matches |

The **72-drawing, with-OCR** figure is the honest one: `gemma3:12b` **47.6 %** → `qwen2.5vl:7b`
**84.8 %**. The 14-drawing corpus flatters every model (80.3 % / 97.4 % on the same lane), and
image-only penalises the EUD by design — it defers numbers to OCR, so `hole_count` and `primary_op`
collapse without it and recover with it. Baselines table + run modes in
[benchmarks](benchmarks.md#measured-baselines).

!!! warning "Facet accuracy ≠ drawing correctness"
    Facets score independently; a drawing is correct only if *every* golden number is present. At
    84.8 % facet, drawing-level `geometry_ok` is **38.9 %**. Always quote both.

## JA char-bigram recall (ingest gate) {#ja-char-bigram-recall}

Defined in `projects/shinrai/ingest/eval/ja_eval.py`; scores OCR **content recovery** on Japanese
documents, order-insensitively (strict CER is inflated by reading-order differences between
pypdf and OCR):

1. `normalize(text)` = Unicode **NFKC** normalization, then strip **all** whitespace.
2. `char_bigrams(text)` = multiset (`Counter`) of consecutive character pairs of the normalized text.
3. `bigram_recall(GT, HYP)` = `|bigrams(GT) ∩ bigrams(HYP)| / |bigrams(GT)|` over multisets
   (empty GT ⇒ 1.0).

**Gate (binding):** JP-scan char-bigram recall **≥ 0.907** end-to-end through the real sidecar,
with an OCR latency budget of **≤ 15 s/page** (CPU Paddle) — only on green is the ingest spine
blessed. Factory's OCR-owned numbers inherit this bar. See
[services/ingest](../services/ingest.md) and [services/ocr](../services/ocr.md).

## Related

- [evaluation/benchmarks](benchmarks.md) — the harnesses that emit these numbers
- [evaluation/datasets](datasets.md) — goldens and corpora
- [pipelines/factory](../pipelines/factory.md) — where verify/clarify sit in the flow
- [architecture/factory](../architecture/factory.md) — the trust model these metrics enforce
