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

### `dims` mostly measures record redundancy {#dims-double-counting}

!!! danger "`dims` cannot adjudicate a reading-quality change — 70 % of its FPs are an artifact"
    A per-sample audit of every false positive in a real 72-drawing run (fp = 132), classified by
    *"is this FP value a number the drawing actually contains?"*:

    | | count | share | what it is |
    |---|---|---|---|
    | **duplicate of a CORRECT number** | **92** | **70 %** | the prediction stated a right number more times than the golden did |
    | a number not on the drawing | 40 | 30 % | a genuine misread or invention |

    **The mechanism** (`disk_11`, a plain Ø20 disk — nothing hallucinated, entity list holds exactly
    one circle, and the CAD built from it is correct):

    ```
    PREDICTION  dimensions[]: [20.0, 20.0]  entities[]: circle Ø20.0  -> _all_numbers = [20,20,20]
    GOLDEN      dimensions[]: [20]          entities[]: circle Ø20    -> _all_numbers = [20,20]
    ```

    `merge` records the same physical dimension twice in `dimensions[]` (OCR and the VLM each
    contribute it; nothing dedupes). `_all_numbers` then collects `dimensions[].value` **and** the
    entity intrinsic, and `_match_values` counts multiset multiplicity — so the leftover *correct*
    number scores as a false positive. It also ignores `ops[].height`, so a correctly-read thickness
    has nothing to match and is an FP too.

    **Consequence:** anything that makes the pipeline emit more dimension records inflates `dims` FPs
    — *including changes that improve reading*. A worked example: an OCR fix that lifted verbatim
    number recall 53 %→83 % drove `dims` fp 86→132 with recall flat at 0.82
    (`docs/factory_eval_results.md` §19). **Use `geometry_ok` (drawing-level, all-or-nothing) to
    judge reading quality, not `dims`.**

!!! warning "Variants measured — the obvious fix makes it worse"
    | Variant | P | R | F1 | fp | facet `dims` |
    |---|---|---|---|---|---|
    | **current (every published number)** | 0.74 | 0.82 | 0.78 | 86 | **40.3 %** |
    | `+ops.height` both sides | 0.75 | 0.81 | 0.78 | 101 | 29.2 % |
    | `+ops.height` golden only | 0.78 | 0.69 | 0.73 | 73 | 6.9 % |
    | `+ops` both + **dedupe** | 0.86 | 0.82 | 0.84 | 31 | **48.6 %** |

    "Just include `ops[].height`" makes it **worse** — the prediction carries thickness in *both*
    places, manufacturing a new FP per drawing. Only dedupe helps.

    **`bench_metrics` left unchanged on purpose:** every number from §2 to §19 of
    `docs/factory_eval_results.md` is computed this way, and switching would make §17's 84.8 %
    incomparable to §12's 47.6 % — a model change and a metric change read at once. Dedupe also has a
    real cost: a plate with two distinct Ø6 holes would collapse to one number, and multiplicity is
    information. **Calibration: true `dims` ≈49 %, true dims-F1 ≈0.84.**

    **The better fix is upstream** — dedupe `merge`'s redundant `dimensions[]` records (a real, if
    minor, pipeline defect) rather than papering over it in the scorer. Re-score the historical runs
    alongside, or the report loses its through-line.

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
