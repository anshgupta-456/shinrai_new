"""KS-225 (2026-09-11): a correctly read 270 x 240 plate shipped as a 20 267 mm disk.

The vision model sized the plate right -- `plate.w = 270`, `plate.h = 240`, two Ø18 at 180
apart. The OCR merge then destroyed it three ways, each from a different token on the
same fax:

  1. "ご注文の際は見積り時の        20267//27" -- the note "attach the quotation drawing
     when ordering" ends in the particle の, and the stamp "2026/05/27" was misread as
     20267. `の` is in the diameter alphabet because a handwritten φ faxes as の, so this
     was read as φ20267.
  2. Any φ over 50 mm is an "outline" and, with no circle drawn, "promotes" the rect to
     a disk. Nothing asked whether 20 metres is a part, or whether the rect it replaced
     had been read by anyone.
  3. "@11,000 x4" -- the unit price times quantity -- arrived as "ć11,000 ×4", the yen
     sign OCR'd as a letter; the price stripper keys on the sign, so it passed, the comma
     normaliser made it "11000 ×4", and the W×H reader sized the part 11 000 x 4.

None of the three fixes names the drawing. の must touch its digits; an outline is at
most stock-sized and never displaces a read rectangle on the strength of one φ; a
thousands-grouped amount times a count is money.
"""
from __future__ import annotations

from factory_kernel.merge import (
    PLAUSIBLE_OUTLINE_MAX_MM,
    merge_sketch_ir,
    parse_ocr_dimensions,
)

NOTE_THEN_STAMP = "二注文の際は見積り時の        20267//27"
PRICE = "             ć11,000 ×4"
KS225 = "\n".join([PRICE, NOTE_THEN_STAMP, "   作図     2026.",
                   "270", "240", "180", "18", "18", "220", "20", "10", "R9", "4-C5"])


def _diams(text):
    return sorted(d.value for d in parse_ocr_dimensions(text) if d.kind == "diameter")


def _payload(text):
    return {"chunks": [{"content": text}], "regions": []}


# ── 1. の ──────────────────────────────────────────────────────────────────────────

def test_a_particle_before_a_number_is_not_a_diameter() -> None:
    assert _diams(NOTE_THEN_STAMP) == []


def test_a_handwritten_phi_faxed_as_no_still_is_one() -> None:
    """The reading this glyph exists for -- pinned so the fix cannot cost it."""
    assert _diams("落下防止フランジ ø90 の59 2×3-の6 SUS304") == [6.0, 59.0, 90.0]


def test_the_rule_is_adjacency_not_size() -> None:
    assert _diams("の59") == [59.0]
    assert _diams("の 59") == []
    assert _diams("の\t59") == []


# ── 3. price × quantity ────────────────────────────────────────────────────────────

def test_a_grouped_amount_times_a_count_is_money_whatever_the_prefix() -> None:
    values = {d.value for d in parse_ocr_dimensions(PRICE)}
    assert not values & {11000.0, 11.0, 4.0}, values


def test_a_plain_plate_pair_is_still_a_plate() -> None:
    """`1830 x 500` has no thousands comma and stays a W×H callout."""
    assert {d.value for d in parse_ocr_dimensions("1830 x 500")} >= {1830.0, 500.0}


def test_a_grouped_amount_with_a_unit_is_still_a_dimension() -> None:
    assert 1830.0 in {d.value for d in parse_ocr_dimensions("1,830 x 500 mm")}


# ── 2. promotion ───────────────────────────────────────────────────────────────────

def _vlm_rect(w, h, *, read=True):
    ir = {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": w, "height": h}],
        "dimensions": [], "features": [], "ops": [],
    }
    if read:
        ir["dimensions"] = [
            {"type": "linear", "id": "w", "value": w, "target": "plate.w", "source": "vlm"},
            {"type": "linear", "id": "h", "value": h, "target": "plate.h", "source": "vlm"},
        ]
    return ir


def _kinds(merged):
    return [(e["kind"], e.get("width"), e.get("height"), e.get("diameter"))
            for e in merged["entities"]]


def test_the_ks225_plate_survives_its_own_fax() -> None:
    merged = merge_sketch_ir(_vlm_rect(270.0, 240.0), _payload(KS225), extent_source="vlm")
    assert _kinds(merged) == [("rect", 270.0, 240.0, None)], _kinds(merged)


def test_an_outline_larger_than_stock_never_becomes_a_disk() -> None:
    text = "φ%d" % int(PLAUSIBLE_OUTLINE_MAX_MM + 1)
    merged = merge_sketch_ir(_vlm_rect(0.0, 0.0, read=False), _payload("300\n120\n" + text))
    assert all(e["kind"] != "circle" for e in merged["entities"]), _kinds(merged)


def test_one_large_phi_does_not_displace_a_read_rectangle() -> None:
    """A single big φ in the text against a rect somebody sized is not diameter-dominant."""
    merged = merge_sketch_ir(_vlm_rect(300.0, 120.0), _payload("300 x 120\nφ250"),
                             extent_source="vlm")
    assert _kinds(merged)[0][0] == "rect", _kinds(merged)


def test_a_real_flange_is_still_promoted() -> None:
    """The promotion exists for this: a rect nobody sized, and a φ family on the sheet."""
    merged = merge_sketch_ir(_vlm_rect(0.0, 0.0, read=False),
                             _payload("フランジ ø200 ø120 6-ø11 P.C.D 160"))
    assert _kinds(merged)[0][:1] == ("circle",) and _kinds(merged)[0][3] == 200.0


def test_a_phi_family_can_still_promote_an_unsized_rect() -> None:
    """Two outline diameters (OD + bore) is a disk drawn in numbers; that still counts."""
    merged = merge_sketch_ir(_vlm_rect(0.0, 0.0, read=False), _payload("ø300 ø150"))
    assert _kinds(merged)[0][0] == "circle"
