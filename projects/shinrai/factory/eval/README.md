# FACTORY eval

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

## Gates

| Script | Scope |
|--------|--------|
| `run_eval.py` | 5 IR JSON fixtures → parse + OpenSCAD emit |
| `run_sketch_eval.py` | 14 handwritten sketch PNGs + optional TrOCR val |
| `sketch_synth.py` | Build/update the sketch corpus from fixtures |

## WS verification (2026-07-01)

```
kernel pytest:           25/25
IR fixtures:              5/5
handwritten-sketch:      14/14  (ir + ocr + api per sample)
trocr-engineering val:    7/50  (14% — rotated dimension crops; baseline OCR lane)
```

TrOCR gate threshold defaults to 10% (`FACTORY_TROCR_MIN_PASS`); raise as Paddle/OCR improves on rotated engineering text.

Hybrid vision gate: set `FACTORY_EVAL_GATE=all` and `FACTORY_GENIUS_URL` when the genius stack is available.
