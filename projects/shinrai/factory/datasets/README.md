# FACTORY sketch datasets

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

## Corpora

### 1. `handwritten-sketch` (synthetic, verifiable)

Generated from SHINRAI SketchIR fixtures with handwritten-style dimension callouts
(φ, mm, t=, 厚=). Each sample ships:

- `images/<id>.png` — raster sketch
- `ir/<id>.json` — ground-truth SketchIR
- `manifest.json` — expected dimensions + OpenSCAD needles

Build:

```bash
python3 projects/shinrai/factory/eval/sketch_synth.py /mnt/e/ai/datasets/factory/handwritten-sketch
```

### 2. `trocr-engineering` (external, CC-BY-4.0)

[Zenodo 10.5281/zenodo.17954161](https://doi.org/10.5281/zenodo.17954161) — 2,000 engineering
dimension OCR crops (rotated/noisy). Used to verify the ingest OCR lane reads
dimension strings; not full geometry sketches.

## WS staging

```bash
bash ops/ws-factory-datasets-fetch.sh   # on WS
bash ops/ws-factory-sketch-verify.sh      # run all gates
```

Mac staging (thin terminal):

```bash
bash ops/ws-factory-datasets-fetch.sh   # via ssh shristyverse-win → wsl
```

## Eval gates

| Gate | What it proves |
|------|----------------|
| `ir` | Ground-truth SketchIR parses + emits OpenSCAD |
| `ocr` | Ingest reads painted dimension labels on synth sketches |
| `api` | Factory sidecar `/jobs/from-ir` → ready + SCAD |
| `hybrid` | Vision + ingest merge (requires genius on WS) |
| trocr val | OCR recall on 50 Zenodo val crops (default limit) |

## Optional: CADSketchNet hand-drawn (manual)

[CADSketchNet Dataset-B](https://bharadwaj-manda.github.io/CADSketchNet/) — 801 hand-drawn
mechanical sketches (3D retrieval benchmark; **no dimension labels**). Useful for vision
topology smoke only; not wired into automated dimension verification.
