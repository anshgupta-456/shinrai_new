"""Deterministic extraction of the engineering annotation layer — material, tolerance,
and manufacturing/handwritten instructions — from OCR text.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

OCR owns printed text, so it owns these too: material grades, general tolerances, and
process notes are printed/pen strings a VLM reads unreliably but PaddleOCR reads well.
This parses what is WRITTEN and fills the EUD's material / annotations / handwritten_notes
— TRUST-safe (never fabricates; only structures text the OCR already found). Additive:
it never overwrites a value the model already produced.
"""
from __future__ import annotations

import re

from eud import AnnotationNote, EngineeringUnderstandingDocument, HandwrittenInstruction

_MATERIALS = [
    "SUS316L", "SUS304", "SUS316", "SS304", "SS316", "SPHC", "SPCC", "SECC", "SGCC",
    "A5052", "A5083", "A6061", "AL5052", "C1100",
]
_MAT_RE = re.compile(r"MATERIAL[:\s]*([A-Z0-9\-]{2,})", re.IGNORECASE)
# tolerance: ±0.1 / TOL: 0.1 / garbled "TOL+O.1" (OCR reads ± as +, 0 as O)
_TOL_RE = re.compile(r"(?:±|\+/-|TOL\s*[:+±]?)\s*([O0-9]+(?:\.[O0-9]+)?)", re.IGNORECASE)
_OPS = {
    "deburr": "deburr", "chamfer": "chamfer", "fillet": "fillet", "mirror": "mirror",
    "anodize": "finish", "plating": "finish", "paint": "finish", "weld": "note",
}
_MODIFY_RE = re.compile(
    r"(?:increase|change|enlarge|→|to)\D{0,8}?(\d+(?:\.\d+)?)\D+?(\d+(?:\.\d+)?)", re.IGNORECASE
)


def enrich_eud_from_ocr(
    eud: EngineeringUnderstandingDocument, ocr_text: str
) -> EngineeringUnderstandingDocument:
    if not (ocr_text or "").strip():
        return eud
    text = ocr_text
    up = text.upper()
    flat = re.sub(r"\s+", "", up)

    # ── material ──
    if not (eud.material and eud.material.strip()):
        for m in _MATERIALS:
            if m in flat:
                eud.material = m
                break
        if not eud.material:
            mm = _MAT_RE.search(text)
            if mm:
                eud.material = mm.group(1).upper()

    # ── tolerance → annotation (normalise OCR garble: O→0) ──
    tm = _TOL_RE.search(text)
    if tm and not any((a.kind or "").lower() == "tolerance" for a in eud.annotations):
        val = tm.group(1).replace("O", "0").replace("o", "0")
        try:
            eud.annotations.append(
                AnnotationNote(raw=f"±{float(val):g}", kind="tolerance", confidence=0.8))
        except ValueError:
            pass

    # ── manufacturing / handwritten operations by keyword ──
    have = {(n.operation or "").lower() for n in eud.handwritten_notes}
    for kw, op in _OPS.items():
        if kw in up.lower() and op not in have:
            m = re.search(rf"[^\n]*{kw}[^\n]*", text, re.IGNORECASE)
            raw = (m.group(0).strip() if m else kw)[:80]
            eud.handwritten_notes.append(HandwrittenInstruction(raw=raw, operation=op, confidence=0.7))
            have.add(op)

    # ── modify_dimension (e.g. "increase φ10 to φ12") ──
    md = _MODIFY_RE.search(text)
    if md and "modify_dimension" not in have:
        try:
            frm, to = float(md.group(1)), float(md.group(2))
        except ValueError:
            frm = to = None
        if frm and to and frm != to:
            eud.handwritten_notes.append(HandwrittenInstruction(
                raw=md.group(0).strip()[:80], operation="modify_dimension",
                params={"from": frm, "to": to}, confidence=0.7))

    return eud
