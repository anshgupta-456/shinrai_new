"""The gate that decides whether the Qwen doc/vision lane runs at all.

MEASURED 2026-09-11 on the 2-page customer RFQ `570-260302-4566-YK`. Page 1 is an EMAIL
PRINTOUT; page 2 is the drawing. Ingest returned 4101 characters — mail header, sender
address, a phone number — and exactly TWO dimensions, `Ø6` and `R3`, off the drawing's
hole callouts. The old gate was:

    if len(ocr_text) < 40 or len(ingest_dims) < 2 or disk_ocr_thin: enrich()

4101 > 40 and 2 is not < 2, so it cleared by ONE dimension and the vision lane never
ran. The job finished `no_entities`: nothing had read the outline, because the only lane
that could was gated off by an email.

A diameter and a radius are features ON a profile, not the profile. This pins the
distinction — and pins the round-part exception, because a disk's outline IS a diameter
and requiring two linears there would send every disk drawing through vision.

The gate lives in `vision/factory_pipeline.py`, which needs numpy this venv has not got,
so the rule is verified against `parse_ocr_dimensions` (the real harvester feeding it)
plus a source pin — the same approach `test_note_reread.py` uses, and for the same
reason: a lane that is wired but unreachable has shipped in this tree before.
"""
from __future__ import annotations

import io
from pathlib import Path

from factory_kernel.merge import parse_ocr_dimensions

_PIPELINE = (
    Path(__file__).resolve().parents[2] / "vision" / "factory_pipeline.py"
)

# The verbatim head of what ingest read off that RFQ.
REAL_EMAIL_OCR = (
    "がねよこ 株式会社かねよし Zknysokaneyoshidesu.co.jp> |  | 制作依頼 くN-RK20260227- | "
    "1件のメッセージ |  | Ootomo <ootomoateradagiken.co.jp 2026年2月27日 14:11 | "
    "To: かねよし <knysQkaneyoshidesu.co.jp> |  | 株式会社 かねよし | 担当者 様 |  | "
    "お世話になっております | 添付図面の制作お願いします |  | 有限会社 寺田技研 570 | "
    "技術設計 大友　満 |  -252-0331 | 神奈川県相模原市南区大野台 5-27-16 | ,tel 042-7 |"
    " 2-Ø6 | 4-Ø3"
)


def _linears(text: str) -> list:
    return [d for d in parse_ocr_dimensions(text) if d.kind == "linear"]


def _diameters(text: str) -> list:
    return [d for d in parse_ocr_dimensions(text) if d.kind == "diameter"]


def test_the_rfq_that_slipped_through_has_no_outline_evidence() -> None:
    """Two dimensions, neither of which can be an outline."""
    dims = parse_ocr_dimensions(REAL_EMAIL_OCR)
    assert len(dims) >= 2, "the old gate's condition was satisfied"
    assert len(_linears(REAL_EMAIL_OCR)) < 2, (
        "a plate needs two linear extents; this sheet gave none, so the vision lane "
        "must run"
    )


def test_a_real_plate_callout_does_carry_outline_evidence() -> None:
    """The gate must not fire on a drawing that WAS read — vision is the expensive
    lane and this is the whole reason it is deferred."""
    assert len(_linears("80 mm x 50 mm t=10 SPHC")) >= 2


def test_a_round_part_is_the_exception() -> None:
    """A disk's outline IS a diameter. Demanding two linears here would push every
    disk drawing through vision for nothing."""
    assert len(_diameters("φ128 板厚 6t")) >= 1


# --- the wiring, pinned at the source ---------------------------------------------

def _src() -> str:
    return io.open(_PIPELINE, encoding="utf-8").read()


def test_the_gate_actually_consults_outline_evidence() -> None:
    src = _src()
    assert "outline_evidence_thin" in src
    assert "ingest_linears = [d for d in ingest_dims if d.kind == \"linear\"]" in src


def test_the_reason_is_recorded_so_a_deferral_is_explainable() -> None:
    """`pixelrag_deferred: true` with no reason is how this sat unnoticed."""
    assert "no_outline_evidence" in _src()


def test_the_round_exception_is_wired_not_just_described() -> None:
    src = _src()
    assert "PartFamily.DISK, PartFamily.SHAFT" in src
