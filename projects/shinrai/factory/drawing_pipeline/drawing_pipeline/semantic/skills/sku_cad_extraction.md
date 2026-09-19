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

## Never
Do not write coordinates, bboxes, centres, points, entity geometry or CAD ops.
Do not copy dimensions from examples. Never invent geometry the evidence does
not contain.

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

Answer in `geometry_refs` and `linked_ocr` ids only. Do not write coordinates.
`4-φ12` means four instances of diameter 12. It does not prove that four holes
were measured. Never invent geometry the evidence does not contain.
