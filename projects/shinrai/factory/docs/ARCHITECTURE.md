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

JSON Schema: [`sketchir-v1.schema.json`](sketchir-v1.schema.json)  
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

## Ports (default)

- API: `8420`
- Render sidecar: `8421`
- Frontend dev: `8422`

## On-prem

Vision calls `FACTORY_GENIUS_URL` (default `http://host.docker.internal:8090/v1` — the on-prem AI
gateway). The shipped container and the product deploy **override** this to the *direct* genius
(`:8003` on host / `llm-genius:8080` in-network) because the shared `:8090` gateway hangs on OpenAI
`tool_calls`; both address the same Gemma genius. See `docs/deployment/gpu.md`
("`:8003` (gateway alias via `:8090`)") and `PIPELINE.md`. No sketch egress to cloud APIs.
