"""A profile a repair changed is not the profile the drawing shows, and must say so.

MEASURED 2026-09-12 on the 80 x 80 x 8 flange, whose sheet states R5 on all four
corners. Its traced outline crossed itself and its arcs described no circle, so two
repairs ran: the loop was rebuilt into the rectangle the overall states, and four
impossible arcs became their chords. Both left a durable record on the metadata --
`outline_rebuilt_from_extent`, `arc_chord_repair` -- and both left the corner radii out
of the solid.

`_repair_self_crossing_outline` raises `outline_rebuilt` beside its own repair, and
`clarify_policy` already ranks that a hard blocker. The clarify list nevertheless
reached the job EMPTY, and once the holes were finally right nothing else was left to
block it: a square-cornered plate shipped `quote_ready` at score 1.0, silent about the
radii it had dropped. Where the message went is not yet known. That it CAN go is the
reason this asks the record instead -- the same lesson as `hole_position`: provenance
the model carries is the authority, a note travelling beside it is not.
"""
from __future__ import annotations

import pytest

from factory_kernel.clarify_policy import is_blocking, is_hard
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import verify_sketch_ir

OCR = "80 x 80 R5 t8 SUS304 4-M8タップ 4-M5タップ"


def _ir(metadata):
    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "outline", "corner": [0.0, 0.0],
                      "width": 80.0, "height": 80.0}],
        "features": [{"kind": "hole", "id": "h1", "center": [9.1, 9.4], "diameter": 8.0}],
        "dimensions": [], "ops": [{"kind": "extrude", "profile": "outline", "height": 8.0}],
        "metadata": dict(metadata),
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def _codes(metadata) -> dict[str, str]:
    return {i.code: i.severity for i in verify_sketch_ir(_ir(metadata), ocr_text=OCR).issues}


@pytest.mark.parametrize("metadata", [
    {"outline_rebuilt_from_extent": ["outline"]},
    {"arc_chord_repair": ["outline", "outline", "outline", "outline"]},
    {"outline_rebuilt_from_extent": ["outline"], "arc_chord_repair": ["outline"]},
])
def test_a_changed_profile_is_an_error(metadata) -> None:
    assert _codes(metadata).get("outline_rebuilt") == "error", metadata


def test_the_flange_can_no_longer_be_quote_ready_in_silence() -> None:
    report = verify_sketch_ir(
        _ir({"outline_rebuilt_from_extent": ["outline"],
             "arc_chord_repair": ["outline"] * 4}),
        ocr_text=OCR,
    )
    assert report.ok is False, "a rebuilt profile cannot verify clean"
    assert "outline_rebuilt" in [i.code for i in report.issues]


def test_an_untouched_profile_says_nothing() -> None:
    """`OCR` calls out eight holes against this one-hole fixture, so the report is not
    clean for unrelated reasons — the claim here is only about `outline_rebuilt`."""
    assert "outline_rebuilt" not in _codes({})
    plain = verify_sketch_ir(_ir({}), ocr_text="80 x 80 t8")
    assert plain.ok is True, [i.code for i in plain.issues]


def test_the_message_names_what_is_missing() -> None:
    """The operator has to know WHICH way the shape is wrong, not merely that it is."""
    issue = next(i for i in verify_sketch_ir(
        _ir({"outline_rebuilt_from_extent": ["outline"]}), ocr_text=OCR).issues
        if i.code == "outline_rebuilt")
    for word in ("Corner radii", "notches", "NOT in this profile"):
        assert word in issue.message_en, word
    assert "角R" in issue.message_ja


def test_the_code_still_blocks_a_quote() -> None:
    """The gate only works if the policy still ranks it hard — it did all along, which
    is why the lost message mattered so much."""
    assert is_hard("outline_rebuilt") and is_blocking("outline_rebuilt")


def test_confirming_the_numbers_does_not_confirm_the_shape() -> None:
    """It stays an error under `operator_confirmed`, for the reason `verify_sketch_ir`
    already gives about the reprojection gate: "a human confirming the numbers is not a
    human confirming the SHAPE". A rebuilt outline is a shape fault, so sign-off on the
    dimensions cannot clear it — the operator edits the profile, or confirms it through
    the HITL path that is about geometry."""
    report = verify_sketch_ir(
        _ir({"outline_rebuilt_from_extent": ["outline"]}),
        ocr_text=OCR, operator_confirmed=True,
    )
    sev = {i.code: i.severity for i in report.issues}
    assert sev.get("outline_rebuilt") == "error", sev
