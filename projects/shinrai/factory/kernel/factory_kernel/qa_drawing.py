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
    if rects and len(linears) >= 2:
        r = rects[0]
        w, h = float(r.width), float(r.height)
        if abs(w - linears[0]) > tol_mm:
            issues.append(f"width_mismatch: ir={w} ocr={linears[0]}")
        if abs(h - linears[1]) > tol_mm:
            issues.append(f"height_mismatch: ir={h} ocr={linears[1]}")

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
