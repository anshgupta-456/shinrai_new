"""vertical_text — the dimensions were never absent, only upside-down.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every case here is a real read from the five customer pairs (2026-09-05, 200 dpi whole
page), so the policy is pinned against what the OCR actually returns rather than against
what a fixture author imagines it returns.
"""
from __future__ import annotations

import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from engineering_parser import vertical_text as vt  # noqa: E402


def _region(rid, text, box, **extra):
    return {"id": rid, "page": 1, "bbox": list(box), "text": text, **extra}


# ── what counts as a number a draughtsman wrote ──────────────────────────────

def test_a_dimension_never_carries_a_leading_zero():
    """The load-bearing rule. `099` is `660` upside-down and `0911` is `1160`-ish; both
    are well-formed digits, so nothing but the leading zero separates them from a real
    reading."""
    assert vt.is_dimension_token("660")
    assert not vt.is_dimension_token("099")
    assert not vt.is_dimension_token("0911")
    assert not vt.is_dimension_token("00")


def test_a_decimal_below_one_is_still_a_dimension():
    """0.5 and 0.8 are written on drawings; the rule must not swallow them."""
    assert vt.is_dimension_token("0.5")
    assert vt.is_dimension_token("3.2")
    assert not vt.is_dimension_token("0")


def test_full_width_digits_are_the_same_number():
    """A JIS sheet writes them either way; `２１５` is 215."""
    assert vt.is_dimension_token("２１５")


def test_text_that_is_not_only_a_number_is_not_a_dimension_token():
    """Measured garbage reads, verbatim from the corpus."""
    for junk in ("ISć", "OGG", "00ż", "９ＴＧ", "ヤヤ", "ç91", "-", "", "R551", "4-φ7"):
        assert not vt.is_dimension_token(junk), junk


# ── which regions carry rotated text ─────────────────────────────────────────

def test_a_tall_box_is_where_rotated_text_lives():
    regions = [
        _region("v", "099", (2136, 1683, 2188, 1798)),   # aspect 2.2 — the real one
        _region("h", "495", (600, 170, 700, 195)),       # a horizontal callout
    ]
    assert [r["id"] for r in vt.tall_regions(regions)] == ["v"]


def test_junk_in_the_region_list_is_skipped_not_fatal():
    assert vt.tall_regions(["nope", None, {}, {"bbox": [1, 2]}, {"bbox": "x"}]) == []


# ── the replacement policy ───────────────────────────────────────────────────

def _run(pairs, **kw):
    """pairs: [(text, rotated_text)] as one tall region each."""
    regions = [
        _region(f"r{n}", before, (100, 100 + 200 * n, 140, 200 + 200 * n))
        for n, (before, _after) in enumerate(pairs)
    ]
    rotated = {f"r{n}": after for n, (_b, after) in enumerate(pairs)}
    order = list(regions)

    def reader(box):
        # boxes come back padded; recover which region by its y
        for n, r in enumerate(order):
            if abs(box[1] + vt.PAD_PX - r["bbox"][1]) < 2:
                return rotated[f"r{n}"]
        return ""

    return vt.reread_vertical_regions(regions, reader, **kw)


def test_the_measured_recoveries_all_land():
    """normaldrawing_1 and complex_drawing_1, verbatim. `550` is the plate height this
    pipeline had written off as unreadable and replaced with a pixel measurement."""
    out, notes = _run([
        ("OGG", "550"), ("ISć", "551"), ("00ż", "200"), ("９ＴＧ", "215"), ("099", "660"),
    ])
    assert [r["text"] for r in out] == ["550", "551", "200", "215", "660"], notes
    assert "replaced=5" in notes
    assert all(r["source"] == "vertical_reread" for r in out)


def test_a_rotation_that_would_LOSE_a_value_is_refused():
    """`991` -> `-` was measured on complex_drawing_1. 991 is wrong, but this lane cannot
    know that, and dropping a value on a rotation that returned nothing would be a
    different bug. The read stands."""
    out, notes = _run([("991", "-"), ("00", "-")])
    assert [r["text"] for r in out] == ["991", "00"], notes
    assert "replaced=0" in notes


def test_the_original_read_is_kept_beside_the_replacement():
    """TRUST: a number that changed must say what it was, so a reviewer can see the
    rotation happened rather than wonder where 660 came from."""
    out, _ = _run([("099", "660")])
    assert out[0]["text"] == "660"
    assert out[0]["text_before_rotation"] == "099"


def test_a_region_that_already_reads_as_a_dimension_is_left_alone():
    """Only a read that FAILS to be a dimension is worth rotating away from — otherwise a
    correctly-read vertical number could be replaced by a rotated misread."""
    out, notes = _run([("215", "512")])
    assert out[0]["text"] == "215", notes
    assert "text_before_rotation" not in out[0]


def test_horizontal_regions_are_never_touched():
    regions = [_region("h", "ISć", (100, 100, 300, 130))]  # wide, not tall
    out, notes = vt.reread_vertical_regions(regions, lambda box: "551")
    assert out[0]["text"] == "ISć"
    assert "tall=0" in notes


# ── degradation ──────────────────────────────────────────────────────────────

def test_no_reader_changes_nothing():
    """A deployment with no crop-capable OCR gets exactly today's behaviour."""
    regions = [_region("v", "099", (100, 100, 140, 300))]
    out, notes = vt.reread_vertical_regions(regions, None)
    assert out == regions and "no_reader" in notes


def test_a_reader_that_raises_costs_one_region_not_the_page():
    regions = [
        _region("a", "099", (100, 100, 140, 300)),
        _region("b", "OGG", (100, 400, 140, 600)),
    ]
    calls = {"n": 0}

    def reader(box):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("sidecar")
        return "550"

    out, notes = vt.reread_vertical_regions(regions, reader)
    assert out[0]["text"] == "099", "the failing crop keeps its read"
    assert out[1]["text"] == "550", "the other crop still lands"


def test_empty_input_is_not_an_error():
    out, notes = vt.reread_vertical_regions([], lambda box: "550")
    assert out == [] and "no_regions" in notes


def test_the_page_cannot_be_flooded_by_a_noisy_scan():
    """complex_drawing_2 reports 18 tall regions on a page of 113; a bad scan can report
    hundreds, and each one costs an OCR round trip."""
    pairs = [("x", "1") for _ in range(60)]
    _out, notes = _run(pairs, max_rereads=5)
    assert "capped=5" in notes, notes


# ── the switch ───────────────────────────────────────────────────────────────

def test_the_switch_is_registered_and_defaults_off():
    from factory_kernel.switches import ALLOWED_SWITCHES

    assert "FACTORY_VERTICAL_REREAD" in ALLOWED_SWITCHES
    assert vt.vertical_reread_enabled() is False, "redundant with production OCR orientations — see the module docstring"


# ── the correction has to reach the text the parser reads ────────────────────

def test_a_correction_is_carried_into_the_page_text():
    """`parse_dimensions_from_ocr` takes VALUES from the whole-page string and uses the
    regions only for bboxes, so a corrected region on its own changes nothing."""
    regions = [{"text": "660", "text_before_rotation": "099"}]
    text, notes = vt.rewrite_ocr_text("PLATE 495 099 t6 SS400", regions)
    assert text == "PLATE 495 660 t6 SS400", text
    assert "text_replaced=1" in notes


def test_the_token_is_replaced_in_place_not_everywhere():
    regions = [{"text": "550", "text_before_rotation": "OGG"}]
    text, _ = vt.rewrite_ocr_text("OGG 1150 OGG", regions)
    assert text == "550 1150 OGG", "order and the other occurrence are preserved"


def test_a_correction_whose_token_is_absent_is_appended_not_dropped():
    regions = [{"text": "660", "text_before_rotation": "099"}]
    text, notes = vt.rewrite_ocr_text("PLATE 495 t6", regions)
    assert text.endswith(" 660"), text
    assert "text_appended=1" in notes


def test_a_token_inside_a_longer_number_is_not_replaced():
    """`099` must not be found inside `1099` — that would corrupt a number that was read
    correctly in order to fix one that was not."""
    regions = [{"text": "660", "text_before_rotation": "099"}]
    text, notes = vt.rewrite_ocr_text("1099 t6", regions)
    assert text == "1099 t6 660", text
    assert "text_appended=1" in notes


def test_untouched_regions_leave_the_text_alone():
    text, notes = vt.rewrite_ocr_text("PLATE 495 991", [{"text": "991"}])
    assert text == "PLATE 495 991"
    assert "text_replaced=0" in notes
