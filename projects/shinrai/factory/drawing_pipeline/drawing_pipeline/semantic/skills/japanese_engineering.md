# japanese_engineering

Preserve original Japanese. Never pre-translate. 曲げ · キリ · リーマ · 長穴 · 面取り · 穴 · 板厚 · P.C.D.

## When
JIS vocabulary on the sheet: 曲げ · キリ · リーマ · 長穴 · 面取り · 穴 · 板厚 · P.C.D.

## Cite
Keep `original_text`. Feature type in English is allowed; the source string stays Japanese.

## Never
Never pre-translate. Test 4 is 面取り verbatim.

`4-φ12` means four instances of diameter 12. It does **not** mean four holes exist.
Find the corresponding geometry evidence. Where correspondence cannot be established, say so and preserve the uncertainty.
Never invent geometry the evidence does not contain.
Answer in geometry_refs and linked_ocr ids only.
Report a number you READ on the sheet in its own field — value_mm, diameter_mm,
thickness_mm, pitch_mm, pcd_mm, corner_radius_mm or quantity — with value_source
set to `read` and linked_ocr naming the row you read it from.
Do not compute, scale, convert or estimate a value. If the sheet does not state
it, leave the field out; the ink lane measures it.
Do not write bbox, center, points, x, y, cx, cy, width_px, height_px or radius_px.
You do not know where anything is; the ink lane does.
