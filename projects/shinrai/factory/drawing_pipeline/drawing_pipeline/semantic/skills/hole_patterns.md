# hole_patterns

`4-φ12` plus four same-radius members is one hole_pattern, count 4.

## When
`4-φ12` plus four `same_radius` / `rectangular_arrangement` members.

## Cite
One `hole_pattern`, count 4, `geometry_refs` those four hole ids, `linked_ocr` the callout.

## Never
Do not emit four extra holes. Count is the callout, not a discovered inventory.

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
