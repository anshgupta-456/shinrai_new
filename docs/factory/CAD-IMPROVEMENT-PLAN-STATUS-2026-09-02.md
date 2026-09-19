# FACTORY CAD Improvement Plan — build status

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-02** · Plan: `CAD-IMPROVEMENT-PLAN-2026-08-28.md`

> **2026-09-05:** superseded for sequencing by `CAD-ARCHITECTURE-PLAN-2026-09-05.md`. What
> was built after this snapshot is listed in that plan's §1.2 and in the dated addenda of
> `STL-RESCORE-2026-09-04.md`. The gates named here have still not been run on the box.

This records what of the plan is BUILT, what is DECLARED-BUT-NOT-ENABLABLE, and what
remains gated on hardware nobody has run this against yet. It exists because the plan's
own acceptance gates (§11) are measurements, and a section whose code is complete is not
a section whose gate has passed — those are different claims, and only one of them can
be made from a laptop.

---

## BLUF

Source-complete: §3 (all remaining P0 defects), §4 (SketchIR v2), §5 (per-view
segmentation + cross-view fusion + section hatch), §6 (re-projection verify + best-of-N),
§8.1 (the synthetic-corpus flywheel), §9 (drawing output). §7 lands as a manifest, a
topology, a pre-warm call site and a watchdog; its numbers are unmeasured **by design**
and labelled as such.

**No §11 gate is claimed as passed.** Every one of them is a measurement on real data on
the Spark box: rotated-crop OCR needs the 50-crop val set and a live OCR sidecar,
re-projection IoU needs the golden corpus, the latency gates need the box under load, and
the fine-tune gates need a training run. What is claimed is that the code the gates
measure now exists, is unit-tested, and is mutation-checked where the property was
subtle.

**Local suite:** factory 751 passed / 5 failed, spark 1047 passed / 3 failed, ingest
orientation 21 passed. All 8 failures pre-date this work (see *Pre-existing failures*).

---

## §3 — P0 defects

| Item | State | Where |
|---|---|---|
| 3.1 confidence fail-closed (a/b/c) | done earlier | `a2d05a1d` |
| 3.3 diameter mispairing | done earlier | `a2d05a1d` |
| 3.4 rect-profile shaft → plate | done earlier | `a2d05a1d` |
| 3.6 photo classification before OCR | done earlier | `a2d05a1d` |
| **3.2 rotated/vertical dimension OCR** | **built** | `ocr-server/orientation.py`, `engineering_parser/callout_ocr.py`, `dimensions.parse_dimensions_with_callout_reread`, `run_sketch_eval --trocr-orientations` |
| **3.5 pass-4 starvation + prefill waste** | **built** | `extract_eud_multipass.py` — one shared prefix, images encoded once, pass 4 fed OCR + entity ids |
| **3.6 fallback asymmetry** | **built** | `factory_pipeline.vlm_fallback_decision` — the lane is no longer an input |
| **3.6 schema drift** | **built** | `factory_kernel/schema_export.py`; `docs/sketchir.schema.json` is generated; the hand-written v1 file is retired |
| **3.6 AP242** | **built** | `emit_cadquery` sets the OCCT static and reads `FILE_SCHEMA` back |

**Two findings worth carrying forward.**

1. **The AP242 kwarg had never once worked.** `cq.exporters.export(..., schema='AP242')`
   raises `TypeError`; the `except TypeError` branch was not a compatibility hedge, it was
   the only branch that ever ran. Every STEP this pipeline has produced said AP242 in the
   plan and AP214 in the file, silently, because nothing compared the two. The generated
   script now reads the header back and reports what is actually there.
2. **§3.2's premise needs adjusting.** The characteristic downscale corruptions mostly
   still PARSE: `"1 2D mm"` (was Ø120) yields linear 1.0 + linear 2.0; `"12O"` yields 12.
   So the dangerous failure is not an unreadable callout — it is a confidently reported
   WRONG NUMBER that every downstream check accepts, because a number is what it expected.
   Selecting crops by "failed to parse" catches the smaller half; the per-region
   CONFIDENCE is what catches the rest, which makes a per-region score something to insist
   on from the OCR lane rather than a nicety. Recorded in `callout_ocr.select_callouts`.

**Not done:** the §3.2 gate itself (≥70 % on the 50-crop val set). The val images are not
in this repo and the sweep needs a live Paddle sidecar. `--trocr-orientations` exists so
the A/B can be run against the 14 % baseline without changing anything else.

---

## §4 — SketchIR v2

Built, additive, and every v1 document emits **byte-identically** (the emit goldens are
the evidence, not an assertion).

* **4.1 paths** — `PathEntity` with line/arc segments, `factory_kernel/paths.py` for
  flattening. OpenSCAD gets the polyline because OpenSCAD has no arcs; **CadQuery keeps
  the arc as an arc** via `threePointArc` through the exact midpoint, so the STEP is never
  a tessellation.
* **4.2 feature vocabulary** — `feature_datums.py`: each feature type declares the numbers
  it cannot be built without, and a missing one becomes a named clarify (`cbore_depth`,
  `slot_width`, `thread_spec`, `pattern_count`, …) surfaced through verify.
* **4.3 ordered feature tree** — `op: add|cut` on every op, ordered, with `emit_support.py`
  as the single capability contract: every construct either emits or raises a typed
  `UnsupportedOp`. A document that opens with a cut is refused.
* **4.4 tolerances** — `Tolerance` (band or ISO fit) on every dimension type. It travels
  with the number and never moves geometry.
* **4.5 views with bindings** — `ViewCorrespondence`, plus `section`/`detail`/`aux` view
  kinds that used to collapse to `unknown`.

**One deliberate behaviour change:** the base solid is now the FIRST add-op, not the last.
The old loop assigned on every pass, so with two extrudes the last silently became the
part — not a decision, just what a loop with no condition does. In an ordered feature tree
last-wins builds the part out of its own boss. Single-op documents are unaffected.

---

## §5 — per-view processing and multi-view fusion

* **5.1 view segmentation** — `engineering_parser/view_segment.py`: ink clustering to a
  fixed point, page-frame and title-block rejection, roles by position.
* **5.3 cross-view solver** — `factory_kernel/view_fusion.py`: correspondences fold two
  names into one feature; disagreement is a `view_conflict` clarify, **never an average
  and never a pick**; agreement collapses to the reading, not the mean.
* **5.3 stepped shaft** — `shaft_half_profile` turns a side-view rectangle stack plus a φ
  list into a v2 path and a revolve, with shoulder fillets built on the correct side of
  the shoulder (getting that backwards gives a bulge instead of a relief, and it passes
  every dimensional check).
* **5.4 section views** — hatch detection by parallel-bundle angle plus EVEN spacing.
  Spacing is the discriminator that matters: on line count alone a stepped shaft's
  parallel geometry reads as a section, which would send its internal depths to the wrong
  reader.

**Deliberately NOT guessed:** which of top/bottom is which. First-angle (JIS/ISO) and
third-angle (ASME) put them on opposite sides and the sheet does not always say. The
solver needs a view to SHARE AN AXIS with the primary, which position gives without a
convention. (§9, where we are the ones drawing, does declare a convention — in the title
block.)

**Not wired into `run_factory_fugu_pipeline` yet.** The modules are complete and tested;
routing extraction through per-view crops is the next pipeline change and belongs with
§10's remaining spine work, not smuggled in beside it.

---

## §6 — re-projection verify and best-of-N

* `factory_kernel/reproject.py` projects the resolved solid into front/top/side
  **deterministically from the model**, not by rendering — so it cannot disagree with the
  geometry, it runs without a sidecar, and the IoU does not drift with a driver version.
* Score lands in `verify_report.reprojection`, raises `reprojection_mismatch` as a HARD
  error, and is listed in `_QUOTE_CRITICAL_CODES`. **`operator_confirmed` does not soften
  it** — a human confirming the numbers is not a human confirming the shape.
* `best_of_n.py` selects under a total order with the §11-P3 property asserted:
  sampling can never return something worse than the greedy first proposal, and ties keep
  it, so N=3 on an easy drawing is bit-for-bit N=1.

**A design bug this caught in itself.** The first implementation fitted each silhouette to
its own bounding box, which normalises the aspect ratio away: a 100×60 plate and a 200×30
plate both become a filled square and score IoU 1.0 against each other — and both are "a
10 mm plate of 6000 mm²" to every numeric gate, so the one signal that distinguished them
was the one the fit discarded. Found by the seeded wrong-aspect mutant. Both axes now
scale by the larger span.

**`MIN_VIEW_IOU = 0.85` is a starting point, not a measurement.** It was chosen against
one specific near-miss (a circle inscribed in its square scores π/4 = 0.785, and "the
flange was read as a plate" IS that comparison). §11's P3 asks for ≥0.9 on goldens.
**Calibrate on the corpus before quoting a pass rate from it.**

**Not built:** §6's targeted repair (localise a divergence to a region → one small
re-ask). It needs the per-view crops from §5 wired into the pipeline first.

---

## §7 — model and serving

This is the section that cannot be finished from here, and the manifest says so in the
file rather than in a footnote.

* `projects/spark/models/qwen3-vl-30b-a3b/model.yaml` — Apache-2.0, MoE ~3B active, warm
  auxiliary, `--no-mmap` forbidden (§7.3.3), 2 concurrent extractions (§7.3.4), a
  4-hour idle timer as the FALLBACK rather than the policy (§7.3.2).
* **Every unmeasured field is labelled `[UNMEASURED]`** and the staging procedure travels
  with the manifest. Admission PRICES a load from `kv_bytes_per_token` /
  `weight_bytes`; a guess there does not fail loudly, it over- or under-reserves, and the
  failure surfaces as the genius being pressured or as a load that fits and then OOMs
  mid-prefill. Tests assert the labels are present.
* `config/inference-topology.json` — the upgrade is declared `declared_not_enablable` with
  its `blocked_on` list; the legacy `factory-vision-12b` **H200 sidecar plane is retired**
  (one box, one gateway, one budget authority); `serving_discipline` records the §7.2/§7.3
  knobs where a deployer reads them.
* **§7.3.1 pre-warm at intake** — `api/main.py:prewarm_factory_vlm`, queued before the
  pipeline task so the alias load overlaps OCR/ingest instead of serialising in front of
  extraction. Fire-and-forget: a cold VLM is a slow job, never a rejected upload.
* **§7.3.8 OCR watchdog** — `ops/h200-ocr-watchdog.sh`. Probes the REAL parse path with a
  deadline, because a wedged OCR holds its port and answers nothing; a socket check
  reports it healthy, which is how the "Failed to fetch"/endless-extracting symptom stayed
  invisible. Distinguishes wedged from down, and refuses to restart on an inconclusive
  probe.

**Not done:** §7.3.5 (queue instead of burning the job's retry budget) and §7.3.6's
fail-closed reservation are scheduler changes in `projects/spark`; §7.4's session→slot
affinity and the latency gauges are declared in the topology but not implemented; §7.3.7's
post-boot bring-up is already substantially `ops/h200-server-bringup.sh` — what it needs
is a boot unit, not a second script.

---

## §8 — data flywheel

**§8.1 built:** `eval/synth_drawings.py`. A parametric sampler over six families (plate,
stepped plate, stepped shaft, flange, slotted plate, bracket — §5's ladder), rendered
through **§9's own `build_sheet`**, so training data and deliverable cannot drift into two
different ideas of a drawing. Degradations are the real failure modes: vertical callouts
(§3.2's 14 %), scan noise, skew, and pen overlays for the handwriting lane that has never
been measured because nothing was labelled — these are labelled by construction.

Pairs are honest in the direction that matters: the **image is derived from the IR**, never
the reverse, so a labelling error is not possible; and every sample is validated through
the real `parse_sketch_ir` and both real emitters before it is written.

**A fidelity gap it exposed, stated rather than hidden.** §9's auto-dimensioning is
deliberately exhaustive, so a flange comes out with eight per-hole X/Y callouts at
trigonometric precision (`b2·X 193.039`) where a draughtsman writes `8-Ø9 P.C.D 190`.
The pairs stay correct — the golden IR is exactly what the image was made from — but a
fine-tune on this corpus alone would learn to expect coordinates that real drawings never
carry. Closing it means teaching the DIMENSION layer to prefer a pattern callout; the
sampler already emits the `bolt_circle` feature that carries count and P.C.D.

**Not done:** §8.2 the QLoRA run, §8.3 the OCR recogniser fine-tune, §8.4 real golden
expansion. All three are training jobs on the Spark box.

---

## §9 — drawing output

`factory_kernel/emit_drawing.py`. Multi-view dimensioned DXF on separate layers
(VIEWS/HOLES/DIMS/TITLE — the first thing a shop does is turn our annotations off), title
block in the UI locale from `manufacturing`, **projection convention declared** (first
angle) because unlabelled projection is how a part gets mirrored, and an unspecified field
left blank rather than filled with a plausible default.

`uncovered_datums()` is §11-P6's round-trip property in its cheapest honest form: a
drawing that omits a datum cannot be re-ingested into the tree it came from, and the
omission is detectable without running the whole pipeline back over the sheet.

**Not done:** PDF output, and the full P6 round-trip (re-ingest the generated drawing
through the live pipeline and diff the IR) — that needs the pipeline, OCR and the VLM.

---

## §10 — pipeline spine

Two of the four duplicated branches were already unified (`03c91475`, `1e08767a`:
`finalize_verified`, `try_verified_repair`, `apply_cv_and_bolt_repair`). The remaining
work — routing every path through one linear post-vision spine ending in the §6
re-projection score — is where §5's per-view extraction and §6's targeted repair land, and
is the next change rather than part of this one.

---

## §11 gates — none claimed

| Phase | Gate | Blocked on |
|---|---|---|
| P0 | rotated-crop OCR ≥70 % | the 50-crop val set + a live Paddle sidecar |
| P0 | AP242 in the STEP header | a compile-sidecar run (the emitter is fixed and unit-tested) |
| P1 | v2 round-trips, goldens unchanged | **met locally** — emit goldens byte-identical, schema generated from `ir.py` |
| P2 | stepped-shaft/counterbore/slot goldens → correct STEP | needs the compile sidecar |
| P3 | re-projection IoU ≥0.9 on goldens | needs the golden corpus; threshold needs calibrating |
| P4 | measured KV terms, latency under load | the Spark box |
| P5 | fine-tuned VLM ≥ +15 facet points | a training run |
| P6 | generated drawing re-ingests to the same tree | the live pipeline |

---

## Pre-existing failures (not from this work)

Verified by stashing these changes and re-running:

* `kernel/tests/test_merge.py::test_parse_ocr_phi_misread_as_o_space`
* `vision/tests/test_cv_live.py::test_repair_disk_bolts_center_origin_frame`
* `vision/tests/test_pipeline_characterization.py` ×2 (an extra `cv_corroborated`
  provenance key vs the recorded golden)
* `eval/tests/test_build_ai_test_manifest.py::test_page_count_uses_pdfium_when_pymupdf_is_unavailable`
* `projects/spark` `test_shipped_manifests_enable.py` ×3 (`mmproj_missing` on the genius —
  a staging condition on this machine)

They are worth fixing; they are not this change's, and none of them touch the paths above.

---

## Addendum — 2026-09-03: the first real scoring run

Five customer drawings with ground-truth STLs were scored through the live lane. The
result reframes what the §11 gates are actually blocked on.

**Score: 0/5, every one reported as a vision failure. Not one of them was.** On
`complex_drawing_1` the model's own first line reads 495 x 660, the sheet says t6, and
the customer's STL is **495 x 660 x 6**. The part was read correctly and the entity
object was then closed with `]` instead of `}` — one character, at char 137,
**identically on three retries with three seeds**. Deterministic, so retrying could not
have helped, and the pipeline was discarding a correct reading over a bracket.

Built in response:

* `vision/json_repair.py` — deterministic SYNTAX-only repair (mismatched/missing
  closers, trailing commas, unquoted keys, single quotes, fences). It never guesses a
  value, inserts a field, or reinterprets a number; anything outside those rules still
  raises. A GBNF grammar remains the principled fix and the long-term answer — this
  serving build rejected the grammar offered, and a deterministic repair works on every
  backend and is testable offline.
* `eval/stl_ground_truth.py` + `eval/run_stl_gate.py` — score our solid against the
  customer's. Bbox catches wrong scale and aspect; volume catches missing material;
  volume-at-equal-bbox is where a dropped hole pattern shows up once the outline is
  right. Decisive in the negative, provisional in the positive: a green row means "not
  yet distinguished", not "identical".
* `api/main.py: log()` — a JA customer filename (`…坪井電機工業　株式会社…`) killed the whole
  job at the log line announcing it (`'charmap' codec can't encode…`, cp1252 console).
  The observability killed the work it existed to observe, on exactly the documents this
  product is for. Logging now degrades to a lossy line rather than raising.
  `PYTHONIOENCODING`/`-X utf8` is the other half and belongs to deployment.

**What this changes about the plan.** §11-P0's blocked-on list was written assuming
extraction quality was the frontier. On this evidence the frontier for at least part of
the corpus was PLUMBING — a serialisation bug, and a log line — sitting in front of
readings that were already right. The STL gate is now the cheapest instrument we have
for telling those two apart, and it should be run before any further extraction tuning
is prioritised.

**Not yet re-run:** the five pairs have not been re-scored since `json_repair` landed.
That is the immediate next measurement, and it needs a live VLM + OCR sidecar.
