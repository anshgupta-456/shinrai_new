# FACTORY — Architecture

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

## Layers

| Layer | Owns | Must NOT |
|-------|------|----------|
| Vision (Gemma 4 + mmproj) | Entity labels, dimension readings, unit hints | Final coordinates, OpenSCAD syntax |
| SketchIR (JSON) | Entities, constraints, units, ops | Executable code |
| Geometry kernel | Exact lengths, topology, 2D profiles, extrusions | LLM calls |
| OpenSCAD emitter | Deterministic `.scad` from resolved model | Heuristic fixups without user confirm |
| Render sidecar | `openscad -o preview.png` / `.stl` | Business logic |
| API + FE | Jobs, preview, copy | Model weights |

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

## Model residency (cold vs warm)

| Model | Role | Residency | Factory behaviour |
|-------|------|-----------|-------------------|
| **Gemma 4 26B** (`FACTORY_GENIUS_URL`) | Product genius + Factory QA / default `gemma` backend | **WARM required** | Probe only. Never cold-start from Factory. |
| **Gemma 4 12B** (`FACTORY_12B_VISION_URL` :8005) | Doc’s fast Factory vision reader (`FACTORY_VISION_BACKEND=gemma12b`) | **COLD OK** | Auto-warm on demand via warm agent `POST /warm-12b` → `ops/h200-start-gemma12b-8005.sh` (sidecar). Weights: latest **QAT UD-Q4_K_XL** + `mmproj-F16` from `unsloth/gemma-4-12B-it-qat-GGUF` (`ops/h200-download-gemma12b-qat-q4.sh`). Do **not** Spark-`warm12` under `max_llm_residents=1` (demotes genius). |
| **Qwen3.5-9B** (`FACTORY_QWEN9B_VL_URL`) | Factory VLM fallback when Pipeline A misses | **COLD OK** | Auto-warm via `:8098` `/warm`. |
| Pipeline A (eng-parser) | Deterministic extract | No model | Preferred path; skips VLM when confidence ≥ gate. |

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
