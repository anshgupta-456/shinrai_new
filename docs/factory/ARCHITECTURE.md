# FACTORY — Architecture

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Live pipeline (18 steps): [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md). File map: [`FACTORY-CAD-WORKING-TREE.md`](FACTORY-CAD-WORKING-TREE.md). Plan of record for switches: `CAD-ARCHITECTURE-PLAN-2026-09-05.md`.

## Layers

| Layer | Owns | Must NOT |
|-------|------|----------|
| Ingest OCR (PaddleOCR-jpn `:8209`) | Printed numbers: φ, `t=`, `n-φ`, W×H, chains | Hole *positions*, OpenSCAD |
| Ink (`ink_faces` / vector PDF / `ink_holes`) | Outline polygon, mm/px, drawn-hole centres | Invent millimetres without scale |
| Doc lane (PixelRAG / Unlimited-OCR markdown) | The sheet's text when the ink is unreadable: **translated** callouts (`**Hole:** 13 φ` for `穴は13φ`) and patterns stated in words, which `perimeter_holes` may place **only** via chains that balance against a side | Be believed on a COUNT alone. A described pattern whose chains do not resolve to exactly the stated N places **nothing** |
| Pipeline A (eng-parser → constraint graph → SketchIR) | First solid description when evidence is enough | **Finish a job alone.** It produces a candidate; Qwen always looks |
| Vision (Qwen3.5-9B `:8009`, JSON-schema bounded arrays) | Topology *proposals* — it sees **every** drawing | Final millimetres, bboxes, unbounded hole lists. **Replace a better read**: if its FINISHED output does not verify and Pipeline A's does, A's is kept (`kept_pipeline_a_over_vision`) |
| Gemma 4 26B (`:8003`, must already be warm) | QA look-only + designer brief | Rewrite geometry, cold-start from Factory |
| SketchIR (JSON) | Entities, features (holes/slots), ops, clarify | Executable CAD |
| Geometry kernel | Evidence rank, verify, CAD-J repair (incl. perimeter holes), emit | LLM calls |
| OpenSCAD / CadQuery emitters | Deterministic `.scad` / `build.py` / DXF from resolved model | Heuristic drop of a hole cut |
| Render `:8421` / Compile `:8422` | STL+PNG / STEP | Business logic |
| API + FE | Jobs, poll, Review, Three.js `model.stl` | Model weights |

## SketchIR v1 subset

JSON Schema: `projects/shinrai/factory/docs/sketchir-v1.schema.json` (kept beside the kernel that implements it, per `factory/kernel/README.md`)  
Pydantic models: `kernel/factory_kernel/ir.py`

### Root fields

- `units`: `"mm"` | `"in"`
- `view`: `"front"` | `"top"` | `"side"` | `"unknown"`
- `entities[]`: 2D geometry primitives
- `dimensions[]`: labeled constraints referencing entities
- `features[]`: holes, etc.
- `ops[]`: modeling operations (`extrude`)
- `clarify[]`: optional human-needed questions (vision or validator)

### Entity kinds

| Kind | Fields |
|------|--------|
| `rect` | `id`, `corner` [x,y], `width`, `height` |
| `circle` | `id`, `center` [x,y], `diameter` |
| `polygon` | `id`, `points` [[x,y], ...] closed |
| `line` | `id`, `start`, `end` |
| `arc` | `id`, `center`, `radius`, `start_angle`, `end_angle` (degrees) |

### Dimension kinds

| Type | Fields |
|------|--------|
| `linear` | `value`, `target` (entity id + `.w`/`.h`/`.d`/edge ref) |
| `diameter` | `value`, `target` (circle or hole id) |
| `radius` | `value`, `target` |

### Features

| Kind | Fields |
|------|--------|
| `hole` | `id`, `center` [x,y], `diameter` |

### Ops

| Kind | Fields |
|------|--------|
| `extrude` | `profile` (entity id), `height` |

## Trust boundaries

1. Vision output is **untrusted** until validated against SketchIR schema.
2. Kernel resolves numeric geometry; emitter never reads raw VLM text.
3. OpenSCAD runs in an **isolated GPL sidecar** — we generate scripts only.
4. Missing required fields → `clarify[]` populated; job status `needs_clarify`.
5. **A count is not a position.** `_expected_feature_count` feeds `constraint_graph._repair_hole_count`, which lays holes out in a ROW to reach whatever number it is handed, so a count read from prose is deliberately kept out of it and reported instead (`holes_described_not_placed`). Features are placed only where the drawing says **where** — ink, a coordinate, or a chain that balances against the part's own side.
6. **Holes placed from a description announce themselves.** `margin_pitch_chain` provenance, and `holes_placed_from_description` is a **standing note** re-derived from `ir.metadata` at every commit point, because the clarify list is rebuilt at each of them and a one-off entry does not survive.
7. **A joined multi-part document is verified like any other.** `_verify_joined_document` runs last, on the geometry that ships; child reports are stale by then (repairs and hole layout both run after them) and cannot stand in.

## Model residency (cold vs warm)

| Model | Role | Residency | Factory behaviour |
|-------|------|-----------|-------------------|
| **Gemma 4 26B** (`FACTORY_GENIUS_URL`) | Product genius + Factory QA / default `gemma` backend | **WARM required** | Probe only. Never cold-start from Factory. |
| **Gemma 4 12B** (`FACTORY_12B_VISION_URL` :8005) | Doc’s fast Factory vision reader (`FACTORY_VISION_BACKEND=gemma12b`) | **COLD OK** | Auto-warm on demand via warm agent `POST /warm-12b` → `ops/h200-start-gemma12b-8005.sh` (sidecar). Weights: latest **QAT UD-Q4_K_XL** + `mmproj-F16` from `unsloth/gemma-4-12B-it-qat-GGUF` (`ops/h200-download-gemma12b-qat-q4.sh`). Do **not** Spark-`warm12` under `max_llm_residents=1` (demotes genius). |
| **Qwen3.5-9B** (`FACTORY_QWEN9B_VL_URL`) | Factory extract worker — **every** drawing | **COLD OK** | Auto-warm via `:8098` `/warm`. |
| Pipeline A (eng-parser) | Deterministic candidate IR | No model | Always runs first; Qwen still always looks. |

See `vision/gemma_residency.py`, `vision/gemma12b_auto_warm.py`, `vision/qwen_auto_warm.py`.
Health (`GET /health`) reports residency policy + live probes.

To use the 12B path: set `FACTORY_VISION_BACKEND=gemma12b` and
`FACTORY_12B_VISION_URL=http://host.docker.internal:8005/v1` (restart warm agent after pull).
## Ports (default)

- API: `8420`
- Render sidecar: `8421`
- Frontend dev: `8422`

## On-prem

Vision calls `FACTORY_GENIUS_URL` (default `http://host.docker.internal:8003/v1`).
No sketch egress to cloud APIs.
