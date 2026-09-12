"""Drawing QA — OCR vs IR dimension parity (Pipeline A gate).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from dataclasses import dataclass, field

from factory_kernel.ir import SketchIR
from factory_kernel.merge import parse_ocr_dimensions
from factory_kernel.verify import _expected_feature_count, _ir_feature_count


@dataclass
class QaDrawingReport:
    ok: bool
    issues: list[str] = field(default_factory=list)
    score: float = 1.0

    def to_dict(self) -> dict:
        return {"ok": self.ok, "issues": self.issues, "score": self.score}


def qa_drawing_parity(
    ir: SketchIR,
    ocr_text: str,
    *,
    tol_mm: float = 0.5,
) -> QaDrawingReport:
    """Check OCR dimension parity against resolved IR entities."""
    issues: list[str] = []
    ocr_dims = parse_ocr_dimensions(ocr_text)
    linears = sorted({d.value for d in ocr_dims if d.kind == "linear"}, reverse=True)

    rects = [e for e in ir.entities if e.kind == "rect"]
    if rects:
        r = rects[0]
        w, h = float(r.width), float(r.height)
        # WHAT THE SHEET CALLS THE PLATE, before what it merely mentions. A label says
        # WHICH dimension a number is, which is stronger evidence than a bare pair --
        # the slot-callout reader already holds that rule. MEASURED 2026-09-12 on
        # 162-260701-940-BIN: the only bare linears the text yields are the slot's
        # `10 x 20`, so an 80 x 150 plate the reader had sized correctly was scored
        # `width_mismatch ir=80 ocr=20`, parity fell to 0.70, and a verified reading
        # was thrown away for a vision model that found nothing.
        from factory_kernel.ir_from_constraints import labelled_overall

        stated = labelled_overall(ocr_text)
        if stated is not None:
            sw, sh = stated
            # THE LABEL'S NUMBERS, IN THE ORIENTATION THE PLATE ACTUALLY HAS. A label
            # written the wrong way round is transposed by the drawing upstream
            # (`_plate_dims`, `extent_oriented_by_drawing`), and a parity check that
            # then held the plate to the label's ORDER re-created the mismatch the
            # transposition had just resolved -- MEASURED 2026-09-13 on
            # 590-260625-9253-MH: plate 40 x 50, label `50 / 40`, `width_mismatch
            # ir=40 ocr=50`, and a correct reading sent to the VLM again. Parity is
            # about the two numbers; the drawing settled which is which.
            straight = abs(w - sw) <= tol_mm and abs(h - sh) <= tol_mm
            flipped = abs(w - sh) <= tol_mm and abs(h - sw) <= tol_mm
            if not (straight or flipped):
                if abs(w - sw) > tol_mm:
                    issues.append(f"width_mismatch: ir={w} ocr={sw}")
                if abs(h - sh) > tol_mm:
                    issues.append(f"height_mismatch: ir={h} ocr={sh}")
        elif len(linears) >= 2:
            # Bare numbers carry no orientation, so neither does this comparison: the
            # plate's larger side against the larger number. The old form matched
            # WIDTH to the largest linear, which is right for a landscape plate and
            # calls every portrait one a mismatch on both axes.
            big, small = max(w, h), min(w, h)
            if abs(big - linears[0]) > tol_mm:
                issues.append(f"width_mismatch: ir={big} ocr={linears[0]}")
            if abs(small - linears[1]) > tol_mm:
                issues.append(f"height_mismatch: ir={small} ocr={linears[1]}")

    thickness_ocr = [d.value for d in ocr_dims if d.kind == "thickness"]
    extrude_heights = [op.height for op in ir.ops if op.kind == "extrude"]
    if thickness_ocr and extrude_heights:
        if abs(extrude_heights[0] - thickness_ocr[0]) > tol_mm:
            issues.append(
                f"thickness_mismatch: ir={extrude_heights[0]} ocr={thickness_ocr[0]}"
            )

    expected = _expected_feature_count(ocr_text)
    actual = _ir_feature_count(ir)
    if expected >= 2 and actual + 1 < expected:
        issues.append(f"hole_count_mismatch: expected~{expected} actual={actual}")

    score = max(0.0, 1.0 - 0.15 * len(issues))
    return QaDrawingReport(ok=len(issues) == 0, issues=issues, score=round(score, 3))
