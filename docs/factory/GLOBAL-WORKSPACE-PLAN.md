# Factory Global Workspace Plan

## Decision

SHINRAI Factory will build a **functional CAD global workspace**, not claim to
reproduce Anthropic's internal J-space or human consciousness. The workspace is
an explicit, typed, evidence-carrying construction plan shared by the document,
vision, geometry, CAD, QA, and quotation stages.

Manufacturing truth remains:

`source evidence -> constrained SketchIR -> deterministic verification -> CadQuery/OpenSCAD -> STEP/DXF`

No VLM, image-to-mesh, world model, or text-to-3D service may bypass that path
or make a job quote-ready by itself.

## Why this is the right interpretation of the research

Anthropic's Jacobian-lens work identifies a model-internal, limited-capacity
representation that can be reported, deliberately controlled, reused across
tasks, and broadcast to many subsystems. That is useful inspiration, but it is
not a deployable API for SHINRAI's current GGUF/llama.cpp serving path. A true
J-lens experiment requires access to a full differentiable transformer and
gradients; it is an offline research/evaluation tool, not the Factory control
plane.

SenseNova-Vision's unified visual generation supports useful capabilities for
the evaluation lane: OCR/localization, segmentation, dense geometry, and
multi-view geometry. Its current Hugging Face model card is **CC-BY-NC-4.0**.
It is therefore excluded from the commercial on-prem production path unless a
commercial license is obtained and recorded. It can be benchmarked only in a
separate evaluation environment under the applicable terms.

## Current state and the gap

`vision/cad_j_planner.py` creates a CAD-J reflection containing part type,
dimensions, features, unknowns, and a next action. Pipeline A now also builds a
typed `CADWorkspace` before `ir_from_constraints` emits geometry, including
page completeness, evidence, facts, and blocking routing. The VLM fallback still
needs the same workspace attachment before its candidate is accepted.

The remaining implementation must carry the same workspace contract through
the VLM fallback and quote path, so no later stage can bypass it.

## Model pool policy

Complex jobs use sequential model turns with a shared evidence bundle:

`Gemma 12B native vision -> SenseNova 7B geometry check -> Gemma 26B deep verifier -> deterministic CAD`

The 12B model is the fast page reader. SenseNova is evaluation-only until its
commercial license is recorded. The 26B model arbitrates disagreement and
handles hard Japanese or multi-view cases. All three are proposals or review
signals; only verified SketchIR may reach CAD emission. The WS controller
`ops/ws-factory-model-pool.sh` makes GPU ownership exclusive and restores the
product stack after an evaluation command.

## The Factory Cognitive Workspace

```text
Email/file intake
  -> immutable case + source files
  -> all-page OCR/layout/vision evidence
  -> CAD workspace (facts, alternatives, unknowns, risks, plan)
  -> candidate SketchIR proposals
  -> deterministic geometry/compile checks
  -> human decision only for material ambiguity
  -> verified manufacturing package
  -> similar-job retrieval + quote draft
  -> HMAC approval before external send
```

### Required typed records

| Record | Owner | Required fields |
| --- | --- | --- |
| Evidence | deterministic extractor or VLM proposal | value, unit, page, bbox, source text/image, confidence, extraction method |
| Fact | workspace resolver | evidence IDs, confidence, status `confirmed|candidate|conflict|unknown` |
| Hypothesis | geometry planner | SketchIR fragment, assumption list, expected views/features, score |
| Contradiction | verifier | conflicting evidence IDs, severity, operator question |
| Design plan | workspace planner | selected hypothesis, ordered CAD operations, review/emit decision |
| Outcome | compile and QA | STEP/DXF/STL state, bounds, volume, verification results, disposition |

Only `confirmed` facts with compatible units and non-conflicting evidence may
flow into a quote-ready SketchIR. A model can propose a fact or hypothesis but
never mark it confirmed.

### Specialist workers

| Stage | Production owner | Evaluation-only extensions |
| --- | --- | --- |
| Page understanding | Unlimited-OCR, layout extraction, Gemma 4 vision | SenseNova structured OCR/localization after license review |
| Multi-view alignment | deterministic page/view graph + Gemma proposal | SenseNova point-map/camera-pose probes |
| CAD planning | Pipeline A constraint graph then Gemma fallback | CAD-Coder/Qwen workers proposing SketchIR only |
| Geometry | SketchIR resolver, CadQuery, OpenSCAD | none |
| QA | deterministic verify, compile metrics, drawing QA | independent VLM critique, never a sole pass gate |

### Human-in-the-loop policy

The system asks the operator only when the workspace contains a material
unknown or conflict: dimensional ambiguity, view alignment conflict, missing
bend radius/angle, missing hole position evidence, uncertain material/finish,
multi-part scope, or a failed geometry check. It presents the affected drawing
region, the two or three competing interpretations, and the impact on the CAD
model. It does not show internal prompts or generic guides.

## Delivery sequence and gates

1. **Workspace contract.** Add a versioned `CADWorkspace` schema and build it
   from existing constraint-graph, document, and annotation provenance. Gate:
   fixtures preserve page/bbox evidence for every modeled dimension.
2. **Active routing.** Make its `next_action` choose deterministic emit,
   independent critique, repair, or operator review before emission. Gate:
   every hard unknown blocks `quote_ready`; no route can silently downgrade it.
3. **Hypothesis evaluation.** Compare at least two constrained SketchIR
   candidates when sources conflict. Gate: selected candidate wins deterministic
   checks and its rejected alternatives are retained for audit.
4. **Model benchmark.** Run Gemma baseline versus eligible workers over all 69
   customer PDFs. Record ready rate by tier, zero false-ready rate, verify score,
   latency, source-evidence coverage, and operator-question rate. A model is
   promoted only if it improves the baseline without increasing false-ready
   output.
5. **Reflection training research.** Export only consented, redacted review
   traces. Evaluate counterfactual reflection/SFT offline against a held-out
   corpus. Do not train on customer data or deploy a steering intervention until
   it beats the frozen baseline and passes safety review.

## Explicit non-goals

- Do not call image-to-3D meshes manufacturing CAD.
- Do not use SenseNova-Vision in the commercial product under its current
  non-commercial license.
- Do not expose chain-of-thought. The operator receives a compact evidence and
  decision record instead.
- Do not promise an exact model when source views or dimensions are missing.
  Ask the focused question, then regenerate and verify.

## Primary research

- [Anthropic: Verbalizable Representations Form a Global Workspace in Language Models](https://transformer-circuits.pub/2026/workspace/index.html)
- [Anthropic Jacobian-lens reference implementation](https://github.com/anthropics/jacobian-lens)
- [SenseNova-Vision paper](https://huggingface.co/papers/2607.06560)
- [SenseNova-Vision-7B-MoT model card and license](https://huggingface.co/sensenova/SenseNova-Vision-7B-MoT)
