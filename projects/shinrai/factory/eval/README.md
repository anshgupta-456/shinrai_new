# FACTORY eval

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

## Gates

| Script | Scope |
|--------|--------|
| `run_eval.py` | 5 IR JSON fixtures → parse + OpenSCAD emit |
| `run_sketch_eval.py` | 14 handwritten sketch PNGs + optional TrOCR val |
| `sketch_synth.py` | Build/update the sketch corpus from fixtures |
| `run_stl_gate.py` | drawing + STL pairs through the live factory API → silhouette IoU per pair; the final arbiter (a green row is "not yet distinguished", the silhouette makes it a PASS) |
| `phase0_ab.py` | the STL gate under base / crops / eud / crops+eud via the `x-factory-switches` header (API needs `FACTORY_ALLOW_SWITCH_OVERRIDES=1`); grammar verdicts read from the extraction records; the IoU distribution → a suggested `MIN_VIEW_IOU` |

## Laptop gates (2026-09-05)

```
kernel pytest:   617 pass / 1 pre-existing (test_parse_ocr_phi_misread_as_o_space)
vision pytest:   364 pass / 1 pre-existing (test_repair_disk_bolts_center_origin_frame)
api pytest:       10 pass
eval pytest:      42 pass
```

Nothing above is a measurement on real drawings: the 2026-09-04 re-score was 0/5 on the
customer pairs (`docs/factory/STL-RESCORE-2026-09-04.md`), every recorded failure now
replays correctly on synthetic sheets, and Phase 0 of
`docs/factory/CAD-ARCHITECTURE-PLAN-2026-09-05.md` is the run that decides the defaults.

## WS verification (2026-07-01)

```
kernel pytest:           25/25
IR fixtures:              5/5
handwritten-sketch:      14/14  (ir + ocr + api per sample)
trocr-engineering val:    7/50  (14% — rotated dimension crops; baseline OCR lane)
```

TrOCR gate threshold defaults to 10% (`FACTORY_TROCR_MIN_PASS`); raise as Paddle/OCR improves on rotated engineering text.

Hybrid vision gate: set `FACTORY_EVAL_GATE=all` and `FACTORY_GENIUS_URL` when the genius stack is available.
