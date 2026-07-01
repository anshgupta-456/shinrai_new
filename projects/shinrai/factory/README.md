# FACTORY — Sketch → OpenSCAD (SHINRAI product SKU)

Producer: **SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**

**FACTORY** is the third SHINRAI product (`/factory/*`), alongside Corporate and Education.
It converts dimensioned hand sketches into validated **OpenSCAD** scripts with server-rendered preview.

## Trust model (hybrid extraction)

| Layer | Owns |
|-------|------|
| **Ingest / OCR** (PaddleOCR-jpn via sidecar) | Labeled dimension *numbers* — φ, R, t=, mm |
| **Gemma 4 vision** | Topology — rects, holes, extrude intent |
| **factory_kernel** | Exact geometry + deterministic `.scad` emit |

Vision proposes structure; OCR corrects numeric readings; the kernel fails closed on ambiguity.

## SHINRAI integration

- **FE:** `/factory/sketch` in the product shell (`AppChrome` FACTORY nav)
- **BE:** `POST /agent/factory/jobs` (product header must be `factory`)
- **Sidecar:** `factory:8420` + `factory-render:8421` in `deploy/product/docker-compose.yml`

## Dev

```bash
# Kernel + merge tests (no GPU)
cd projects/shinrai/factory/kernel && uv sync && uv run pytest -q

# Eval (IR fixtures)
cd projects/shinrai/factory/kernel && uv run python ../eval/run_eval.py

# WS sketch dataset — fetch + verify all samples
bash ops/ws-factory-datasets-fetch.sh
bash ops/ws-factory-sketch-verify.sh
```

Datasets: `/mnt/e/ai/datasets/factory/` — see `datasets/README.md` and `eval/README.md`.

## Layout

| Path | Role |
|------|------|
| `kernel/factory_kernel/` | SketchIR, merge, resolve, OpenSCAD emit |
| `vision/` | Gemma vision + hybrid orchestration |
| `api/` | FastAPI job pipeline `:8420` |
| `render/` | OpenSCAD GPL sidecar `:8421` |
| `eval/` | Fixture + tolerance eval |

Standalone prototype lived at `projects/dimdraft/` (deprecated — use this tree).
