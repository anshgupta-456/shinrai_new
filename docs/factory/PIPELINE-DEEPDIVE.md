# FACTORY drawing→CAD — full pipeline deep-dive (historical)

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

> **Canonical now:** [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md) (18 steps, 2026-09-14). This deep-dive is **current as of 2026-07-18** and still useful for the benchmark story (§9) and service-port archaeology. It is **not** the live map: VLM extract is Qwen3.5-9B on `:8009` / factory-vlm, genius `:8003` is look-only QA, Pipeline A + ink holes run **before** any VLM, and a multi-part document is catalogued and joined.

Status: historical companion to the superseded `PIPELINE.md`. Circle-detection layer: `CV-DETECTION-PIPELINE.md`.

> **One-paragraph honest summary.** This is an engineering **drawing → manufacturable CAD** pipeline.
> A photographed/scanned mechanical drawing (PDF/PNG) becomes a solid (STEP / STL / DXF) plus a human
> review surface. The whole design follows one rule: **deterministic tools own the facts, the vision
> model owns the interpretation, and the pipeline asks a human rather than ever silently shipping a
> wrong part.** On clean/simple drawings it produces correct CAD; on hard real drawings it reads
> geometry ~3× better than the raw model and **fails safe** (clarifies) rather than guessing. It is a
> **reliable assistant today, not a proven autonomous CAD generator for complex real drawings** (§9).

---

## 0. Service topology (the runtime map)

Everything is on-prem; no tenant drawing ever leaves the box.

| Service | Port | Role |
|---|---|---|
| **Factory API** | `:8420` | HTTP job service — upload → job record → poll → emit/patch. The orchestrator's front door. |
| Vision model (VLM) | `:8003` | the understanding model (`FACTORY_VISION_MODEL`); 26B Gemma-4 genius is also the QA reverifier |
| OCR (PaddleOCR-jpn) | `:8829` | deterministic number reader |
| Ingest sidecar | `:8209` | LiteParse/ODL/OCR → `{chunks[], regions[], metadata}`; doc-markdown lane for long docs |
| Render sidecar | `:8421` | OpenSCAD → STL + PNG preview |
| Compile sidecar | `:8422` | CadQuery → STEP (AP242) + DXF + geometry metrics (volume, bounds) |
| bge-m3 embed | — | RAG reference lane (retrieve similar *past* jobs — reference only, never measurements) |

> **`:8003` vs `:8090` — same model, two front doors.** `:8003` is the Gemma genius llama-server
> itself (host-published; `llm-genius:8080` inside the docker network). The on-prem appliance also
> fronts it with an OpenAI-compatible **gateway on `:8090`** — that is the *documented code default* of
> `FACTORY_GENIUS_URL` / `SHINRAI_GENIUS_URL`. The SHINRAI **product deploy bypasses the gateway** and
> addresses the genius directly (`llm-genius:8080` / `:8003`), because the shared `:8090` gateway hangs
> on OpenAI `tool_calls`. So the code default (`:8090`, gateway) and the running product value (`:8003`,
> direct) point at the **same model** via different front doors — see `docs/deployment/gpu.md`
> ("`:8003` (gateway alias via `:8090`)").

Factory is its own **product data plane**: separate DB (`SHINRAI_FACTORY_DB_PATH`), separate blob
store, `gbrain-factory` service, factory-scoped OAuth, and a factory-scoped agent runtime. Every job
is tenant-scoped (an IDOR wall: owner 200 / foreign 404).

---

## 1. The end-to-end data flow (the spine)

```
Real drawing (PDF / PNG / scan)  ──upload──►  Factory API :8420  (JobRecord created, tenant-bound)
      │
      ▼  run_factory_fugu_pipeline(image, tenant, product, ingest_url, vision_images, selected_part_id)
┌────────────────────────────────────────────────────────────────────────────────────────────┐
│ ① INGEST / OCR              ingest_sketch → :8209 (→ PaddleOCR :8829)                          │
│    payload{ chunks[], regions[], metadata{ ocr_text } } ; doc-markdown lane for long docs     │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│    source-page provenance  (which pages produced text — multi-page completeness gate)         │
│    ②·⁵ CV CIRCLE DETECTION  _stamp_cv_circles → circles.py → metadata.cv_circle_count/circles  │
│    early exits: multi-page-incomplete · order-form-without-geometry · multi-part-select        │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│ ② PIPELINE A (deterministic)  dispatch → engineering_parser → constraint_graph → ir_from_      │
│    constraints → cad_workspace gate → merge → verify → qa_drawing parity                       │
│    confident (min(conf, qa) ≥ 0.72 AND verify.ok AND qa.ok)?  → FINALIZE, skip the VLM ────────┼──► ready
│    not confident (the usual case on real drawings)? fall through ↓                             │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│ ③ VISION (VLM)              extract_sketch_ir → :8003 (one-shot, json_object, coerced)         │
│    what the part IS (topology, family) + best-effort geometry                                 │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│ ④ MERGE                     merge_sketch_ir → OCR numbers OVERRIDE model · thickness harvest   │
│    · sanitize/ensure plate extrude · FABRICATION GUARD · carry CV count onto the IR            │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│    repairs (best-estimate, OCR-grounded): shaft-from-OCR · L-profile bend repair              │
│ ⑤ VERIFY                    verify_sketch_ir → VerifyReport(ok, issues[], score)               │
│    deterministic gates → ok: continue │ not: needs_clarify (ASK THE OPERATOR)                  │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│ ⑥ QA REVERIFY (26B)         qa_reverify / task-plan reverify — soft notes only, never blocks   │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│ ⑦ DETERMINISTIC CAD         emit_openscad + emit_cadquery + emit_dxf                           │
│    render :8421 (STL/PNG) · compile :8422 (STEP/DXF + volume/bounds)                           │
└────────────────────────────────────────────────────────────────────────────────────────────┘
      │
      ▼   status: ready  (readiness: draft / review_required / quote_ready)   —or—   needs_clarify
```

Orchestrator: `vision/factory_pipeline.py::run_factory_fugu_pipeline`.

---

## 2. Layer-by-layer deep-dive

### Layer 0 — API / job orchestration (`api/main.py`, `:8420`)

The HTTP surface. Two **orthogonal** state axes on every `JobRecord`:

- **Lifecycle status** (`JobStatus`): `pending → extracting → needs_clarify | emitting → rendering → ready | failed`.
- **Manufacturing readiness** (`JobReadiness`): `draft / review_required / quote_ready` — *server-derived*,
  never model-claimed.

`_finalize_readiness` is the final gate. A job is only `quote_ready` when **all** hold: `status == ready`,
**no** quote-critical verify codes (`_QUOTE_CRITICAL_CODES`), no `review_notes`, and **all four artifacts
actually exist on disk** (`scad`, `stl`, `step`, `dxf` — checked by file presence + non-zero size, not a
flag). `operator_confirmed` is **audit intent only** — it can never soften a topology / feature-count /
degraded / multi-part / bend gate.

Key endpoints: `POST /sketch` (upload → async extract), `GET /jobs/{id}` (poll; `needs_clarify` → HTTP 422,
`failed` → 400), `PATCH` finalize (operator edits → **re-verify**, never resubmit a stale `verify_report`),
render/compile mesh reference. Tenant comes from `X-Shinrai-Tenant` (BE binds it from the verified
principal); every read/patch is checked against the job's owning `tenant_id`.

### Layer 1 — Ingest / OCR (`factory_ocr.ingest_sketch` → `:8209` → PaddleOCR `:8829`)

Reads the **numbers** off the drawing. Returns `payload{ chunks[], regions[], metadata{ ocr_text } }`.
Ingest is **fail-soft**: an ingest exception is captured (`ingest_error`) and only surfaced if there is
*zero* recoverable OCR text — a down sidecar never hard-fails a job. For long/complex documents a
**doc-markdown lane** (Unlimited-OCR / PixelRAG, `hybrid_doc_markdown`) enriches the payload with
`<PAGE>`-segmented markdown; complex PDFs cap `FACTORY_PIXELRAG_COMPLEX_MAX_PAGES=12`.

**Source-page provenance.** `_document_read_pages` / `_ingest_read_pages` prove *which* source pages
actually produced text (chunk `page_start`/`page_end` spans, or `<PAGE>` markers). If a multi-page
document is **incomplete** (`unread_pages != []`), the pipeline returns a `source_pages_unread` clarify
stub **before** any modeling — the drawing cannot be understood until every page is read.

### Layer 2 — Input dispatch (`vision/dispatch.py::classify_input`)

Routes the input by extension + OCR signal into `InputKind`: `SCANNED_DRAWING` (raster/PDF with
drawing keywords 寸法/図面/φ/dimension/…), `VECTOR_PDF` (dense born-digital text layer), `PHOTO`
(image extension + sparse text → **photo lane not enabled → clarify**, never a fake solid), or
`UNKNOWN`. A `PHOTO` classification in Pipeline A returns a `photo_input` clarify — the pipeline
refuses to invent geometry from a photo.

### Layer 3 — Pipeline A: the deterministic spine (`vision/pipeline_a.py`)

This is the **strangler** doctrine: try to build correct CAD with *no VLM at all*, and only fall
through to the model when the deterministic evidence is insufficient. `FACTORY_PIPELINE_MODE=pipeline_a`
(rollback `fugu_legacy` skips it). The chain:

1. **`dispatch.classify_input`** — photo → clarify stub; else continue.
2. **`engineering_parser.parse_drawing_pages`** — deterministic per-page parse + fusion, retaining
   page/view provenance:
   - `preprocess_page` (line density), `detect_lines` (segments + view-frame count),
   - `parse_dimensions_from_ocr` (labeled dims, region-anchored),
   - `extract_title_block`, `classify_part_family` (plate / shaft / hopper / tray / l_profile /
     sheet_metal_bend / multi_part_sheet / unknown), `infer_bend_spec` (leg_a/leg_b/thickness/radius/angle).
3. **`constraint_graph.build_constraint_graph`** — turns OCR + parse into a graph of typed **nodes**
   (linear / diameter / thickness dims, each carrying page/bbox/view provenance) and **edges**
   (`equal_diameter`, `pitch`, `offset_from`, `thickness_to_part`, …). It computes a **confidence** per
   part family (e.g. plate: 0.78 base, +0.08 with a thickness, +0.12 with a hole pattern; shaft needs
   ≥2 diameters + a length for 0.82) and records `unresolved` reasons (`plate_dims_missing`,
   `hole_pitch_x_missing`, …). Hole patterns come from `hole_pattern.parse_hole_pattern`
   (count×Ø, grid, pitch, offset, centered, explicit coordinates + the raw text as *evidence*).
4. **`cad_workspace.build_cad_workspace`** — the "do we actually understand this task?" gate. If
   `task_understood` is false, Pipeline A returns the workspace's clarify items (with confidence),
   never a guess.
5. **`ir_from_constraints.ir_from_constraints`** — synthesizes the SketchIR *deterministically* per
   family:
   - **plate** → `rect` + `extrude(thickness)`; holes only when `solve_hole_centers` resolves every axis
     from evidence (coordinates, or pitch+offset/centerline). No thickness evidence → `synthetic_dimension`
     clarify + `fabricated_dimensions:["thickness"]` (never a silent guess).
   - **l_profile / sheet_metal_bend** → closed `polygon` half-profile + `sheet_bend` op; extrude depth is
     the *bracket length*, never the sheet gauge (that "paper-thin wireframe" bug is fixed).
   - **shaft** → `build_shaft_ir_from_ocr` revolve profile (≥2 diameters + a length).
   - **hopper** → `loft` between top/bottom rects; **tray** → `sheet_tray` with four formed flanges.
     Both require labeled top/bottom/height (or base/wall) + sheet thickness, else clarify.
6. **`merge_sketch_ir`** (OCR override, §Layer 4), then **`verify_sketch_ir`** (§Layer 6).
7. **CAD-J repair** (`FACTORY_CAD_J_REPAIR=1`) — only OCR-grounded, never-fabricating mutations
   (plate family / `bend_geometry` → L-profile) attempted *before* declaring a clarify.
8. **`qa_drawing.qa_drawing_parity`** — a deterministic OCR↔IR parity check (plate W/H vs the two
   largest OCR linears; extrude height vs OCR thickness; feature count vs multi-hole callouts).
9. **Confidence gate:** `combined_conf = min(graph.confidence, qa.score)`. **FINALIZE (skip VLM)** only
   when `verify.ok AND qa.ok AND combined_conf ≥ FACTORY_PIPELINE_A_MIN_CONF (0.72)`. On real drawings
   this bar is rarely met → the pipeline falls through to the VLM. That is by design, not a failure.

### Layer 2.5 / 3.5 — CV circle detection (`vision/engineering_parser/circles.py`, `FACTORY_CV_DETECT=1`)

A **deterministic topology backstop** for the one primitive the VLM misses most — circular features
(bolt patterns). `_stamp_cv_circles` runs once after ingest — on a
**rendered raster page** (`vision_images[0]`), because a PDF's drawing lives in its rendered pages, not
the `.pdf` itself (`cv2.imread` returns `None` on a PDF) — and stamps `metadata.cv_circle_count` +
`cv_circles[]` into the payload, which `merge` carries onto the IR and `verify` cross-checks. It owns **count + position only — never a diameter** (numbers stay OCR's).

The detector: grayscale → `medianBlur` → `HoughCircles` → **candidate verification** → **concentric
dedup**. Design invariants:

- **Every spatial threshold is a fraction of the image short side** (resolution-independent: a 960 px
  sketch and a 3000 px scan behave identically). No absolute pixel constant anywhere.
- **Candidate verification** (`_verify_candidates`, `FACTORY_CIRCLE_VERIFY=1`): distance-transform the
  edge map, sample `VERIFY_SAMPLES=36` points around each candidate ring, keep it only if
  `SUPPORT_MIN=0.8` of them sit within `TOL_R_FRAC·radius` of a real edge. A real hole has a full ring;
  a phantom Hough vote from crossing dimension lines does not. **This — not threshold tuning — is the
  robustness fix** (edge-density-adaptive thresholds were built and refuted; a stricter gradient-radial
  variant was built and refuted on real anti-aliased rings).
- **Concentric dedup** (`_merge_concentric`): a bore + its Ø-callout ring + a counterbore share a centre
  → ONE feature (largest radius kept). Turns raw Hough's 2–16× over-count into ~1×.
- **Graceful degradation:** OpenCV absent → `available=False` → the pipeline keeps the VLM count. Purely
  additive; cannot break a deploy.

Comparable-count trick: both `_cv_circle_count` and `_ir_feature_count` count *holes + circle entities*,
and the CV detector counts an outer profile ring as one circle — so a correct disk (outer + hole) reads 2
on both sides and never trips the underfit gate.

### Layer 4 — Vision VLM extraction (`vision/extract_sketch.py::extract_sketch_ir`)

Model-swappable via `FACTORY_VISION_BACKEND` / `FACTORY_VISION_MODEL` (gemma default lane; genie / ernie /
qwen9b eval lanes route to their own servers). The live path is a **one-shot** call — the "understand-first
EUD" multi-step path is **OFF** (`FACTORY_EUD=0`, A/B-rejected, §8).

- **System prompt** = the `cad_extraction` skill (a drawing-reading playbook) with an embedded fallback.
  It hard-codes the TRUST rules into the model: *read labeled dimensions only, never invent; ignore
  title-block/business numbers; fuse multiple views into ONE 3D part; use revolve+polygon for shafts;
  every `4-ø7` callout means that many holes — never collapse a pattern into one circle; return clarify
  instead of a generic rectangle if you can't identify the profile.*
- **Output discipline.** `response_format:{json_object}`, `reasoning_effort:none`,
  `enable_thinking:false`. On this llama.cpp build json_object is *not* grammar-enforced, so the 26B's
  chain-of-thought can leak into content and burn the whole token budget (`finish=length`) — thinking is
  disabled so it emits compact JSON directly. `cache_prompt:false` opts out of the KV-checkpoint path
  that crashes Gemma's sliding-window KV on large multi-image payloads.
- **`_normalize_vision_ir`** — the load-bearing coercion layer. Vision models emit *near*-SketchIR with
  loose conventions; this coerces all of it into the strict schema so a geometrically-correct extraction
  is never silently discarded to the OCR-only fallback: `type`→`kind` discriminators, `points`→corner/w/h
  for rects, **entity-geometry backfill from the model's own `dimensions[]`** (bare `{"id":"plate"}` gets
  its width/height from the linears targeting it), incomplete arcs dropped (a bad fillet arc used to kill
  the whole IR), holes without a position **distributed evenly on the plate midline + a `hole_position`
  clarify** (never silently dropped), duplicate circle-outlines of declared holes removed, and inner
  rects promoted to `rect_cutout` features.
- **Failure handling.** Empty response / truncation → an explicit `vision_*` failure that routes to
  **operator clarify** — NOT the OCR-only disk fallback that once silently shipped a wrong part.
  Multi-page HTTP failure retries page-1 alone. There is also a guided `extract_sketch_ir_redo` (second
  pass with the verify report + critique) available to the QA loop.

### Layer 5 — Merge (`kernel/factory_kernel/merge.py::merge_sketch_ir`)

Where **OCR overrides the model on every number.** Doctrine: OCR owns labeled *numbers*; vision owns
*topology*. OCR wins on numeric conflicts when the label is explicit (φ, R, t=, mm, in). Steps:

- **`parse_ocr_dimensions`** — labeled dims via JA+EN regex: diameter (φ/Φ/ø/直径/DIA), radius (R/半径),
  thickness (t=/厚/板厚 — with guards so `Height: 340` never becomes a 340 mm-thick "sheet"), material
  gauges (`SPHC 3.2t`, `SUS304 1.6ｔ`), linears with units, W×H plate callouts.
- **`best_sheet_thickness` / `harvest_sheet_thickness`** — prefer material-gauge callouts, then small
  plausible `t=` values (clamped 0.2–50 mm); a last-resort text scan. This closed the "hopper→cube" bug
  (a misread outline dim becoming the extrude thickness).
- **`_apply_ocr_to_ir`** — rect W/H from the two largest distinct linears; hole/circle Ø from the
  smallest plausible φ (spacing numbers must not become diameters; missing hole but φ found → inject a
  centred hole); extrude height from the sheet gauge (formed/polygon profiles exempt — their height is
  bracket width).
- **`sanitize_plate_extrude`** — clamp a flat-plate extrude to the sheet gauge; if the extrude ≈ outline
  W or H it's the block bug → clamp (to the gauge, or a conservative 3 mm if no gauge).
- **`ensure_plate_extrude`** — *create* an extrude from the OCR gauge when a rect profile has none
  (idempotent; skips formed parts; **no gauge → no op**, verify then clarifies).
- **`flag_fabricated_extrude`** (the **Fabrication Guard**, `FACTORY_FABRICATION_GUARD=1`) — a flat-plate
  thickness is *confirmed* iff a sheet gauge is harvestable **or** the exact height appears among the OCR
  number tokens. A height backed by neither was invented by the VLM → tag
  `metadata["fabricated_dimensions"]=["thickness"]` → verify raises `synthetic_dimension` (hard). Formed
  solids (polygon/revolve) are exempt.
- **CV passthrough** — copies `cv_circle_count` / `cv_circles` from the ingest metadata onto the IR so
  verify can cross-check.

### Layer 6 — Verify (`kernel/factory_kernel/verify.py::verify_sketch_ir`)

The deterministic gate wall. Returns `VerifyReport(ok, part_family, issues[], score)`; `ok` iff no
`error`-severity issue. `operator_confirmed` records human review but **never** authorizes missing
geometry. The gates (hard = blocks to `needs_clarify`):

| Gate | Fires when | Severity |
|---|---|---|
| `invalid_ir` | SketchIR fails re-validation | hard |
| `synthetic_dimension` | `metadata.fabricated_dimensions` present (Fabrication Guard) | hard |
| `topology_mismatch` | part reads as shaft but modeled as flat plate (no revolve) | hard |
| `ocr_underfit` | OCR found ≥5 dims but the model captured <2 | hard |
| **`feature_count_underfit`** | `actual + 1 < max(OCR multi-hole callouts, CV circle count)` | hard |
| `dimension_mismatch` | tolerance rows disagree with resolved geometry (advisory only on formed profiles) | hard/warn |
| `emit_empty` / `emit_failed` / `manufacturing_emit_failed` | the SCAD / CadQuery / DXF emitters fail | hard |
| `degraded_shaft` / `degraded_flat_plate` / `degraded_disk` | vision degraded + a suspiciously trivial model | hard |
| `bend_geometry` | sheet-metal/bend keywords but a flat-plate model (no bend/formed profile) | hard |
| `multi_part_drawing` | ≥2 labeled parts on one sheet but ≤1 solid modeled | hard |
| `holes_off_plate` | hole centres outside the plate outline after normalization | hard |
| `complex_drawing` | slot/cutout keywords but no `rect_cutout` modeled | hard |

The **CV cross-check** is folded into `feature_count_underfit`: expected features =
`max(OCR multi-hole callouts, CV circle count)`; the single `+1` slack absorbs CV's ±1 taxonomy noise
(measured **0/72 false alarms** on the clean corpus). `infer_part_family` blends OCR keywords with IR
topology (plate vs shaft disambiguation: many diameters no longer force "shaft" when plate/panel wording
is present).

### Layer 6.5 — Clarify policy (`kernel/factory_kernel/clarify_policy.py`)

Decides whether a best-estimate CAD may still generate. **Soft** (advisory — a genius engineer emits a
best-estimate solid + a review note): `hole_position`, `hole_type`/`tap`, counterbore/countersink,
chamfer/fillet/corner_radius, radius_diameter, material/thickness/quantity/finish/tolerance, `*_note`.
**Hard** (STOP and ask — wrong part otherwise): the full `_HARD_CODES` set (bend, topology, degraded,
multi-part, feature-count, hole-pattern-unresolved, synthetic_dimension, source-pages-unread, …).
**Fail-closed:** an unknown/new code is treated as HARD unless it clearly maps to a soft stem.

### Layer 7 — QA reverify (`vision/factory_pipeline.py::_run_reverify_pass`)

After a clean verify, a **26B QA pass** (`FACTORY_QA_URL`, default the genius on `:8003`). For complex
multi-page drawings this becomes a **task-plan reverify** (`brief_task_reverify_with_qa` with handwriting
annotation extraction + task tracking); otherwise `qa_reverify`. It only ever adds **soft notes** — it
never blocks a job (a post-answer verifier that could *rewrite* was measured net-negative and is not the
design). Results are stamped into `metadata.qa_reverify`. A CAD-J reflection bundle
(`_stamp_cad_j`) is also attached for the review surface.

### Layer 8 — Deterministic CAD (`emit_openscad` / `emit_cadquery` / `emit_dxf` → render/compile)

**Never model-emitted CAD.** The solid is built from the *verified* SketchIR by deterministic emitters:

- **`emit_openscad`** → `.scad` → render sidecar `:8421` → STL + PNG preview.
- **`emit_cadquery`** → parametric CadQuery Python (`resolve(ir)` → variables + a `build()` function) →
  compile sidecar `:8422` → **STEP** (`schema='AP242'` with a fail-soft fallback to the default STEP
  export) + **DXF** (top face) + **geometry metrics** (`volume_mm3`, `bounds_mm`). It handles every op:
  `extrude` (rect / circle / polygon profile, with holes drilled on `>Z` and cutouts `cutBlind`),
  `revolve` (polygon half-profile), `sheet_bend` (two boxed legs unioned), `loft` (hopper: outer minus
  inner shell), `sheet_tray` (bottom + four flanges).
- **`emit_dxf`** → 2D profile for the shop.

The compile sidecar's `geometry_metrics` (volume + bounds) is what the eval scores against the analytic
golden — this is how "the CAD is dimensionally correct" is *measured*, not asserted.

### The contract that ties it together — SketchIR v1 (`kernel/factory_kernel/ir.py`)

Strict Pydantic, discriminated unions, fail-closed. This is the single interface between every layer.

- **`entities[]`**: `rect` (corner/w/h) · `circle` (center/diameter) · `polygon` (≥3 points) · `line` · `arc`.
- **`dimensions[]`**: `linear` · `diameter` · `radius` (value + `target` entity ref).
- **`features[]`**: `hole` (center/diameter) · `rect_cutout` (window/slot).
- **`ops[]`**: `extrude` · `revolve` · `sheet_bend` · `loft` · `sheet_tray`.
- Plus `annotations[]` (handwriting/notes/corrections), `parts[]` (+ `selected_part_id`, multi-part
  sheets), `views[]` (cross-view provenance), `clarify[]`, `metadata{}`.
- **Validators:** unique entity ids; every op `profile` (and loft `top_profile`) must reference a real
  entity; positive hole diameters; `selected_part_id` ∈ parts; view entity refs must exist.
- **`parse_sketch_ir`** scrubs non-positive geometry into *clarifies* (not a hard failure): a
  diameter-less hole → `hole_diameter` clarify (the "OCR owns numbers" boundary — a hole with no
  readable number is flagged, never emitted). No entities → `no_entities`.

---

## 3. The TRUST model — who owns what (the load-bearing invariant)

Every design decision above follows from one split. Violating it is the failure the whole pipeline
exists to prevent: a wrong quote to a customer.

| Concern | Owner | Why |
|---|---|---|
| **Numbers** — every dim, Ø, thickness, tolerance | **OCR** | deterministic; cannot hallucinate. A VLM *can* invent a plausible wrong number (measured: `90°`→`"1234567890"`, `Ø24`→`"SCHÖN"`). |
| **Topology** — how many circles/holes, where | **CV detection** (+ VLM) | a count/position is geometry, not a quote-driving number; deterministic Hough is near-perfect on clean line-art. |
| **Semantics** — what the part is, which circles form a pattern | **VLM** | the model's genuine strength: understanding, not measuring. |
| **Patterns from stated pitch/PCD** | **constraint graph** | deterministic geometry reasoning. |
| **The solid** — SketchIR → STEP/STL | **deterministic CAD** | never model-emitted; a correct IR always builds correct CAD (measured, §4). |
| **The final say** | **verify + human** | on any uncertainty the pipeline CLARIFIES — it never fabricates a filler value. |

**Three absolute rules, enforced in code:**
1. **OCR is the only authority for numbers.** The VLM never supplies a number that reaches the CAD.
2. **Never fabricate.** Unknown value → clarify, not an invented number (the Fabrication Guard).
3. **Never silently drop an uncertain feature.** Unknown hole diameter → clarify, not a deleted hole.

---

## 4. Benchmarks — the full story

There are **three** measurement surfaces. They answer different questions; conflating them is the main
way this project's numbers get misread.

### 4.1 The v2 benchmark suite (`benchmark/`, `shinrai_bench`)

A production QA framework (not an ML research bench) built to fix the v1 eval's flaws: **infra ≠ model**
failure attribution (7 typed statuses — `PASS` / `MODEL_ERROR` / `JSON_ERROR` / `OCR_ERROR` /
`INFRA_ERROR` / `TIMEOUT` / `SKIPPED`), reproducible experiment dirs (config + git + env + per-sample
JSONL, never `/tmp`), a dataset registry, a metric registry, and a release gate. A timeout is now its own
headline rate, **excluded from accuracy** — a slow GPU no longer looks like a bad model. Metrics:
`eud_facets`, `geometry_prf` (pooled P/R/F1), `pipeline_outcome` (geometry-OK), and **`geometry_honesty`**
(false-ready detection — a "ready" job with wrong geometry is a release blocker).

### 4.2 Internal synthetic corpus — has golden geometry, so `geometry_ok` *is* measurable

Latest graded run — **`VERIFY-synth72`, 2026-07-18, 72 synthetic drawings** (tiers: 36 easy / 24
standard / 12 complex), **GATE: PASS**:

| Metric | Result |
|---|---|
| Model success (model-attributable) | **100.0%** · infra 0.0% · timeout 0.0% · valid JSON 100% |
| `eud_facets` overall facet accuracy | **97.0%** (468 facets) |
| `geometry_prf` macro-F1 | **0.948** |
| `pipeline_outcome` **geometry-OK** | **81.9%** (59/72 ok, 13 wrong) |
| per-facet | units 100 · view 100 · entity_kinds 100 · entity_count 100 · **hole_count 75** · dims 95.8 · primary_op 97.2 |
| per-feature F1 | entity_kinds 1.000 · holes 0.848 (P .955 / R .762) · dims 0.971 · extrude 0.972 |
| latency (per sample) | avg ~15.7 s · p95 ~16.9 s |

The `PIPELINE.md` summary reports the same corpus split as **clean vs degraded** (poor scans):
`geometry_ok` **86.1% clean / 79.2% degraded**; facet 97.4 / 96.6; hole_count 83.3 both.

> ⚠ These are **clean, self-generated drawings of the shapes the pipeline supports.** They prove the
> pipeline and CAD are **sound**; they do **not** predict production on real drawings. `hole_count 75%`
> is the honest weak facet (the holes P/R gap — the VLM still under-enumerates patterns).

### 4.3 External real corpus — ParaCAD, 100 real industrial drawings (Apache-2.0)

Real drawings, so honesty/robustness *are* measurable — but there is **no golden geometry** to score
`geometry_ok` against.

| Metric | Result | Reading |
|---|---|---|
| **Circle detection** | **92% found** (raw model: 32%) | real, ~3× gain — the CV backstop working |
| Exact circle count | 57% (52% without candidate verification) · ±1.1 | taxonomy-limited (primitive GT vs our feature count) |
| **Silent wrong claims** | **1/100** (was 15 before the guards) | fails safe |
| Clarifies (asks the operator) | 98/100 | fails safe |
| Under-enumeration caught | 10/100 | real catches (e.g. flange `0037`: CV 11 vs modeled 5) |
| Infra / crashes | 0/100 | reliable |
| **`geometry_ok`** | **NOT measurable** | 2D drawings, no golden — the honest gap |

### 4.4 CAD engine + OCR + RAG (measured components)

From the consolidated eval history (`factory_eval_results.md`; vision numbers used `gemma3:12b` as a
**stand-in floor** for the 26B):

- **Deterministic CAD is solid:** 14/14 goldens emit SCAD + CadQuery + DXF, render a valid STL, compile
  a valid STEP; **9/9 dimensionally correct** (bbox ±2%, volume ±5% vs analytic golden). Known minor:
  AP242 export falls back to AP214 (valid, manufacturable STEP; wrong schema tag).
- **OCR:** clean synthetic dimension recall **93%** (13/14); rotated real crops **14%** (the hard tail
  — angles, tolerances, threads). PaddleOCR is strong on clean axis-aligned print, weak on rotated/fax.
- **RAG reference lane:** top-1 / top-3 **100% / 100%** on 8 labeled queries (a *ceiling* — small
  near-paraphrase seed set); namespace isolation verified (foreign tenant → 0 rows).

### 4.5 The EUD journey (why "understand-first" is OFF)

A large arc of work built an **understand-first EUD** front-end (image → structured understanding →
SketchIR, multi-pass, constraint-bridge, engineering-annotation enrichment). The honest measured result:

- On the small 14-set *with OCR* it **matched** the one-shot baseline (80.3% = 80.3%) and was better on
  structured topology (entity kinds/count 79 vs 57).
- On the larger **72-set** the single-pass EUD scored **47.6%** (the 14-set 80.3% was optimistic).
- End-to-end, turning EUD **on** collapsed geometry_ok **86.1% → 18.3%** with ~30% empty outputs.

**Verdict: `FACTORY_EUD=0` (off).** The one-shot extract + deterministic merge/verify is the shipped
path. The EUD lessons that *were* kept: OCR owns numbers (never the model), deterministic annotation
extraction (material/tolerance from OCR: 0% → 100%), and preserve-uncertain-features.

### 4.6 What was tried and REJECTED (measured, not shipped)

| Approach | Verdict | Why |
|---|---|---|
| Understand-first EUD (`FACTORY_EUD=1`) | **rejected** | 86.1% → 18.3% geometry_ok; 30% empty |
| OCR upscale floor (`SHINRAI_OCR_MIN_SIDE`) | **rejected** | +30pt OCR text recall, **zero** end-to-end gain; broke bbox space |
| Edge-density-adaptive circle threshold | **rejected** | no setting good on both thin + busy drawings |
| Gradient-radial circle verification | **rejected** | +17pt synthetic, **−12pt real** (real anti-aliased rings aren't cleanly radial) |
| CV-hole injection (auto-place missed holes) | **not built** | needs CV exact-count >57%; at 57% it would inject wrong counts → regress |
| Post-answer reflexion verifier (rewrite) | **rejected** | measured net-negative; QA stays advisory-only |
| VLM owns bboxes/citations | **rejected** | IoU≈0 on our llama.cpp stack; breaks the TRUST rectangle |

---

## 5. Configuration reference (running defaults)

| Flag | Default | Meaning |
|---|---|---|
| `FACTORY_PIPELINE_MODE` | `pipeline_a` | Pipeline A runs first; `fugu_legacy` skips it |
| `FACTORY_PIPELINE_A_MIN_CONF` | `0.72` | Pipeline-A finalize gate (rarely met on real → VLM fallback) |
| `FACTORY_VISION_BACKEND` / `FACTORY_VISION_MODEL` | `gemma` / (per deploy) | the understanding model + lane |
| `FACTORY_VISION_THINKING` | `0` | keep thinking OFF (json_object isn't grammar-enforced on this build) |
| `FACTORY_EUD` | `0` | understand-first path — **A/B-rejected, keep off** |
| `FACTORY_CV_DETECT` | `1` | deterministic circle detection + the cross-check |
| `FACTORY_CIRCLE_VERIFY` | `1` | candidate edge-support verification |
| `FACTORY_CIRCLE_ACC_THRESH` | `150` | Hough accumulator (the measured knee) |
| `FACTORY_FABRICATION_GUARD` | `1` | flag OCR-unconfirmed thickness → clarify |
| `FACTORY_CAD_J_REPAIR` | `1` | OCR-grounded best-estimate repair before clarify |
| `FACTORY_QA_REQUIRED` | `1` | 26B QA reverify required (advisory notes only) |
| `SHINRAI_OCR_MIN_SIDE` | `0` | OCR upscale floor — **A/B-rejected, keep off** |
| `FACTORY_PIPELINE_TIMEOUT` | `1800` | per-job budget (BE + FE poll 1,800,000 ms) |

Ports: model `:8003` · OCR `:8829` · ingest `:8209` · API `:8420` · render `:8421` · compile `:8422`.

---

## 6. What's proven vs unproven — the honest maturity

**Proven (measured on real drawings):**
- It **fails safe** — 1/100 silent wrong claims; 98/100 it asks the operator.
- It **catches its own mistakes** — fabricated dimensions (15 → ~1), under-counted holes (10/100).
- It **reads geometry ~3× better** than the raw model (32% → 92% circle detection).
- It is **reliable** — 0 crashes on 100 real drawings; 0 infra failures on the 72-set.
- The **deterministic CAD is dimensionally correct** where analytically checkable (9/9 bbox + volume).

**Unproven (cannot yet be measured):**
- **Does it output correct CAD from a *hard real* drawing?** Unknown — real drawings here have no ground
  truth, and on hard drawings the pipeline mostly *clarifies* rather than *generates*.

**Bottom line:** a genuinely good, safe **assistant** today; **not** a proven **autonomous CAD
generator** for complex real drawings. Quoting the 86.1% (or 81.9%) as production accuracy misreads a
clean-synthetic number.

---

## 7. What's next — each step gated on the one before

1. **Lift CV exact-count precision** past 57% on real drawings (the over-detection on cluttered
   drawings). Two single-filter attempts were refuted; the honest finding is this needs a **real
   labelled corpus** to tune against, because synthetic proxies mislead.
2. **Hole injection** (auto-place missed holes: position from CV, diameter from OCR) becomes safe only
   *after* (1) — at 57% precision it would inject wrong counts and regress `geometry_ok`.
3. **Real-drawing `geometry_ok`** can only be *validated* with a labelled real corpus (the customer
   `ai-test-data`, which is WS-only and needs a human to confirm labels).

Every link is blocked on the same thing: **real drawings with known-correct answers.** No amount of
further code removes that requirement — and shipping past it would be the metric-gaming this project has
repeatedly caught.

---

## 8. File map

| File | Role |
|---|---|
| `api/main.py` | job service `:8420` — lifecycle + server-derived readiness + IDOR wall |
| `vision/factory_pipeline.py` | the orchestrator (`run_factory_fugu_pipeline`) + `_stamp_cv_circles` |
| `vision/dispatch.py` | input classifier (drawing / vector-pdf / photo / unknown) |
| `vision/pipeline_a.py` | deterministic parse → constraint graph → IR → confidence gate |
| `vision/engineering_parser/` | deterministic drawing parse (lines, dims, part family, bend, title block) |
| `vision/engineering_parser/circles.py` | deterministic circle detection + candidate verification |
| `vision/extract_sketch.py` | the one-shot VLM extraction + `_normalize_vision_ir` coercion |
| `kernel/factory_kernel/ir.py` | SketchIR v1 schema (the contract) + fail-closed parse |
| `kernel/factory_kernel/constraint_graph.py` | nodes/edges + per-family confidence |
| `kernel/factory_kernel/ir_from_constraints.py` | deterministic IR synthesis per part family |
| `kernel/factory_kernel/hole_pattern.py` | evidence-grounded hole-pattern parse + `solve_hole_centers` |
| `kernel/factory_kernel/merge.py` | OCR override + thickness harvest + Fabrication Guard + CV passthrough |
| `kernel/factory_kernel/verify.py` | deterministic gates + CV cross-check + clarify routing |
| `kernel/factory_kernel/clarify_policy.py` | soft vs hard clarify (fail-closed) |
| `kernel/factory_kernel/qa_drawing.py` | Pipeline-A OCR↔IR parity gate |
| `kernel/factory_kernel/emit_{openscad,cadquery,dxf}.py` | deterministic CAD emitters |
| `compile/` · `render/` | STEP/DXF/metrics `:8422` · STL/PNG `:8421` |
| `benchmark/` | the v2 evaluation suite (failure attribution, experiments, reports, release gate) |
| `docs/PIPELINE.md` · `docs/CV-DETECTION-PIPELINE.md` · `docs/factory_eval_results.md` | summary · CV layer · full measurement history |

---

## 9. Run / reproduce

```bash
# services: model :8003 · OCR :8829 · ingest :8209 · render :8421 · compile :8422
export FACTORY_GENIUS_URL=http://127.0.0.1:8003/v1 \
       FACTORY_VISION_BACKEND=gemma \
       FACTORY_CV_DETECT=1 FACTORY_FABRICATION_GUARD=1        # shipped defaults

# one drawing end-to-end
uv --project api run python - <<'PY'
import asyncio, sys; sys.path[:0]=['vision','kernel']
from factory_pipeline import run_factory_fugu_pipeline
r = asyncio.run(run_factory_fugu_pipeline(
    __import__('pathlib').Path('drawing.png'),
    tenant_id='eval', product='factory', ingest_url='http://127.0.0.1:8209'))
ir = r.ir.model_dump() if r.ir else {}
print('ok=', r.ok, 'clarify=', [c['code'] for c in (ir.get('clarify') or [])],
      'cv_circles=', (ir.get('metadata') or {}).get('cv_circle_count'))
PY

# the graded v2 benchmark (needs FACTORY_SYNTH_CORPUS = a gen_synth_corpus.py dir)
cd benchmark && uv --project ../api run --with pyyaml --with httpx \
  python -m shinrai_bench run --mode vision_eud --model local_vl --only synth_sketch --name run1
```

**Local gates:** kernel 119 · vision 59 · detector 6 offline tests · mkdocs strict clean.

---

## Appendix A — SketchIR v1: full schema reference

SketchIR is the canonical intermediate representation — the single contract every layer reads and
writes. Source of truth: Pydantic models in `kernel/factory_kernel/ir.py`; JSON Schema mirror:
`docs/sketchir-v1.schema.json`. Strict, discriminated-union, **fail-closed** (invalid input becomes a
clarify, never a silent wrong shape).

### Root object

| Field | Type | Notes |
|---|---|---|
| `units` | `"mm" \| "in"` | default `mm` |
| `view` | `"front" \| "top" \| "side" \| "unknown"` | default `front` |
| `entities[]` | Entity (discriminated on `kind`) | the 2D geometry primitives — **≥1 required** or `no_entities` clarify |
| `dimensions[]` | Dimension (discriminated on `type`) | labeled constraints referencing entities |
| `features[]` | Feature (discriminated on `kind`) | holes / cutouts subtracted from the profile |
| `ops[]` | Op (discriminated on `kind`) | the solid-forming operations |
| `annotations[]` | SketchAnnotation | non-geometry text layer (handwriting/notes/corrections) |
| `parts[]` + `selected_part_id` | PartCandidate | multi-part-sheet catalog + the chosen part |
| `views[]` | SourceView | cross-view provenance (page/bbox/entity fusion) |
| `clarify[]` | ClarifyItem | human-needed questions (`code`, `message_en`, `message_ja`) |
| `metadata{}` | object | free-form: `ocr_text`, `verify_report`, `fabricated_dimensions`, `cv_circle_count`, `fugu`, … |

### Entities (`entities[]`, discriminated on `kind`)

| kind | fields | used for |
|---|---|---|
| `rect` | `id`, `corner [x,y]`, `width>0`, `height>0` | plates, panels, tray/hopper faces |
| `circle` | `id`, `center [x,y]`, `diameter>0` | disks, profile outlines |
| `polygon` | `id`, `points [[x,y]…] (≥3)` | shaft half-profiles, L-profiles, formed sections |
| `line` | `id`, `start`, `end` | construction/reference geometry |
| `arc` | `id`, `center`, `radius>0`, `start_angle`, `end_angle` (deg) | filleted edges (incomplete arcs are dropped, not fatal) |

### Dimensions (`dimensions[]`, discriminated on `type`)

| type | fields | notes |
|---|---|---|
| `linear` | `id`, `value>0`, `target` (e.g. `plate.w`, `plate.h`, `.t`, `.extrude`) | widths, heights, lengths, thickness |
| `diameter` | `id`, `value>0`, `target` (circle/hole id) | φ callouts |
| `radius` | `id`, `value>0`, `target` | R callouts |

### Features (`features[]`, discriminated on `kind`)

| kind | fields | notes |
|---|---|---|
| `hole` | `id`, `center [x,y]`, `diameter>0` | a diameter-less hole is scrubbed → `hole_diameter` clarify |
| `rect_cutout` | `id`, `corner`, `width>0`, `height>0` | window/slot subtracted from the plate |

### Ops (`ops[]`, discriminated on `kind`) — the solid-forming operations

| kind | fields | builds |
|---|---|---|
| `extrude` | `profile`, `height>0` | a prismatic plate/disk (holes drilled, cutouts cut) |
| `revolve` | `profile` (polygon), `angle≤360` | a turned shaft / stepped cylinder |
| `sheet_bend` | `profile`, `angle_deg≤180`, `radius`, `axis`, `thickness?`, `length?`, `leg_a?`, `leg_b?` | an L-bracket / formed sheet-metal bend |
| `loft` | `profile`, `top_profile`, `height`, `thickness` | a hopper / transition (outer minus inner shell) |
| `sheet_tray` | `profile`, `wall_height`, `thickness`, `radius` | an open tray (bottom + 4 formed flanges) |

### Validators (fail-closed guarantees)

- Entity ids are unique.
- Every op `profile` (and loft `top_profile`) must reference a real entity.
- Hole diameters must be positive.
- `selected_part_id` (if set) must exist in `parts[]`; every `views[].entity_ids` must exist.
- `parse_sketch_ir` scrubs non-positive geometry into **clarifies** (never a hard crash), and adds
  `no_entities` / `extrude_height` clarifies where required fields are missing.

### Worked example (a plate with one hole)

```json
{
  "units": "mm",
  "view": "front",
  "entities": [{ "kind": "rect", "id": "plate", "corner": [0,0], "width": 120, "height": 80 }],
  "dimensions": [
    { "type": "linear",   "id": "d_w",       "value": 120, "target": "plate.w" },
    { "type": "linear",   "id": "d_h",       "value": 80,  "target": "plate.h" },
    { "type": "diameter", "id": "d_hole",    "value": 10,  "target": "h1" }
  ],
  "features": [{ "kind": "hole", "id": "h1", "center": [60,40], "diameter": 10 }],
  "ops":      [{ "kind": "extrude", "profile": "plate", "height": 3.2 }],
  "clarify":  [],
  "metadata": { "sheet_thickness_mm": 3.2, "cv_circle_count": 1, "hybrid": true }
}
```

---

## Appendix B — EUD (understand-first front-end): architecture & status

**EUD = Engineering Understanding Document.** It is a *real, wired* alternative vision front-end —
gated **OFF by default** (`FACTORY_EUD=0`) after being measured net-negative end-to-end (§4.5). It is
documented here in full because it is the "understand-first" architecture the roadmap keeps referring
to, and several of its lessons are baked into the shipped path. Source: `vision/eud.py`,
`vision/extract_eud.py`, `vision/eud_to_sketchir.py`, `vision/skills/engineering_understanding.md`;
gate in `factory_pipeline.py`.

### The problem it addresses

The one-shot path asks the VLM to do two very different jobs in a single call: **understand** (what is
this drawing, how many views, which numbers are printed vs handwritten, what's uncertain) *and*
**formalize** (emit strict schema-valid geometry with coordinates and ops). When one call owns both, an
error in either half poisons the whole output, and the model has no place to say "I understand this but
I'm unsure about that."

### The two-stage architecture

```
 drawing image(s) ─┐
 OCR markdown ─────┤                                  TRUST BOUNDARY
 GBrain context ───┤   ┌────────────────────┐   ┌──────────────────────┐
 previous page ────┼──▶│ extract_eud (VLM)  │──▶│ eud_to_sketchir      │──▶ SketchIR ─▶ merge ─▶ verify ─▶ emit
 title block ──────┤   │ multi-source → EUD │   │ EUD → strict IR dict │        (existing pipeline, UNCHANGED)
 revision notes ───┘   └────────────────────┘   └──────────────────────┘
                          AI-stage only,             deterministic,
                          rich + lenient             strict + fail-closed
```

- **Stage 1 — `extract_eud` (AI only, lenient).** Feeds the VLM everything known about the drawing —
  image(s) plus trust-scoped context blocks (OCR = authoritative for printed numbers; GBrain = reference
  only; previous page = fuse into one part), each length-capped. `parse_eud` **never raises** — a
  malformed payload degrades to a low-confidence document with an ambiguity note.
- **Stage 2 — `eud_to_sketchir` (deterministic, the trust boundary).** The EUD never crosses into
  deterministic code as-is; this converter turns it into a strict SketchIR dict, running entities through
  the *same* `_normalize_vision_ir` coercion the one-shot path uses. From its output onward the pipeline
  is byte-for-byte the shipped merge → verify → emit.

### What the EUD document carries (understanding, not final geometry)

`document_type`, `units`, `part_family`, `material`; `views[]` (each detected view + role + confidence);
`geometry` (topology proposals, **not** authoritative numbers); `dimensions[]` (each tagged
`source: printed | handwritten` — a pen edit is *intent*, never a silent rewrite);
`handwritten_notes[]` (parsed into structured ops: `modify_dimension`, `mirror`, `chamfer`, `drill`,
`ignore_revision`, …); `annotations[]`, `revision_notes[]`, `title_block`; **`feature_confidence[]`**
(per-feature — a bad scan lowers only the affected features) + a global `confidence`; and
`ambiguities[]` (carried forward as clarify items).

### Trust invariants preserved across the boundary

- **OCR owns numbers** — only the model's *readings* cross; `merge.py` lets explicit OCR labels win. A
  handwritten measurement change becomes a review-blocking `dimension_conflict` clarify, never a
  silent overwrite.
- **Vision owns topology only** — no fabricated geometry; thickness→`extrude` only with a real reading,
  shaft→`revolve` only with a polygon profile; `verify.py` remains the sole readiness authority.

### Variants built (all gated, all default OFF)

- **Multi-pass** (`FACTORY_EUD_MULTIPASS`): views → geometry → dimensions → handwriting →
  *deterministic* assemble. Lifted `hole_count` 75→100% and `primary_op` 50→60% at **4× the VLM calls**.
- **Constraint bridge** (`FACTORY_EUD_CONSTRAINTS`): routes the EUD's family+dims through
  `build_constraint_graph → ir_from_constraints` (the same solver Pipeline A uses).
- **Engineering-annotation enricher** — deterministic OCR extraction of material/tolerance/intent
  (material 0→100%, tolerance 0→100%, intent 0→58%). **This lesson shipped** into the live path.

### Why it's OFF (the measured verdict)

| Measurement | Result |
|---|---|
| 14-set, with OCR, EUD vs one-shot | **tied overall** (80.3% = 80.3%); EUD better on topology (kinds/count 79 vs 57) |
| 72-set, single-pass EUD, with OCR | **47.6%** (the 14-set 80.3% was optimistic) |
| End-to-end geometry_ok with EUD **on** | **86.1% → 18.3%**, ~30% empty outputs |

**Verdict: `FACTORY_EUD=0`.** The one-shot extract + deterministic merge/verify is the shipped path;
the EUD stays as a measured, reversible research branch, and its durable lessons (OCR-owns-numbers,
deterministic annotation extraction, per-feature confidence, preserve-uncertain-features) live in the
production pipeline.

> **Bug lesson kept for posterity — the null-collapse.** The VLM reasonably emits `"title_block": null`
> on a sketch with no title block, but the field was non-nullable, so `model_validate` raised and the
> *entire* rich understanding collapsed to a 5-field salvage stub. Fix: a `mode="before"` validator that
> drops `null` for any defaulted field and strips `null` list elements — one empty section can no longer
> nuke a good understanding.
