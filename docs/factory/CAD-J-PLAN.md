# CAD-J Plan — Factory internal workspace for manufacturing CAD

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

> Binding supplement to `ARCHITECTURE.md` + `ROADMAP.md`. On-prem only; no cloud LLM on tenant drawings.
> Live 18-step map: [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md).
> Repair operator order today: **perimeter holes before hole-count**; bend→L is **page-local**
> (`_repair_child_page`) so a joined document cannot collapse to one L.

## BLUF

We **do not** edit J-space as a magical blob. We **do** build a **CAD-J workspace**: an explicit, auditable internal state biased toward **drawing primitives → constraints → CAD features → executable CadQuery/OpenSCAD → STEP validation**.

Runtime today: deterministic JSON reflection on every job (`metadata.cad_j`). Training tomorrow: counterfactual-reflection SFT on WS (`eval/export_cad_j_traces.py` → QLoRA). Steering/J-lens: **eval-gated offline only** — final gate is always STEP + verify score, not latent plots.

## Sacred policy (non-negotiable)

```text
If a dimension is missing, occluded, handwritten-ambiguous, or geometrically inconsistent:
  emit UNKNOWN / NEED_REVIEW — never fabricate.
```

Enforced by: `clarify_policy.is_hard()`, Pipeline A `unresolved[]`, CAD-J `unknowns[]` + `next_action: need_review|ask_operator`.

## Internal concept clusters → SHINRAI modules

| CAD-J cluster | Factory module | Status |
|---------------|----------------|--------|
| `units / scale / projection` | `engineering_parser/`, `document_context.py`, SketchIR `units`/`view` | Shipped (heuristic) |
| `outline graph` | `engineering_parser/lines.py`, VLM topology (`extract_sketch_qwen9b.py`) | Partial |
| `dimension graph` | `constraint_graph.py` + `merge.parse_ocr_dimensions` | Shipped (flat nodes; no relational edges yet) |
| `feature sequence` | SketchIR `entities[]`/`features[]`/`ops[]` + `ir_from_constraints.py` | Shipped (plate/hole/shaft/bend) |
| `uncertainty state` | `clarify[]`, `annotations[]`, CAD-J `unknowns[]` | Shipped (runtime) |
| `script target` | `emit_openscad.py`, `emit_cadquery.py`, `compile/` STEP AP242 | Shipped |

## System architecture (live)

```text
PDF/Image
  ↓ ingest OCR + Unlimited-OCR / PixelRAG (doc lane)
  ↓ page catalog (one part vs many; lone-page split; padded crops + sheet notes)
  ↓ Pipeline A: engineering_parser → ink holes → constraint_graph → ir_from_constraints
  ↓ (if conf < 0.72) VLM Worker (qwen9b default on :8009) + Designer brief
  ↓ drawing_task_plan + CAD-J reflection (cad_j_planner.py)
  ↓ child CAD-J (same operators a one-page job gets) · described/perimeter holes before join
  ↓ SketchIR → verify last on a join → task_reverify / qa_reverify (26B look-only)
  ↓ emit OpenSCAD + CadQuery → factory-compile STEP/DXF
  ↓ Geometry QA (verify_report; STEP when ready)
  ↓ repair loop: operator PATCH /ir OR needs_clarify (draft STL may still emit)
```

## Runtime CAD-J JSON (every job)

Attached at `ir.metadata.cad_j`:

```json
{
  "reflection": {
    "interruption_question": "What are you currently using as the CAD construction plan?",
    "target_reflection": {
      "part_type": "sheet_metal_plate",
      "units": "mm",
      "thickness": 10,
      "primary_view": "front",
      "features": [{"type": "base_plate", "width": 120, "height": 80}],
      "unknowns": [{"field": "plate_dims_missing", "policy": "ask_or_flag_do_not_guess"}],
      "next_action": "need_review",
      "confidence": 0.38
    },
    "policy": "never_fabricate_missing_dimensions"
  },
  "output": {
    "cad_ir": "present",
    "cadquery_script": "pending",
    "qa_checks": {"dimension_match": false, "step_export": false, "ambiguous_fields": []}
  },
  "version": "1"
}
```

Env: `FACTORY_CAD_J=1` (default on).

## Training track (WS, eval-gated)

### Phase 1 — SFT pairs (now)

Export from eval + operator-verified jobs:

```bash
uv run python projects/shinrai/factory/eval/export_cad_j_traces.py \
  --report /mnt/e/ai/datasets/factory/complex-eval-*/ai_test_report.json \
  --out /mnt/e/ai/datasets/factory/cad-j-traces/complex.jsonl
```

Record shape = counterfactual reflection + optional `cad_ir` + `qa_checks` (see `cad_j_planner.reflection_training_record`).

### Phase 2 — QLoRA on open weights (founder-gated)

| Role | Model (on-prem) | Task |
|------|-----------------|------|
| Visual front-end | Qwen3.5-9B vision (`:8009`) | Page → primitives + layout |
| Doc structure | Unlimited-OCR + PixelRAG (MOCR direction) | Tables/diagrams/handwriting lanes |
| CAD script | Qwen coder class (eval lane) | CadQuery synthesis from SketchIR |
| Planner reflection | Same Worker + reflection SFT | Interrupted-plan JSON |

Train on: `image + OCR + primitives → CAD-J reflection → SketchIR → CadQuery → QA`.

### Phase 3 — Representation interventions (research only)

| Method | Factory use | Gate |
|--------|-------------|------|
| J-lens / Jacobian lens | Detect silent concepts: hole, bend, M6, missing dim | Offline probe; no prod steering until eval lift |
| SAE sparse steering | Suppress guess features; boost constraint-complete | A/B on ai-test-data ready-rate |
| ReFT hidden interventions | Low-rank CAD-planning adapters | Compare vs QLoRA on STEP validity |

**Judge:** final CAD validity (STEP + verify), not hidden-state aesthetics.

## Gaps vs full CAD-J (open)

1. **Relational constraint graph** — edges (concentric, parallel, equal-length); today flat OCR nodes.
2. **Automated repair loop** — verify failure → IR mutation → re-emit (today: clarify + human).
3. **MOCR-class graphics parser** — first-class diagram/bbox lanes beyond PixelRAG markdown.
4. **Counterfactual reflection training corpus** — export path exists; corpus build + QLoRA run queued.
5. **J-lens monitoring** — not started; requires WS research window.

## Eval gates (unchanged)

| Tier | Ready target |
|------|--------------|
| easy | ≥8/10 |
| standard | ≥6/10 |
| complex | ≥4/10 |

CAD-J is successful when **ready-rate rises without wrong-CAD** (zero fabricated dimensions on clarify/fail cases).

## References

- Anthropic global workspace / J-lens (pattern only; on-prem implementation ours)
- Qwen2.5-VL / Qwen3-VL — doc+diagram parsing
- MOCR (2026) — multimodal structured OCR direction for PixelRAG lane
- QLoRA / ReFT — WS fine-tune when founder gates Phase 2
- CAD-Coder / Text-to-CadQuery — validates CadQuery+STEP validation loop
