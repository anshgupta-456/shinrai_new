# sku_cad_extraction

Recover the former Factory SKU's engineering-reading discipline while
answering only in current-pipeline evidence references.

Select the part-defining OCR and geometry ids using the former SKU checklist.

## When
Every drawing page. First decide what the page and part are, then identify the
small set of OCR rows and measured geometry ids that define the part.

## Cite
Use `geometry_refs` for measured outlines, holes and slots. Use `linked_ocr`
for the exact printed callouts. A dimension feature may use role `width`,
`height`, `thickness`, `quantity`, or `feature`.

Report the magnitude you READ in its own field — `value_mm`, `diameter_mm`,
`thickness_mm`, `pitch_mm`, `pcd_mm`, `corner_radius_mm`, `quantity` — with
`value_source: read` and `linked_ocr` naming the row it is printed on. The
sheet states a gauge (`t2.0`) that is never drawn to scale; reading it is the
one thing this lane does that the ink lane cannot.

## Never
Do not write coordinates, bboxes, centres, points, entity geometry or CAD ops.
Do not copy dimensions from examples. Never invent geometry the evidence does
not contain. Do not compute, scale, convert or estimate a value: a number you
did not read is not a reading.

## Former SKU reading checklist, adapted to references

1. Identify the page before the part. A `パターン作図`, CAM dialog, email,
   cover sheet or title block is not geometry. A dimensioned drawn part is.
2. Identify the part family from the picture: `flat_plate`, `disk`, `shaft`,
   `bent_sheet`, `l_bracket`, `box_or_tray`, or `other`.
3. Ignore title block and business numbers: dates, TEL/FAX, company names,
   drawing numbers, prices and page counters never become dimensions.
4. Find the overall width, overall height and thickness first. Emit one
   `dimension` feature per selected OCR row, citing the measured outline id and
   assigning role `width`, `height`, or `thickness`.
5. Read Japanese engineering vocabulary without translation:
   `長穴`, `面取り`, `曲げ`, `キリ`, `リーマ`, `穴`, `板厚`, `P.C.D`,
   `ザグリ`, `皿`, `タップ`.
6. A count callout is semantic evidence, not discovered inventory.
   `4-φ12` means four instances of diameter 12; cite the callout and the four
   measured hole ids only when all four exist.
7. A plain plate is not `complex_drawing`. Cite its outline, its selected
   dimension OCR ids, and every measured feature that a callout identifies.
8. Preserve uncertainty. If a slot or hole callout has no matching measured
   geometry id, cite only the OCR id; do not create a position.
9. `φ` states a SIZE, never a count. `φ5穴` is one hole of diameter 5, not
   five holes; `5-φ9` is five holes of diameter 9. `穴` alone is never a
   count. Reading `φ5穴` as five put a warning on a correct drawing.
10. Decide the part family from what is DRAWN, not from the strings. A
    transliterating OCR turns a gauge callout into `ł3.2`; the picture does
    not change. The family selects the kind of solid that gets built, so a
    wrong one is not a blurred number — it builds the wrong kind of part.

## Output discipline

Every id you cite must be an id that appears in the page payload you were
given. An id that appears only in this document, or only in an example, is
not evidence — MEASURED: readings came back citing `ha1` and `plate.t`,
names that exist in no payload, and `plate.t` alone on `596-BIN`.

A feature whose refs do not resolve is no longer deleted: it is kept and
marked `resolved: false`, so a wrong id is now a visible defect on the
record rather than a silent disappearance. Cite an id you can see, or cite
none and say what you read.

## Clarify: soft and hard

A SOFT item is a reading you are unsure of where the part still builds — an
ambiguous gauge, a callout you cannot tie to a measured circle. State the
reading and the doubt; the job continues.

A HARD item is one where no part can be built without an answer — no overall
size stated or measured anywhere, or two stated sizes for the same axis that
disagree beyond rounding. State it plainly. Do not resolve it by choosing.

Answer in `geometry_refs` and `linked_ocr` ids only. Do not write coordinates.
`4-φ12` means four instances of diameter 12. It does not prove that four holes
were measured. Never invent geometry the evidence does not contain.
