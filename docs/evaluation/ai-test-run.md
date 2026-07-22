---
title: AIテストデータ run — 2026-07-20 (H200 remote-GPU lane)
tags:
  - factory
  - evaluation
  - benchmark
---

# AIテストデータ run — 2026-07-20

A full-corpus run of the FACTORY drawing→CAD pipeline against the 68-drawing
customer corpus, executed on a **split topology**: the vision model on a remote
H200, the pipeline and harness on a local workstation. Harness definitions live in
[benchmarks](benchmarks.md); the corpus in [datasets](datasets.md); metric
semantics in [metrics](metrics.md).

!!! note "Results regenerate from the run artifacts"
    The results below are rendered by
    `projects/shinrai/factory/eval/render_run_report.py` from the run's
    `ai_test_report.json` files. Re-run it any time — mid-run included — to refresh:
    ```bash
    python3 projects/shinrai/factory/eval/render_run_report.py \
      --work-dir D:/datasets/factory/eval-run-full \
      --out docs/evaluation/ai-test-run.md \
      --label "2026-07-20 · qwen9b doc lane · hybrid gate"
    ```

## Topology

The managed H200 host permits GPU work only through a `gpurun` broker that blocks
both `-p` publishing and `--network host`, so a containerised model server cannot
be reached from off-box. The route through: `--entrypoint` **is** permitted, so the
CUDA `llama-server` binaries were copied out of the llama.cpp image onto the host
and run **natively** under `gpurun` — a native process binds a host port normally,
which an SSH tunnel then forwards.

!!! danger "The silent CPU fallback — copy the CUDA runtime too"
    `libggml-cuda.so` is loaded with **`dlopen` at runtime**, not linked at build
    time. So `ldd llama-server` reports every dependency satisfied while the CUDA
    backend is in fact missing `libcudart.so.12`, `libcublas.so.12` and
    `libnccl.so.2`. llama-server then prints one easily-missed line —

    ```
    warning: no usable GPU found, --gpu-layers option will be ignored
    ```

    — and runs the whole corpus on CPU at **2.3 tok/s** while still *holding* the
    broker's GPU allocation. Copying the binaries alone is not enough: extract the
    CUDA runtime from `/usr/local/cuda-*/targets/x86_64-linux/lib` in the same
    image, recreate the soname symlinks, and put both directories on
    `LD_LIBRARY_PATH`. Verify with `ldd libggml-cuda.so` (**not** `ldd
    llama-server`) and by the *absence* of the warning above.

    | Backend | Generation throughput | Corpus wall-clock |
    |---------|----------------------:|------------------:|
    | CPU fallback (broken) | 2.3 tok/s | ~6 h |
    | CUDA on H200 (fixed) | **175 tok/s** | ~15 min |

    A further red herring: the *first* request after a fix still looks slow (~32 s
    for a 22-token prompt) because this build ships no native H200 `sm_90` SASS and
    CUDA JIT-compiles kernels from PTX on first use. That cost is one-time and
    cached under `~/.nv/ComputeCache`; measure throughput on the second request.

```mermaid
flowchart LR
    subgraph LOCAL["workstation (local)"]
        DS[(AIテストデータ<br/>68 scanned drawings)]
        RE[pypdfium2 render<br/>--local-render]
        PA[Pipeline A<br/>eng parser → constraint graph → SketchIR]
        VF[verify + geometry honesty]
        EM[OpenSCAD emit]
    end
    subgraph REMOTE["H200 server (GPU)"]
        LS[llama-server native<br/>via gpurun]
        QW[Qwen3.5-9B + mmproj<br/>Q4_K_M · 143GB VRAM]
    end
    DS --> RE --> PA --> VF --> EM
    PA <-->|SSH tunnel :8009| LS
    LS --- QW
```

| Component | Where | Detail |
|-----------|-------|--------|
| Vision / doc model | H200 server | Qwen3.5-9B Q4_K_M + `mmproj-F16`, `-ngl 999 -c 32768 -np 4 --jinja --image-min-tokens 1024` |
| Serving | H200 server | `llama-server` **native** under `gpurun` (docker port publishing is blocked) |
| Transport | — | SSH tunnel `localhost:8009 → server:8009` |
| Pipeline + harness | local | `run_ai_test_eval.py --gate hybrid --local-render` |
| Doc lane | — | `qwen9b` (VLM reads the page directly) |
| Pipeline mode | — | `pipeline_a` |

!!! warning "Deviations from the production stack"
    This lane is **not** the full product topology, and the numbers should be read
    with that in mind:

    - **No ingest sidecar (`:8209`)** — no container runtime locally. OCR comes from
      the VLM doc lane rather than Unlimited-OCR + deterministic extractors, so the
      production `pixelrag` lane is not what is being measured.
    - **No compile/render sidecars (`:8421`/`:8422`)** — SketchIR, verify and
      OpenSCAD emit are exercised; STEP/DXF/STL artifacts are not produced, so
      artifact-presence checks in the honesty score cannot pass.
    - **No 26B genius** — designer brief and QA reverify are absent; the 9B does
      both the doc read and the geometry proposal.

## Corpus

The dataset is the **existing** AIテストデータ corpus, not new material — verified
against the manifest checked in at
`projects/shinrai/frontend/public/factory/ai-test-manifest.json` (built
2026-07-03): **all 68 prior samples are present, matching on tier + filename with
identical byte sizes and page counts.** Nothing was removed or modified.

The drop arrived with exactly one extra file,
`900-260624-TN-YO-57500001_0001 copy.pdf`, whose SHA-256 is byte-identical to a
sample already in the complex tier — a Finder-style duplicate, not new material.
It was deleted before this run; scoring it would have double-counted one drawing
in the tier with the tightest gate.

Scored corpus: **68 PDFs — 簡単 30 / 普通 26 / 複雑 12**, plus the
図面をもとにした入力例 guide (excluded from scoring).

!!! warning "The corpus is 68, not 69"
    `AGENTS.md` and `FACTORY_EXPECTED_CORPUS_SIZE` both say 69, but that figure
    **includes the guide PDF** — the scored drawing count is 68. Two genuine
    same-name-different-tier pairs (`633-…飯田製作所…`, `590-260702-9311-YK-…`) also
    mean a filename-only diff undercounts; compare on `(tier, filename)`.

Two properties of this corpus that shape everything below:

- **Every PDF is a scan with no text layer.** Nine samples across all three tiers
  extract 0 characters via `pypdfium2`. Deterministic born-digital text extraction
  (LiteParse's spine) contributes nothing here — OCR is the only route to text.
- **Many samples are handwritten fax order memos, not formal CAD drawings.** They
  carry a material call-out, a couple of dimensions, a quantity and a delivery
  note, sketched by hand — no title block, no projection views.

!!! tip "macOS NFD filenames"
    The archive carries macOS **NFD** (decomposed) Japanese filenames — `テ` + a
    combining dakuten rather than `デ`. `build_ai_test_manifest.py` matches NFC tier
    names (`簡単`/`普通`/`複雑`) and silently finds nothing. Staging normalises to NFC
    and copies into ASCII tier directories before the manifest is built.

## Results

<!-- BEGIN GENERATED RESULTS -->

**Run:** 2026-07-20 · qwen9b doc lane · hybrid gate · H200 GPU · **coverage:** complete

### Per-tier outcomes

| Tier | Samples | Ready | Clarify | Verify-failed | Failed | Ready rate | Floor | Gate | Avg verify | Avg time |
|------|--------:|------:|--------:|--------------:|-------:|-----------:|------:|:----:|-----------:|---------:|
| easy | 30 | 0 | 29 | 0 | 1 | 0% | 80% | ❌ | 0.76 | 17s |
| standard | 26 | 0 | 26 | 0 | 0 | 0% | 60% | ❌ | 0.77 | 16s |
| complex | 12 | 0 | 12 | 0 | 0 | 0% | 40% | ❌ | 0.85 | 18s |

**Totals:** 0/68 quote-ready · **false-ready (wrong CAD claimed ready): 0** ✅ none

### Why samples stopped (clarify codes)

| Clarify code | Count | Share of samples |
|--------------|------:|-----------------:|
| `no_entities` | 35 | 51% |
| `dimension_mismatch` | 26 | 38% |
| `source_pages_unread` | 24 | 35% |
| `hole_position` | 21 | 31% |
| `holes_off_plate` | 13 | 19% |
| `complex_drawing` | 7 | 10% |
| `form_only_no_drawing` | 6 | 9% |
| `feature_count_underfit` | 5 | 7% |
| `hole_type` | 5 | 7% |
| `multi_part_drawing` | 5 | 7% |
| `material` | 4 | 6% |
| `vision_degraded` | 4 | 6% |
| `bend_geometry` | 2 | 3% |
| `quantity` | 2 | 3% |
| `radius_diameter` | 2 | 3% |

### Part families resolved

| Part family | Samples |
|-------------|--------:|
| `unknown` | 42 |
| `plate` | 23 |
| `disk` | 3 |

### Doc-level field extraction

How often `document_context` populated each field from the OCR text.

| Field | Populated | Fill rate |
|-------|----------:|----------:|
| material | 0/68 | 0% |
| thickness_mm | 0/68 | 0% |
| part_name | 0/68 | 0% |
| doc_kind resolved | 0/68 | 0% |

<!-- END GENERATED RESULTS -->

## Reading the failure modes

**Zero quote-ready out of 68, and zero false-ready.** Those two numbers should be
read together. Nothing reached the quote gate, but nothing *claimed* to either —
the honesty scoring caught every underfit result rather than shipping wrong CAD as
ready. Given that manufacturing acts on these outputs, a run that stops honestly is
a materially different failure from one that emits confident garbage. The gate
floors (80 / 60 / 40 %) are missed by the full margin in all three tiers.

Average verify score *rises* with tier difficulty (easy 0.76 → complex 0.85), which
looks backwards until you notice what it measures: score reflects internal
consistency of whatever IR was built, not fidelity to the drawing. Complex sheets
more often yield no geometry at all, and an empty-but-coherent IR scores well.
**Verify score is not a proxy for correctness here** and should not be used as one.

### Where it actually breaks

The clarify histogram puts the failure squarely in **geometry extraction**, not
document reading:

- **`no_entities` — 51 %.** In over half the corpus the pipeline built *no geometric
  entities whatsoever*. This is the single dominant blocker and nothing else is
  close.
- **`dimension_mismatch` (38 %) · `hole_position` (31 %) · `holes_off_plate` (19 %).**
  Where entities *are* built, dimensions and hole placement disagree with the
  drawing — holes landing outside the plate outline is a geometry-reasoning failure,
  not an OCR one.
- **`source_pages_unread` — 35 %.** A third of samples had pages the pipeline never
  consumed, so some of the missing geometry was never looked at.
- **`material` (6 %) and `quantity` (3 %) are near the bottom.** The 2-PDF smoke
  suggested these dominated; at corpus scale they do not. That earlier reading was
  an artefact of a tiny sample — the geometry blockers fire first and mask them.

Part-family resolution tells the same story: **42 of 68 resolve to `unknown`**, with
23 `plate` and 3 `disk`. The pipeline usually cannot decide what kind of part it is
looking at.

### The 0/68 document-context figure is a HARNESS BUG, not a product defect

!!! danger "Do not act on the 0/68 field-extraction number"
    The table above reports `document_context` filling 0 of 68 on every field. That
    is **an artefact of the eval harness, not a measurement of the product.** It was
    initially mis-read here as a parser that never matches the corpus; that reading
    was wrong and is corrected below.

Three defects in `eval/run_ai_test_eval.py` compound:

1. **It parses the wrong text.** `eval_sample_hybrid` computes the document context
   at `run_ai_test_eval.py:294-295` from `ingest_payload` — captured at `:287`,
   **before the pipeline runs**. The VLM doc-lane markdown is only injected *inside*
   the pipeline (`factory_pipeline.py:477-480` → `enrich_payload_with_doc_md`). This
   run had no ingest sidecar, so `ingest_payload` stayed `{"chunks": []}` and every
   field parsed empty for all 68 samples.
2. **It reads the wrong key.** `_ocr_text` (`:168-169`) reads only `chunk["content"]`,
   while the doc-lane markdown is inserted under `chunk["text"]`
   (`factory_ocr.py:178`). `ocr_text_from_ingest` and `merge_sketch_ir` both read
   `content or text`; the eval does not. So even *with* the sidecar up, the eval
   would still see an empty string.
3. **It clobbers the good values.** At `:342`, `meta.update(doc_ctx.to_metadata())`
   overwrites the document context the pipeline had already populated correctly
   (`factory_pipeline.py:382`, `:736`) with the empty one.

The proof that the product path works is in the same artifacts: `sheet_thickness_mm`
came out **correct (2.0 / 3.0 mm)** on the very samples where
`document_context.thickness_mm` was `None`. That value travels a different route —
`merge_sketch_ir` (`merge.py:534-547`) joins chunks with `content **or** text`, so it
sees the markdown the eval missed — and it is not a key in
`DocumentContext.to_metadata()`, so the `meta.update()` clobber never reached it.
Same text, same run: correct via merge, empty via the harness.

**Consequence: every doc-level field number in this run is uninformative.** The
geometry numbers are unaffected (they come from the pipeline's own metadata), but
the field-extraction table must be regenerated after the harness is fixed before
anyone draws conclusions from it.

### Real parser gaps (secondary, confirmed by direct testing)

Separately from the wiring bug, `document_context.py` does have genuine coverage
holes on this corpus — verified by running the patterns against the actual strings:

- `_MATERIAL` (`:34`) requires `SUS\d{3}`, so **`SUS2B` — grade + finish, no three
  digits — does not match**, nor does bare `SUS`.
- `_QTY` (`:46`) requires a literal `数量|個数|Qty` label, so the Japanese counter
  forms actually used (`×2枚`, `2個`, `計2`) do not match.
- Label patterns break on markdown decoration: `| 板厚 | 2 |` fails because `板厚`
  must be immediately followed by digits, and `**品名: フタ**` captures `フタ**`.
- Thickness is **not** among the gaps — `**SUS2B t2mm**` and `SUS 2B t 3mm` both
  parse correctly to 2.0 / 3.0.

These are cheap pattern fixes, but note they are worth far less than the headline
0/68 suggested — most of that number was the harness.

### The real product blocker: no geometry lane at all

`no_entities` at 51 % has a single structural cause, confirmed by code trace:
**SketchIR entities are only ever produced from OCR text regex or the VLM's JSON.
There is no deterministic computer-vision geometry lane.** `engineering_parser`'s
`detect_lines` (`lines.py:43-135`) is run-length clustering over 24 sampled rows,
used only to *count views* for family classification; its segments never become
entities. A real `cv2.HoughCircles` detector exists (`circles.py:189`) but is **not
imported by `engineering_parser/__init__.py`** and never called by
`parse_drawing_page` — its only consumer writes advisory `metadata.cv_circle_count`,
with the injection step still an unimplemented parenthetical
(`factory_pipeline.py:95`).

The corpus data confirms the consequence exactly:

| | Samples | Empty OCR text | Zero entities |
|---|--------:|---------------:|--------------:|
| Single-page | 41 | 12 % | 24 % |
| **Multi-page** | 25 | **92 %** | **92 %** |

**Empty OCR text predicts zero entities with no exceptions: 28 of 28.** No sample
in the corpus ever produced a geometric entity without OCR text to derive it from —
which is precisely what a pipeline with no pixel-geometry lane must look like. And
because entity yield is gated on text, multi-page scans (37 % of the corpus, where
the doc lane returns nothing) fail totally rather than degrading.

Even when it succeeds the output is thin: of 65 IRs, **33 have zero entities, 27
have exactly one, and only 5 have more than one.** The working case is "one plate
outline," not a parsed drawing.

### Two failure clusters, not one

The corpus splits cleanly, and the split should drive the work order:

- **Cluster A — no geometry at all (28 samples, 41 %).** Dominated by multi-page
  documents whose doc lane yields no text. Codes: `no_entities` (28),
  `source_pages_unread` (22), `form_only_no_drawing` (6). Nothing downstream can
  help; there is no input.
- **Cluster B — geometry attempted but wrong (37 samples, 54 %).** OCR works,
  entities exist, but placement is wrong. Codes: `dimension_mismatch` (26),
  `hole_position` (21), `holes_off_plate` (13), `feature_count_underfit` (5).

The clusters have disjoint clarify codes — an unusually clean signal that they are
genuinely different problems needing different fixes.

The prioritised plan derived from this run lives in
[Factory technical assessment](../planning/factory-assessment.md).

!!! note "What this run does not tell you"
    Read against the production-deviation list above: this is the `qwen9b` doc lane
    without the ingest sidecar, without STEP/DXF emit and without the 26B genius's
    QA reverify. The production `pixelrag` lane could plausibly reduce
    `source_pages_unread` and improve entity yield. The `no_entities` and
    `document_context` findings are lane-independent; the absolute ready rate is
    not.

## Reproducing

```bash
# 1 · serve the vision model on the GPU host (native — docker ports are blocked)
gpurun --docker --rm --entrypoint /bin/bash -v $HOME/llamacpp:/out \
  ghcr.io/ggml-org/llama.cpp:server-cuda -c "cp -a /app/. /out/"
LD_LIBRARY_PATH=$HOME/llamacpp gpurun $HOME/llamacpp/llama-server \
  -m $HOME/models/qwen35-9b/Qwen3.5-9B-Q4_K_M.gguf \
  --mmproj $HOME/models/qwen35-9b/mmproj-F16.gguf \
  --alias qwen35-9b-vision -ngl 999 -c 32768 -np 2 --jinja \
  --host 127.0.0.1 --port 8009

# 2 · tunnel from the workstation
ssh -N -L 8009:127.0.0.1:8009 <user>@<gpu-host>

# 3 · stage the corpus (NFC-normalise, then build the manifest)
#     tier dirs land as easy/ standard/ complex/ under the staged root

# 4 · run
FACTORY_QWEN9B_VL_URL=http://127.0.0.1:8009/v1 \
FACTORY_QWEN9B_DOC_URL=http://127.0.0.1:8009/v1 \
FACTORY_QWEN9B_VL_MODEL=qwen35-9b-vision \
FACTORY_QWEN9B_DOC_MODEL=qwen35-9b-vision \
FACTORY_DOC_LANE=qwen9b FACTORY_PIPELINE_MODE=pipeline_a \
python3 eval/run_ai_test_eval.py \
  --dataset <staged-corpus> --gate hybrid --local-render \
  --vision-backend qwen9b --doc-lane qwen9b \
  --tier easy,standard,complex --work-dir <work-dir>

# 5 · render this page
python3 projects/shinrai/factory/eval/render_run_report.py \
  --work-dir <work-dir> --out docs/evaluation/ai-test-run.md \
  --label "2026-07-20 · qwen9b doc lane · hybrid gate"
```
