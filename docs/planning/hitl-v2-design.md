---
title: SHINRAI Factory v2 — HITL Engineering Drawing Assistant (master design)
tags:
  - factory
  - architecture
  - planning
  - hitl
  - design
---

# SHINRAI Factory v2 — HITL Engineering Drawing Assistant

**Date:** 2026-07-22 · **Status:** adopted design · supersedes the autonomous
drawing→CAD objective · evidence base: [X-006/X-007](../evaluation/experiments-2026-07-22.md),
[VLM comparison](../evaluation/vlm-comparison-2026-07-22.md),
[decision record](decision-2026-07-22-vlm-adoption.md).

**The pivot in one sentence:** the AI proposes, the engineer validates, and CAD is
generated only from validated engineering data.

Why the evidence supports this product (not re-argued below):
Qwen3.5-9B is the adopted extraction model (golden macro-F1 0.92–0.99); remaining
limits are **pipeline-dominated** (~60 % extraction-logic/doc-lane vs ~14 % model);
even the best arm needs 1.3 edits/drawing on clean input and ~5.4 proxy-edits on
real scans — which is a *strong assistant* and a *weak autonomous pipeline*. The
zero-false-validated discipline (0 in every arm) is the trust asset the HITL
product is built on.

---

## 1 · System architecture

Principle: **reorganize, don't rewrite.** Every stage below names the component
that already exists and what is added. Nothing working is removed; the autonomous
path becomes the proposal engine inside the assisted product.

| Stage | Owner (existing) | What is added for v2 |
|---|---|---|
| 1 Document Understanding | ingest + `factory_ocr.py` doc lanes (`qwen9b` / `pixelrag` / UOCR) + `document_context.py` | per-field confidence + page refs persisted; OCR text becomes an *editable* store, not a transient payload |
| 2 Vision Understanding | `extract_sketch.py` / `extract_eud.py` (Qwen lane) + `_normalize_vision_ir` (K-027 rescues in) | per-prediction confidence, source page, location, short reasoning captured from the EUD pass |
| 3 Feature Extraction | `engineering_parser`, `constraint_graph`, `merge.py` (OCR owns labeled numbers · vision owns topology) | merge stamps **provenance + confidence + status="proposed"** on every element instead of discarding origin |
| 4 Engineering Assistant | jobs API `:8420` + `/factory/sketch` FE + clarify machinery | panel-shaped read model; clarifies become editable questions; warnings surfaced from verify instead of dead-ending |
| 5 Human Validation | `PATCH /jobs/{id}/ir` + `operator_confirmed` (exists, currently a soft-gate) | entity-level status transitions + append-only audit history; AI originals never overwritten |
| 6 Validated Engineering IR | SketchIR (`factory_kernel/ir.py`) | a `validation` overlay (§3); the **only** downstream contract |
| 7 CAD Generation | `emit_openscad` / `emit_cadquery` / DXF (deterministic, unchanged) | consumes validated IR only; refuses `proposed` geometry — no guessing, no fabricated positions (retires K-024 sites from this path) |

Cross-cutting invariants carried forward unchanged: TRUST law (VLM never owns bbox
coordinates), fail-closed verification, Edu⟂Corp⟂Factory separation, the moat
(validation here is the same approve-before-act doctrine applied upstream).

---

## 2 · Pipeline diagram

```mermaid
flowchart TD
    D[Engineering Drawing<br/>PDF / scan / photo] --> DL[Document Loader<br/>render + page order]
    DL --> OCR[OCR / Doc lane<br/>qwen9b · pixelrag · UOCR<br/>+ document_context fields]
    DL --> VLM[Vision Understanding<br/>Qwen3.5-9B · EUD prompt<br/>geometry · features · views · annotations]
    OCR --> FX[Engineering Feature Extraction<br/>merge: OCR owns numbers · vision owns topology<br/>every element: provenance + confidence + status=proposed]
    VLM --> FX
    FX --> VER[verify + clarify_policy<br/>consistency checks → warnings, not dead ends]
    VER --> EA[Engineering Assistant<br/>5 panels: Geometry · Dimensions · OCR · Manufacturing · Warnings]
    EA <--> HV[Human Review<br/>verify / modify / add / delete / reject<br/>append-only audit history]
    HV --> VIR[Validated Engineering IR<br/>the ONLY downstream contract]
    VIR --> CAD[CAD Generation<br/>OpenSCAD · CadQuery/STEP · DXF<br/>validated entities only — no inference]
    style VIR fill:#e8f5e9,stroke:#2e7d32
    style HV fill:#fff3e0,stroke:#ef6c00
```

---

## 3 · Engineering IR schema (v2)

**Design rule: additive overlay, not a new format.** SketchIR remains the geometry
contract (entities/dimensions/features/ops — every existing consumer keeps
working). v2 adds a parallel *envelope* keyed by element id. `ProposedEntity` and
`ValidatedEntity` are the same shape at two lifecycle stages — validation is a
status + audit transition, never a copy that can drift.

```jsonc
// EngineeringIR (v2 envelope around SketchIR)
{
  "sketch_ir": { /* unchanged SketchIR: units, view, entities[], dimensions[],
                    features[], ops[], parts[], clarify[] */ },

  "elements": {                       // one envelope per SketchIR element id
    "h1": {
      "id": "h1",
      "type": "hole",                 // rect|circle|slot|profile|polygon|arc|centerline|
                                      // hole|thread|countersink|counterbore|pocket|boss|
                                      // extrude|dimension|note|titleblock_field
      "status": "proposed",           // proposed → verified|modified|rejected|deleted ;
                                      // operator-created elements start as "added"
      "source": "vlm",                // ocr | vlm | cv | merge | operator
      "confidence": 0.78,             // producer-reported or lane default
      "page": 1,                      // source page (1-based)
      "location": {"bbox_px": [x0,y0,x1,y1], "page": 1},   // deterministic-extractor
                                      // coords only — TRUST law: never VLM-drawn
      "reasoning": "circle with φ20 callout at left web",  // short, optional
      "linked_dimensions": ["d_hole"],
      "linked_ocr": ["chunk_3:span_12-18"],
      "created_by": "pipeline@sha:80a058d",
      "modified_by": null,
      "history": [                    // append-only; the AI original is entry 0
        {"ts": "...", "actor": "pipeline", "action": "proposed",
         "value": { /* element snapshot */ }}
      ]
    }
  },

  "document": {                       // Stage-1 output, editable
    "pages": 3, "page_order": [1,2,3],
    "title_block": {"value": {...}, "confidence": 0.6, "page": 1},
    "drawing_number": {"value": "900-260624", "confidence": 0.9, "page": 1},
    "revision":       {"value": null, "confidence": 0.0, "page": null},
    "material":       {"value": "SPHC", "confidence": 0.85, "page": 1},
    "thickness_mm":   {"value": 3.2, "confidence": 0.9, "page": 1},
    "quantity":       {"value": 2, "confidence": 0.7, "page": 1},
    "notes": [{"text": "...", "page": 2, "confidence": 0.5}],
    "tolerances": [{"text": "±0.1", "target": "d_w", "page": 1}],
    "ocr_text": "...",               // full editable OCR, per-page spans kept
    "ocr_lane": "qwen9b|pixelrag|unlimited-ocr"
  },

  "validation": {
    "state": "in_review",             // extracted → in_review → validated
    "validated_by": null, "validated_at": null,
    "counts": {"proposed": 12, "verified": 0, "modified": 0,
               "rejected": 0, "added": 0, "deleted": 0}
  }
}
```

Rules:

- **Immutability of the proposal.** `history[0]` is the AI's original, never
  edited. Every operator action appends `{ts, actor, action, before→after}`.
- **Fabrication is never silent.** A value the pipeline guessed (midline hole
  rows, K-024 class) must carry `source:"merge"`, low confidence, and a warning —
  or, preferably, be left empty. Pre-filled fabrications anchor reviewers (worse
  than blanks).
- **Deleted ≠ removed.** Deleted/rejected elements stay in `elements` with their
  status; only the validated projection excludes them.
- **The validated projection** = `sketch_ir` filtered to elements whose status ∈
  {verified, modified, added}, with operator values substituted. This projection —
  and nothing else — feeds Stage 7.

---

## 4 · Engineering Assistant specification

The assistant is the product's primary interface: a review workspace, not a chat.
It renders the EngineeringIR as five panels beside the source page image (with
element→bbox highlight linking, same TRUST rectangles as Brain citations).

| Panel | Content (element types) | Operations |
|---|---|---|
| **1 Geometry** | outline/profile, rects, circles, slots, polygons, arcs, centerlines, holes/threads/counter*, pockets, bosses, extrudes — grouped by view | verify ✓ · edit geometry values · add · delete · **merge** (two circles → one hole) · **split** (multi-part: existing `/jobs/{id}/split`) |
| **2 Dimensions** | every `dimensions[]` entry + per-entity implicit dims, each linked to its target element and OCR span | edit value · retarget · add missing · delete phantom; conflicting values shown side-by-side (OCR vs VLM), one-tap pick |
| **3 OCR / Document** | material, thickness, revision, drawing number, quantity, general notes, full OCR text | inline edit; every edit re-runs `document_context` parsing live |
| **4 Manufacturing** | threads, surface finish, tolerances, heat treatment, machining notes (from EUD annotations + notes) | editable list; unknowns render as explicit empty fields, never invented |
| **5 Warnings** | verify/clarify output re-expressed as review items: low-confidence (< 0.6), conflicting dimensions (`dimension_mismatch`), missing geometry (`no_entities`), unreadable pages (`source_pages_unread`), off-plate holes, fabricated placements | each warning links to the element(s) it concerns; resolving the element clears the warning; warnings cannot be dismissed without an action |

Assistant behaviors:

- **Every clarify code maps to an answerable question with a typed input** — a
  code with no UI mapping is a bug (the historic "same clarify for every doc"
  failure). `hole_position` → position editor on the highlighted hole;
  `material_thickness` → numeric field in Panel 3; `multi_part_drawing` → the
  existing part catalog/select/split flow.
- **Confidence-ranked review agenda**: panels sort lowest-confidence first; the
  operator's attention goes where the model is least sure.
- **One-tap verify-all-above-threshold** for high-confidence elements (≥0.9),
  with per-element undo — the auto-accept metric measures exactly this surface.
- Chat (`/jobs/{id}/instruct`) stays as the free-form escape hatch; panel edits
  are the primary path.

---

## 5 · Human validation workflow

```mermaid
stateDiagram-v2
    [*] --> proposed : pipeline extracts
    proposed --> verified : operator confirms
    proposed --> modified : operator edits value
    proposed --> rejected : operator marks wrong
    proposed --> deleted  : operator removes
    [*] --> added : operator creates
    modified --> verified : (implicit — modified counts as validated)
    note right of rejected : element kept with status,\nexcluded from validated projection
```

- **Job-level state** (maps onto the existing readiness machine):
  `extracted` (= today's draft/needs_clarify) → `in_review` (assistant open) →
  `validated` (= today's quote_ready precondition; replaces `operator_confirmed`
  soft-gates). CAD export buttons enable only at `validated`.
- **Blocking rule:** a job cannot reach `validated` while any element is still
  `proposed` or any Panel-5 warning is unresolved. There is deliberately no
  "validate all remaining unseen" shortcut.
- **Audit:** every transition appends to `history`; the server stamps actor +
  timestamp. Nothing overwrites `history[0]` (the AI proposal), so
  per-drawing/per-element correction data accumulates automatically — this **is**
  the benchmark's human-metrics source (§8) and, later, training signal.
- **Re-extraction safety:** re-running the pipeline on a job with operator edits
  produces a NEW proposal set diffed against operator state; operator values win
  by default and conflicts land in Panel 5 (never silently clobbered — the
  Generate-design stale-report lesson).

---

## 6 · Backend implementation plan

All additive on the existing sidecar (`api/main.py`, `:8420`). No endpoint is
removed; the autonomous path keeps working behind the existing routes.

**New/extended modules** (in `projects/shinrai/factory/`):

| Module | Responsibility |
|---|---|
| `kernel/factory_kernel/engineering_ir.py` *(new)* | EngineeringIR envelope: element registry builder (from merge output), status transitions, history append, validated-projection function, JSON schema |
| `kernel/factory_kernel/merge.py` *(extend)* | stamp `source`/`confidence`/element ids for every produced element (it already knows origin; persist it) |
| `vision/extract_eud.py` *(extend)* | carry per-prediction confidence/page/reasoning into the envelope (fields the EUD pass already sees) |
| `api/validation.py` *(new)* | the Stage-5 endpoints below + audit persistence (same SQLite as jobs, append-only table `element_events`) |
| `compile/emit_*` *(guard)* | accept only the validated projection; assert no `proposed` element reaches emit (fail-closed) |

**Endpoints** (extending the existing jobs API):

```text
GET   /jobs/{id}/engineering-ir            full envelope (panel-shaped read model)
PATCH /jobs/{id}/elements/{eid}            {action: verify|modify|reject|delete, value?}
POST  /jobs/{id}/elements                  operator-added element (status=added)
POST  /jobs/{id}/elements/{eid}/merge      merge elements (e.g. duplicate circles)
POST  /jobs/{id}/validate                  job-level gate: all elements resolved → state=validated
GET   /jobs/{id}/audit                     full history (per element / per job)
POST  /jobs/{id}/reextract                 rerun pipeline → new proposals diffed vs operator state
```

Existing `PATCH /jobs/{id}/ir` remains for bulk IR replacement (and legacy FE)
but now records through the same audit layer. `POST /jobs/{id}/instruct` gains
the ability to emit element transitions instead of raw IR rewrites.

**Storage:** envelope persisted beside `ir.json` per job (`engineering_ir.json`)
+ `element_events` append-only table. Blob layout, tenant scoping, and the
factory DB plane are unchanged.

---

## 7 · Frontend interaction design

Evolves `/factory/sketch` (locked exhibition design language: professional
operator surface, compact single-row toolbar, no onboarding rails, JA/EN discrete
locale switch).

- **Layout:** left = source page viewer (page tabs, zoom, element-bbox highlight
  sync both directions); right = the five panels as collapsible sections sized to
  the work (all holes/features listed — never a fixed plate+1-hole form). Status
  chip per element: proposed (amber) · verified (green) · modified (blue) ·
  rejected/deleted (struck).
- **Review flow:** Warnings panel opens first when present; else lowest-confidence
  geometry. Keyboard: `v` verify, `e` edit, `x` reject, `n` next — reviewing 20
  elements must be a sub-minute activity for a clean drawing.
- **Progress:** a single validation meter (verified+modified+added / total) in the
  toolbar; the **Validate** button replaces today's Confirm/quote-ready gating and
  enables only when the meter is full and warnings are resolved.
- **CAD preview** (mesh) stays live-updating from the *current operator state*;
  **manufacturing exports (STEP/DXF) render only after `validated`** — no
  misleading placeholder CAD when geometry is unknown (existing doctrine, now
  structural).
- **Audit view:** per-element popover shows AI original vs current value + who
  changed what; builds customer trust and doubles as the labeling interface (the
  R-2 stub workflow and this UI converge — a validated job IS a golden label).

---

## 8 · Benchmark specification (delta)

The [HITL benchmark spec](../evaluation/hitl-benchmark.md) (2026-07-22) is the
base contract — extraction P/R/F1 + hole-position MAE (layer G), completeness
proxies (layer P), false-validated = 0 (layer T), edit-cost model, controlled
comparison protocol. It stays canonical. **v2 adds the measured-human layer:**

| Group | Metric | Source |
|---|---|---|
| Human (measured, replaces modeled) | auto-acceptance rate · manual edit count · **manual edit time** · zero-edit drawings · edits/drawing · acceptance % vs correction % · coverage (% elements reviewed) | `element_events` audit stream — production telemetry IS the benchmark |
| Pipeline | latency · GPU memory · token usage · OCR recovery · feature completeness | run fingerprint + `/metrics` scrapes (X-006 method) |
| Business | estimated time saved (measured edit time vs `T_manual`) · reduction in manual digitization · customer correction effort | derived from the human layer; replaces the §3 cost-constant model as telemetry accrues |

Two structural upgrades unlocked by v2:

1. **Every validated job is a golden label.** The validated projection becomes
   ground truth for the drawing; layer G grows automatically with usage, ending
   the K-003 label famine (R-2's 25 stubs are the bootstrap, not the endpoint).
2. **Per-source accuracy** becomes measurable (envelope carries `source`), closing
   the attribution gap the X-006 census had to estimate.

---

## 9 · Migration strategy

Strangler, again — the same pattern that shipped Pipeline v2 (`FACTORY_PIPELINE_MODE`).

- **Flag:** `FACTORY_HITL=1` (default off → zero behavior change). On: merge
  stamps envelopes, new endpoints active, FE renders panels.
- **State mapping (no data migration):** existing jobs' `draft`/`needs_clarify` →
  `extracted`; `review_required` → `in_review`; `quote_ready` + operator confirm →
  `validated` (grandfathered with a `migrated:true` audit entry). Old `ir.json`
  loads as an envelope with all elements `proposed`, `source:"merge"`,
  confidence 0.5.
- **The autonomous path is not deleted** — it is the degenerate case where every
  element is auto-verified above threshold; eval harnesses keep running it
  headlessly (the benchmark needs it as the "AI-only" arm forever).
- **Deprecations, deliberate and late:** `operator_confirmed` soft-gate semantics
  fold into `POST /validate`; the K-024 position-fabrication sites stop feeding
  emit (they may still propose, flagged, into Panel 5); quote-ready-rate release
  floors retire in favor of the HITL gates (already documented in the benchmark
  spec's disposition table).

Risk containment: every milestone below ships behind the flag, is verified by the
existing suites (vision 89 / kernel 127) plus new envelope tests, and the eval
harness runs BOTH modes on the 68-corpus to prove no regression in the AI-only
lane before the flag defaults on.

---

## 10 · Incremental roadmap

| Milestone | Scope | Exit criteria |
|---|---|---|
| **M0 · Foundations** (≈1 wk) | `engineering_ir.py` envelope + schema + validated-projection; merge stamps source/confidence; emit guard (validated-only behind flag); envelope tests | 68-corpus run with `FACTORY_HITL=1` produces envelopes for all samples; AI-only lane byte-identical with flag off |
| **M1 · Validation API** (≈1 wk) | `api/validation.py` endpoints + `element_events` audit + job state machine; `instruct` emits transitions | full propose→verify→validate cycle via API on a real job; audit replay reconstructs every state; re-extract diff never clobbers operator values |
| **M2 · Assistant FE** (≈2 wk) | five panels on `/factory/sketch`, bbox↔element sync, warnings-first flow, validation meter, keyboard review; exports gated on `validated` | operator validates a clean easy-tier drawing < 2 min; every clarify code renders as an answerable input; live browser verify on product routes |
| **M3 · Telemetry = benchmark** (≈1 wk) | human-metrics extraction from `element_events` into `hitl_metrics.py`; measured edit time replaces cost constants; per-source accuracy report | first measured auto-accept/edit-time table on ≥10 validated jobs; R-2 stubs importable as validated jobs |
| **M4 · Default-on + gates** (≈1 wk) | `FACTORY_HITL=1` default; new release gates (zero-edit ≥ X %, edits/drawing ≤ Y, false-validated = 0) derived from M3 data; retire autonomous floors | tier gates re-derived from measured capability; decision record updated; flag removed |

Parallel (independent): dim+hole pair fix (L-013) — its success metric becomes
*measured edits/drawing on dimension+hole elements*, a cleaner target than the old
clarify-code proxy; K-026 cv2-CJK fix; hybrid doc-lane client-topology decision
after M3 data.

---

## Implementation status — 2026-07-22 (same day)

**M0 + M1 core: SHIPPED.**

- `kernel/factory_kernel/engineering_ir.py` — envelope builder (provenance
  inferred from existing merge conventions: `ocr_`-prefixed dimension ids,
  `hole_normalize.adjusted` → fabricated/`merge` source), status transitions with
  immutable `history[0]`, `add_element`, job-level `validate_job` gate,
  fail-closed `validated_projection`. **7 lifecycle tests**; kernel suite **134
  pass** (1 pre-existing cadquery-env failure).
- `api/validation.py` — copy-on-write envelope persistence (`engineering_ir.json`)
  + append-only audit (`element_events.jsonl`); persisted operator state always
  wins over fresh builds.
- `api/main.py` — five new endpoints (`GET /engineering-ir`,
  `PATCH /elements/{id}`, `POST /elements`, `POST /validate`, `GET /audit`),
  legacy-IR sync on operator edits, and the `FACTORY_HITL=1` export gate on
  STEP/DXF (`_hitl_export_gate`; preview/mesh stay open; envelope-less legacy
  jobs grandfathered). Default **off** → zero behavior change.
- Verified: 20/20 real production IRs (X-006 work dirs) wrap cleanly; full
  build→transition→persist→reload→validate→projection round-trip on a real IR
  (43 elements, mixed ocr/vlm provenance).
- Deviations from §3 as designed: element keys are collection-qualified
  (`feature:h1`) since ids are only unique per collection; provenance is
  inference-based at M0 (explicit merge stamping is the M0.5 refinement).
- Remaining: M1 re-extract diff endpoint · M2 assistant FE (five panels — FE
  lane) · M3 telemetry-into-benchmark · M4 default-on + gate re-derivation.

**M2 first slice — pipeline connected end-to-end (2026-07-23).**

- **core-be**: five proxy routes added to the fail-closed allowlist in
  `routes/factory.ts` (engineering-ir · elements PATCH/POST · validate · audit),
  element-id validated against `^(entity|feature|dimension|op):…$`, house
  conventions (requireAuth, product gate, tenant header). Typecheck clean.
- **frontend**: `FactoryEngineeringIr` types + five wrappers in `coreClient.ts`;
  new `FactoryValidationPanel` (progress meter, confidence-sorted element rows
  with verify/reject, verify-all-≥90 %, Validate gate); wired into
  `/factory/sketch` behind `NEXT_PUBLIC_SHINRAI_FACTORY_HITL=1` — envelope loads
  per job, actions update state from server responses, STEP/DXF buttons
  additionally require `validation.state=validated` (mirrors the API gate so the
  UI never offers an export the sidecar will 409). Bilingual labels via
  `factoryText` pairs. Typecheck clean.
- Pre-existing breakage noted, NOT from this work: `calendar/page.tsx` (arrived
  broken in the 2026-07-23 merge) and `login/page.tsx:164` fail `tsc` — they
  block a production `next build` and need their authors' attention.
- Still open in M2: modify-with-value editing from the panel (currently via the
  clarify form), Document/Warnings panels, bbox↔element highlight sync.

**M2 second slice + merge repair (2026-07-23, later).**

- **Merge breakage fixed**: `calendar/page.tsx` (two page versions interleaved by
  a mis-resolved conflict) and `login/page.tsx` restored from ansh's own repaired
  versions on `shinrai_new/main` (d08d88b), plus their dependencies
  (`ShellPageBackdrop`, `brandAssets`, `bg-japan.jpg`). `FactoryJob.updated_at`
  added to the FE type. Frontend `tsc` fully clean.
- **Modify-with-value**: inline numeric editing per element (dimension value,
  hole ⌀, rect w/h, extrude height) → `PATCH elements/{id} {action: modify}`;
  server syncs legacy `ir.json`, FE refreshes job so preview follows.
- **Panel 3 Document**: material / thickness / part name / drawing number /
  quantity / OCR lane from the envelope, missing values rendered as explicit
  amber gaps — never invented.
- **Panel 5 Warnings**: verify-report issues (localized) + fabricated-placement
  (`source=merge`) + low-confidence (<0.6) proposed elements, each linked to its
  element id.
- Still open in M2: bbox↔element highlight sync (blocked on deterministic
  location data reaching the envelope — `location` is null until the extractor
  bbox wiring lands), Document-field inline editing, live browser verify of the
  full flow.

## Appendix — what this design deliberately does NOT do

- No new model, no fine-tuning, no second extraction stack — X-006 says the model
  is not the constraint.
- No rewrite of Pipeline A, merge, verify, kernel, or the eval harness — they are
  the proposal engine, reorganized.
- No VLM-drawn bboxes, ever (TRUST law).
- No autonomous CAD claims: "validated" is a human statement, and the system never
  simulates it.
