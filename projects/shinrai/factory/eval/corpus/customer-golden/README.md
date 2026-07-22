# Customer-corpus golden labels (R-2)

25 tier-stratified drawings (easy 11 / standard 9 / complex 5) from the
AIテストデータ corpus. This is the labeling kit that turns layer-P proxies into real
accuracy numbers ([HITL benchmark spec](../../../../../../docs/evaluation/hitl-benchmark.md) §4).

## How to label one drawing (~5–10 min)

1. Open `images/<id>-p1.png` (and p2/p3 for multi-page) beside `ir-stub/<id>.json`.
2. The stub is pre-filled with the current pipeline extraction — **correct it to
   match the drawing**, do not trust it:
   - `entities[]` — the outline(s): rect corner/width/height, circle center/diameter.
   - `features[]` — every hole: `center` [x, y] mm from the plate's bottom-left
     corner, `diameter` mm. Add missed holes, delete phantoms.
   - `dimensions[]` — every labeled value on the drawing.
   - `ops[]` — extrude height = plate thickness.
   - `eng` — material / thickness_mm / quantity / tolerance / notes as written
     (Japanese as-is; do not translate).
3. A value that is genuinely unreadable: set it `null` and append its id to
   `_labeling.unreadable`.
4. Set `_labeling.status` to `"verified"`. Unverified files are never scored.

## Rules

- Label what the DRAWING says, not what is manufacturable or plausible.
- Positions from the plate's bottom-left corner, mm, y up.
- Two annotators per drawing where possible; disagreement > 2 % on a value →
  discuss before verifying (spec target: inter-annotator agreement ≥ 0.85).
- Never edit files under `images/`.

## Scoring

```bash
# predictions vs verified goldens (only status=verified files count)
python eval/hitl_metrics.py --pred-dir <preds> --golden-dir eval/corpus/customer-golden/ir-stub
```

The stub→verified diff is itself the measured per-drawing edit distance — keep the
original stubs in git history so the correction effort is recoverable.
