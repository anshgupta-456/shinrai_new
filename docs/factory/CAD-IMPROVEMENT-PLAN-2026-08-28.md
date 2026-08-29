# FACTORY CAD — Drawing Understanding & Generation Improvement Plan

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-08-28** · Status: **PROPOSED** (source-inspected against the live tree, this branch)
Companion docs: `CAD-J-PLAN.md` (workspace doctrine) · `EUD-PIPELINE.md` (understand-first front-end) ·
`factory_eval_results.md` (2026-07-13 measured baseline) · `sketchir-v1.schema.json` (superseded by §4)

---

## BLUF

The deterministic CAD back-end is **not** the problem — 14/14 goldens emit SCAD+CadQuery+DXF, render STL,
compile STEP, and 9/9 pass analytic bbox/volume checks. Three things cap the product:

1. **Representation ceiling** — SketchIR v1 can only say *one profile (rect|circle|polygon) + one primary op
   + plain round holes*, with linear/diameter dimensions. Counterbores, threads, slots, pockets, fillets,
   chamfers, stepped shafts, hole patterns, multi-view parts are **unrepresentable**, so no model upgrade
   alone can fix difficult drawings.
2. **Real-drawing reading** — rotated dimension OCR is 7/50 = 14 %; hole/thickness callouts collapse
   image-only; handwriting is unmeasured; whole-sheet processing wastes resolution.
3. **No visual closure** — nothing ever renders the produced solid back into orthographic views and compares
   them with the source drawing. Verify is text-parity only, so a wrong-but-plausible solid can pass.

The plan: fix the found defects (§3), grow the IR (§4), process per-view and fuse across views (§5), close
the loop with re-projection verification (§6), upgrade the vision model + serving on Spark (§7), build a
synthetic-data flywheel + fine-tune (§8), and generate proper dimensioned 2-D drawings from the 3-D result
(§9). Every step preserves the sacred invariants (§13).

---

## 1. Current state (measured + source-verified)

| Area | State | Evidence |
|---|---|---|
| Deterministic emit (SCAD/CQ/DXF→STL/STEP) | **solid** — 14/14, geometry 9/9 | `eval/cad_eval.py`, `factory_eval_results.md` §3 |
| EUD facet accuracy (image-only, 12B stand-in) | 65.8 % (one-shot 78.9 %) | `eval/eud_accuracy.py --live` |
| Rotated dimension OCR (real crops) | **14 %** (7/50) | `run_sketch_eval.py --trocr-val` |
| Hole-Ø carry from model reading | **fixed** since the eval doc | `vision/eud_to_sketchir.py:146-177` |
| Unreadable hole → visible needs_review | shipped | `eud_to_sketchir.py:405` `_preserve_uncertain_features` |
| Fabricated-thickness guard, cube-bug clamp | shipped, well designed | `kernel/merge.py:282-463` |
| Handwriting extraction accuracy | **unmeasured** | no labeled corpus |
| Multi-view fusion | **absent** — views recorded, never used | `eud_to_sketchir.py:288-300` (`entity_ids` always `[]`) |
| AP242 STEP export | falls back to AP214 silently | `emit_cadquery.py` |

Model caveat: all understanding numbers were taken on a 12B stand-in served off-box (dev-era SSH-tunnel
setup); the production genius / a stronger VLM raises the floor but does not remove the three caps above.
**Re-baseline every number on the Spark serving path** (gateway → alias, production KV flags) before P0
gates are declared — off-box dev numbers do not transfer.

---

## 2. Root causes

```
difficult drawing fails
├── IR cannot express the part            → §4  SketchIR v2 (feature tree)
├── reading is lossy on real sheets       → §3.2 rotated OCR · §5 per-view crops · §7 model · §8 fine-tune
└── nothing checks the result visually    → §6  re-projection verify + best-of-N
```

---

## 3. P0 — Defects to fix now (days)

### 3.1 Confidence-handling bugs (fail-closed violated)
* `vision/extract_eud_multipass.py:190` — `min(f["confidence"] for f in fc if f["confidence"])` **excludes
  0.0-confidence features** from the overall minimum. A feature the model itself scored 0.0 must *lower*
  confidence, not vanish from it. Fix: treat `None → unknown`, include 0.0 in the min, and record
  `confidence_basis`.
* `vision/eud_to_sketchir.py:318` — `if fc.confidence and fc.confidence < LOW_FEATURE_CONF` — `0.0` is falsy,
  so a zero-confidence feature never receives its low-confidence clarify. Fix: `if fc.confidence is None or
  fc.confidence < LOW_FEATURE_CONF`.
* `vision/factory_pipeline.py:1057` — features with **omitted** confidence are silently not-low-confidence.
  Omitted = unknown = review.

### 3.2 Rotated / vertical dimension OCR (14 % → gate ≥ 70 %)
* Enable PaddleOCR textline-orientation; run detection at 0°/90°/270°.
* **Per-callout crop re-read**: `engineering_parser/dimensions.py` already localizes callout regions — crop
  each at native resolution and recognize individually (whole-sheet recognition is the main loss source).
* Gate on the existing 50-crop `trocr-engineering` val set; wire into the regression suite.

### 3.3 Diameter mispairing
`vision/eud_to_sketchir.py:168-177` — the "exactly 1 feature + exactly 1 untargeted φ" fallback iterates
**all** features including semantic carriers (chamfer/counterbore proposals, `kind="feature"`). A lone
chamfer proposal can receive `diameter=φ`. Fix: count and pair **holes only**.

### 3.4 Rect-profile shaft becomes a flat plate
`eud_to_sketchir.py:236-240` synthesizes a revolve only when a polygon exists; a shaft drawn as a side-view
rectangle falls through op-less, and `kernel/merge.py:357 ensure_plate_extrude` then extrudes it as a plate
if any sheet gauge appears in OCR — wrong-family CAD instead of a clarify. Fix both ends:
* `_synthesize_ops`: shaft family + rect profile + diameter dims → construct the half-profile revolve
  candidate (or emit `shaft_profile` clarify — never silently no-op).
* `ensure_plate_extrude`: skip when part family hints shaft/revolve.

### 3.5 Multipass pass-4 starvation + prefill waste
`extract_eud_multipass.py:168` — the handwriting pass receives **no OCR text and no topology**, yet
"printed vs pen" is exactly the contrast it needs. Feed it the clipped OCR + pass-2 entity ids.
All four passes also re-send every page image with a *different* prefix → 4× vision prefill and zero cache
reuse. Restructure: **identical system + images first, pass-specific instruction last**, serve with
`--cache-reuse` (§7.2) — the vision prefill is then paid once per document.

### 3.6 Policy asymmetries and drift
* `factory_pipeline.py:1003` — the Gemma retry on a failed VLM runs only when the EUD lane is **off**; the
  preferred lane has weaker resilience. Make the fallback policy explicit and symmetric (respecting
  `FACTORY_VLM_NO_GENIUS_FALLBACK`).
* `vision/dispatch.py:48-51` — a `.jpg` drawing scan with sparse OCR text classifies as PHOTO (0.85).
  Guarantee OCR runs before classification, or demote the photo verdict to low confidence when
  `ocr_text == ""`.
* **Schema drift** — `docs/sketchir-v1.schema.json` (the contract the vision prompts teach) is narrower than
  the live `kernel/factory_kernel/ir.py` (which already accepts radius, an open `dimension` carrier and
  semantic `feature_type` proposals). Regenerate the schema **from** `ir.py` and update the prompt contract —
  today the model is asked for less than the kernel can carry.
* AP242: fix the OCC schema flag so `emit_cadquery` actually writes AP242 instead of falling back to AP214.

---

## 4. P1 — SketchIR v2: the representation (1–2 weeks)

Additive, versioned (`schema_version: 2`); v1 documents still parse; existing goldens must stay green.

### 4.1 Profiles as edge-loops
```json
{ "kind": "path", "id": "p1", "closed": true,
  "segments": [
    {"kind": "line", "to": [120, 0]},
    {"kind": "arc",  "to": [140, 20], "radius": 20, "dir": "ccw"},
    {"kind": "line", "to": [140, 80]} ] }
```
Unlocks stepped shafts (half-profile revolve), L-plates, slots, filleted outlines. `rect|circle|polygon`
remain as sugar.

### 4.2 Feature vocabulary
```
hole        {center, diameter, depth?, through: bool, thread?: {spec:"M8", pitch?}}
counterbore {of: hole_id, diameter, depth}
countersink {of: hole_id, diameter, angle}
slot        {center, length, width, angle?}
pocket      {profile: path_id, depth}
fillet      {edges: [...], radius}      chamfer {edges: [...], size}   // C1 callouts
pattern     {kind: "linear"|"circular", of: feature_id, count, pitch?|pcd?, start_angle?}
```
Every new feature gets a clarify code for its missing datum (`thread_spec`, `cb_depth`, `pattern_count`,
`slot_width`, …) — the fail-closed doctrine extends, never weakens.

### 4.3 Ordered feature tree (the CAD-J "feature sequence" made real)
```json
"ops": [
  {"kind": "extrude", "profile": "p1", "height": 12,          "op": "add"},
  {"kind": "extrude", "profile": "pocket1", "height": 5,      "op": "cut"},
  {"kind": "revolve", "profile": "boss",  "angle": 360,       "op": "add"} ]
```
Multiple ops per part, explicit add/cut. Compiles naturally to CadQuery; `emit_openscad` gains
`difference()/union()` chains. Emitter coverage tests assert **every** v2 construct either emits or raises a
typed `unsupported_op` — no silent drops.

### 4.4 Dimensions & tolerances
First-class types: `radius`, `angle`, `chamfer`, `depth`, `pitch`, `pcd`, `thickness`;
`tolerance: {plus, minus} | {fit: "H7"}` attached to any dimension. OCR remains the number authority;
`merge.py` precedence unchanged.

### 4.5 Views with bindings
```json
"views": [{"id":"v1","kind":"front|top|side|section|detail|aux","page":1,
           "bbox":[x,y,w,h],"entity_ids":["p1","h1"]}],
"correspondences": [{"a":"v1/p1","b":"v2/p1_depth"}]
```
Section/detail stop collapsing to `unknown`; bindings feed §5.

---

## 5. P2 — Per-view processing + multi-view fusion (2–3 weeks)

The "difficult drawings of different shapes" unlock. Scope by part-family ladder, each a shippable gate:
**plate → stepped plate → stepped shaft → bent sheet → bracket → general prismatic**.

1. **View segmentation first.** CV ink-region clustering (`geometry_cv.py`) + `title_block.py` exclusion →
   view bboxes; the EUD pass-1 view labels bind to real bboxes instead of floating.
2. **Per-view extraction.** Run `engineering_parser` + the VLM on each **view crop**, not the whole sheet —
   higher effective resolution, fewer cross-view confusions, cheaper calls.
3. **Cross-view solver** (extend `constraint_graph.py`):
   * primary view supplies the profile; adjacent view supplies depth/steps via projection-line alignment;
   * a feature dimensioned in two views must agree within tolerance — disagreement → `view_conflict`
     clarify, never an average, never a pick;
   * stepped shaft: side-view rectangle stack + φ list → half-profile path → revolve.
4. **Section views.** Hatch-texture detection (parallel-line filter in `geometry_cv.py`) marks cut regions;
   internal features (blind depth, counterbore, wall thickness) are read from the section and attached to
   the feature tree with `source_view` provenance.
5. **Multi-part sheets** keep the existing part catalog/select flow; per-part v2 IR.

---

## 6. P3 — Close the loop: re-projection verify + best-of-N (~1 week)

* **Deterministic re-projection.** Compile the solid → orthographic silhouettes per declared view
  (render sidecar already accepts `camera`; add `--projection=o`, or OCC HLR in the compile sidecar) →
  score against the source view crops: silhouette IoU + re-measured principal dims. Score lands in
  `verify_report.reprojection` and gates `quote_ready` (never softened by `operator_confirmed`).
* **Targeted repair.** A divergence localizes (comparator) to a view region → one small VLM re-ask about
  that region only, not a full re-extract.
* **Best-of-N.** When confidence < threshold, sample N=3 IR proposals (temperature) and let the verifier +
  re-projection score pick. Outputs are short JSON; with the shared-prefix serving of §7.2 the N samples
  share one prefill, so cost is marginal.
* Genius QA reverify remains the final semantic gate.

This is the architectural lever that makes a local model behave "Gemini-class" on this narrow domain:
test-time compute against a deterministic renderer.

---

## 7. P4 — Model + serving on Spark (can run parallel to P1)

### 7.1 Vision model
* Factory VLM → **Qwen3-VL-30B-A3B** (Apache-2.0 — passes the license gate) as a **warm auxiliary** in the
  existing topology pattern (`tier: warm`, `idle_timeout_s: 600`, does not raise `max_llm_residents`).
  MoE ≈3B active fits the DGX Spark's ~273 GB/s bandwidth budget (dense 32B decodes at ~8–12 tok/s — do not
  ship it); weights ≈18 GB q4; KV ≈50 KB/token at q8 → four 24K jobs ≈ 5 GB.
* Manifest must carry **measured** two-term KV values (`kv_bytes_per_token`, `kv_seq_const_bytes`) per the
  Spark runtime's cost model — weighed **on the Spark box itself** under the production KV flags
  (`-ctk q8_0 -ctv q4_0`), the same procedure that produced the genius's terms. Do not carry numbers
  measured on other hardware into the manifest.
* `qwen35-9b-vision` stays as the fallback lane; genius keeps JA-depth QA reverify.
* **All factory vision roles are Spark aliases — no external sidecar planes.** The legacy
  `factory-vision-12b` H200 sidecar path (`plane_today: h200_sidecar_:8005` in
  `inference-topology.json`) is retired by this plan: bind it as a Spark alias or drop the role.
  One box, one gateway, one budget authority — nothing vision-critical lives behind an SSH tunnel.

### 7.2 Serving discipline
* Continuous batching, per-lane context caps (extraction ≤32K), `--cache-reuse` + the §3.5 shared-prefix
  restructure → vision prefill paid once per document across the 4 EUD passes and all best-of-N samples.
* Two QoS lanes: interactive chat vs batch factory jobs (bounded slots via the scheduler admission), so a
  fat RFQ never starves a chat user.
* Engine facts this section binds to: the Spark engine wraps **llama.cpp**
  (`engine/src/spark_engine/bootstrap.py:418`) with adopted KV capacity
  (`engine/src/spark_engine/memory.py adopt_kv_capacity`) — so the knobs below are llama.cpp knobs.

### 7.3 Cold-start & no-lag engineering (NEW — the "smooth" requirement)

Source-verified today: the factory VLM cold-loads **on the first job's request path**
(`vision/factory_vlm_spark.py:100 ensure_factory_vlm_ready` — a 4-token `/v1/generate` probe with
429/503 backoff, up to ~25 s of retries inside a 120 s window), and the genius is **warm-required**
(`vision/gemma_residency.py` — factory only probes; cold ⇒ fail-soft, never a genius cold-start).
That is correct but not smooth. Changes:

1. **Predictive pre-warm at intake.** Fire `ensure_factory_vlm_ready` fire-and-forget the moment a
   drawing upload / case creation arrives — the ~10–25 s alias load then hides entirely under the
   OCR/ingest phase instead of serializing in front of extraction. One call site in the API upload
   handler; no policy change.
2. **Lazy unload, not timer unload.** `idle_timeout_s: 600` re-colds the VLM over every lunch break for
   no benefit — with the §7 budget there is ~60 GB headroom, so eager unload buys nothing. Prefer
   **unload-on-memory-pressure** (the budget manager already has the reservation machinery): keep the
   alias resident while the pool is uncontended; the timer becomes the fallback, not the policy.
3. **Page-cache-warm reloads.** Serve weights via mmap (never `--no-mmap`): on unified memory an
   unloaded model's pages stay in the page cache while free RAM exists, so a "cold" reload is seconds,
   not an NVMe re-read. Measure reload-after-idle and gate it (§11).
4. **Prefill contention cap — the actual "chat lag" mechanism.** A 10 K-token vision prefill will
   otherwise monopolize the GPU for seconds and visibly stall genius decode mid-sentence. Cap the
   micro-batch (`-ub` ≈ 512) on the VLM server so prefill is chunked and decode steps interleave;
   bound factory to ≤2 concurrent extraction requests at the scheduler.
5. **Queue, don't burn retries.** The 429/503 backoff in `ensure_factory_vlm_ready` spends the job's
   own retry budget when KV/pool is full. Admission should queue the factory job (bounded, with queue
   position surfaced to the FE job status) instead of letting the probe loop absorb the wait.
6. **Genius is never evicted, ever.** VLM load must pass through a budget-manager reservation that can
   fail closed — it must be impossible for an alias load to pressure genius weights or live chat KV.
7. **Post-boot bring-up script.** After a reboot everything is cold at once: bring up embed/rerank →
   genius (load + 1-token probe) → hermes mint/health for :8801/:8802/:8805 → leave the VLM cold
   (warm tier) → run the smoke probes. One idempotent ops script, run by the boot unit, so the first
   user of the day never pays the stack's cold start interactively.
8. **OCR contention watchdog.** Unlimited-OCR shares the GPU; a hung/overloaded OCR process has
   historically presented as "Failed to fetch"/endless-extracting. Give the OCR sidecar a health
   watchdog (restart-on-wedge) and schedule bulk ingest OCR in the batch lane with a page-in-flight
   cap, so chat + factory + ingest never contend three ways uncapped.

### 7.4 Hermes / chat path smoothness (NEW)

1. **Per-session KV reuse.** Hermes hydrates each turn with the session history, so per-turn prefill
   grows with the conversation. With llama.cpp slots + `--cache-reuse`, pin **session→slot affinity**
   so an ongoing chat re-prefills only the new turn, not the whole history. Without affinity, slot
   thrash silently turns every turn into a full prefill — the "chat gets slower over time" symptom.
   The 6-turn rolling summary stays as the compression bound on top.
2. **Utility calls never queue ahead of people.** On the Spark topology there is no resident fast lane
   (qwopus is a WS-only exception), so BE utility calls (triage, /suggest, summaries, titles) hit the
   genius. Cap their `max_tokens`, mark them batch-priority, and let interactive turns preempt them in
   the scheduler queue.
3. **Keep the known ops gotchas as deploy assertions**, not tribal memory: runtime gateways bind
   `0.0.0.0`, no stale socat on 172.17.0.1:8801-8805, key sync via `ws-runtime-resync`, SSE
   keepalives on long turns. Each is one line in the deploy verifier.
4. **Observability for latency, not just health.** The Spark observability package gets three gauges
   per alias: time-to-first-token, decode tok/s, queue depth — with a p95 TTFT alert. "It feels slow"
   must be a graph before it is a complaint.

---

## 8. P5 — Data flywheel + fine-tuning (2–4 weeks, parallel; the moat)

1. **Invert the emitter.** A parametric part sampler over SketchIR v2 (plates, stepped plates/shafts,
   brackets, bent sheet, flanges, hole patterns, slots, counterbores) → `emit_cadquery`/ezdxf renders
   **JIS-style multi-view dimensioned drawings**: JA fonts, rotated/vertical dims, φ/R/C/M callouts, title
   blocks, scan noise, skew, handwriting overlays. Output: unlimited perfectly-labeled
   *(drawing image → golden v2 IR)* pairs at zero labeling cost.
2. **QLoRA the VLM** on drawing→EUD/IR (the CAD-J plan already reserves this lane —
   `eval/export_cad_j_traces.py` → QLoRA). Train on synthetic, gate on real.
   **Training runs on the Spark box itself** — the 128 GB unified pool holds the 4-bit base
   (~18 GB) + adapters + activations comfortably. Schedule it as a **nightly batch window**
   (serving hours are never contended): pause/downgrade the factory VLM alias, run the QLoRA job
   with checkpoint/resume so any night's window can stop cleanly, restore serving at the window's
   end. Expect an 8B QLoRA epoch overnight and the 30B-A3B over a few nights — acceptable for a
   weekly fine-tune cadence. Synthetic drawing rendering (§8.1) is CPU-only and runs anytime.
3. **Fine-tune the OCR recognizer** on rotated dimension crops (synthetic crops + the 50 real labeled ones
   as val) — a small job that fits the same nightly window.
4. **Real golden expansion.** Label 20–30 difficult customer-golden drawings with full v2 IR + STEP.
   Tiered release gates stay: easy ≥80 % / standard ≥60 % / complex ≥40 % ready, **zero false-ready**.

A domain-tuned local 8B/30B routinely beats a general frontier model on narrow structured extraction —
this is how the pipeline exceeds Gemini on these drawings while staying 100 % on-prem.

---

## 9. P6 — Engineering-drawing OUTPUT (2-D from 3-D, ~1 week, last)

From the finalized feature tree: OCC HLR (compile sidecar) or FreeCAD TechDraw headless → front/top/side
(+section where a blind feature exists) projections → **auto-dimensioning from the feature tree** (every
feature knows its defining dims — no heuristic dimension placement) → DXF + PDF with JA/EN title block,
material, and revision from `manufacturing`. Completes the quote packet with a proper drawing and **is the
same projection engine §6 uses** — one implementation, two consumers.

---

## 10. Pipeline restructure (with P1, not after)

`run_factory_fugu_pipeline` (`factory_pipeline.py:508-1465`, ~960 lines) carries ≥4 divergent merge→verify
branches (1082 degraded / 1204 / 1336 / 1379 + shaft repair 1386-1403); line 1099's comment records a real
bug of exactly this class. Refactor to **one linear post-vision spine** every path flows through:

```
extract (EUD | one-shot | Pipeline-A)      ← the only branching
  → merge_sketch_ir → CV boost → hole-pattern salvage
  → sanitize/ensure/flag (plate guards)
  → verify → [repair: shaft | targeted re-ask | operator PATCH]
  → reverify → emit → re-projection score (§6) → readiness
```

Stages take flags; no branch re-implements the sequence. This is a prerequisite for §5/§6 landing safely.

---

## 11. Evaluation & acceptance gates

| Phase | Gate (all must hold; zero false-ready throughout) |
|---|---|
| P0 | rotated-crop OCR ≥70 % (50-crop val) · zero-conf regression tests red→green · with-OCR full-pipeline eval wired and reported per-facet · AP242 verified in the STEP header |
| P1 | v2 schema round-trips `ir.py` · emitter coverage: every v2 construct emits or raises typed `unsupported_op` · all existing goldens unchanged |
| P2 | stepped-shaft + counterbore + slot goldens (new) → correct STEP, bbox/volume analytic checks · `view_conflict` fires on seeded inconsistent fixtures |
| P3 | re-projection IoU ≥0.9 on goldens · seeded wrong-solid mutants (A–H style) all caught · best-of-N never *lowers* verified accuracy |
| P4 | measured KV terms in the manifest · prefill-per-document ≈1× (log-verified cache hits) · **latency gates:** chat p95 TTFT ≤2 s and decode ≥20 tok/s sustained **while 2 factory jobs + 1 ingest run** · VLM warm-from-page-cache reload ≤10 s, cold NVMe load ≤30 s · pre-warm hides alias load under OCR (job timeline shows 0 s serialized load) · genius never evicted (soak test: 24 h mixed load, zero genius reloads) |
| P5 | fine-tuned VLM ≥ +15 facet points vs base on the **real** val set · handwriting corpus labeled + first measured baseline |
| P6 | generated drawing re-ingested by our own pipeline → round-trip IR matches source tree (the ultimate self-test) |

---

## 12. Sequencing, effort, risk

```
P0 fixes ───────────► P1 SketchIR v2 ───► P2 multi-view ───► P3 re-projection ─► P6 drawing out
   (days)                (1-2 wk)            (2-3 wk)            (~1 wk)             (~1 wk)
        └─ §10 spine refactor (with P1)
P4 model+serving (parallel, ~2-3 days serving work)
P5 flywheel + fine-tune (parallel from P1 on, 2-4 wk elapsed)
```

Risks: multi-view solving is the hardest item — mitigated by the family ladder (each rung ships); VRAM on
Spark — mitigated by warm-auxiliary unload + measured KV admission; model licensing — all named models are
Apache-2.0; fine-tune overfit — synthetic-train / real-gate split.

**Do not do:** let the VLM emit CAD or bboxes directly (TRUST law); chase 235B-class models (two-node cost,
no domain advantage over the fine-tuned 30B); soften any gate via `operator_confirmed`.

---

## 13. Sacred invariants (unchanged, restated)

1. Deterministic extractors own coordinates/bboxes — the VLM never draws them.
2. OCR owns printed numbers; model readings are proposals `merge.py` may confirm, never authority.
3. Missing / occluded / conflicting → clarify (`UNKNOWN / NEED_REVIEW`) — never fabricate.
4. Deterministic kernel (SketchIR→CadQuery/STEP) is the only manufacturing truth; VLM is advisory.
5. 100 % on-prem: no cloud model touches a tenant drawing — the flywheel, fine-tunes, and serving all run
   on the DGX Spark box itself (training in the §8 nightly window; nothing leaves the machine).
6. Readiness is server-derived; `operator_confirmed` is audit intent, never a gate softener.
