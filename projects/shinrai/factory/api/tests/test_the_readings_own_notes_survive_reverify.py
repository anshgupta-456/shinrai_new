"""What the IR's record requires survives the rebuild; what was only text does not.

`_refresh_verify_on_operator_ir` empties the clarify list at its commit point so a stale
verify_report cannot keep a corrected plate at needs_clarify. That reset also erased the
two notes a reading attaches about its own geometry -- MEASURED 2026-09-13 on
590-260625-9253-MH: a slot placed on the centreline with its length unread shipped
`quote_ready` with an empty worklist. Keeping every non-verify note instead flipped six
quote-ready drawings to review over `page_autoselected` and a VLM's `op_profile_missing`.

So the reset stays, and the notes that matter are re-derived from the record each time:
a laid-out `position_source`, an unread length. See factory_kernel/standing_notes.py.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel", HERE.parent.parent / "vision"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import main  # noqa: E402

STALE_VLM = {"code": "op_profile_missing", "message_en": "old", "message_ja": "旧"}
STALE_VERIFY = {"code": "dimension_mismatch", "message_en": "old", "message_ja": "旧"}
INFO = {"code": "page_autoselected", "message_en": "page 1", "message_ja": "1"}


def _ir(*, clarify=(), position_source="midline_default", unread=1):
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 60.0, "height": 90.0}],
        "dimensions": [
            {"type": "linear", "id": "d_w", "value": 60.0, "target": "plate.w", "source": "ocr_callout"},
            {"type": "linear", "id": "d_h", "value": 90.0, "target": "plate.h", "source": "ocr_callout"},
        ],
        "features": [{"kind": "feature", "id": "slot1", "feature_type": "slot", "center": [30.0, 25.0],
                      "params": {"length": 8.0, "width": 8.0, "angle": 90.0},
                      "position_source": position_source, "source": "ocr"}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "clarify": list(clarify),
        "metadata": {
            "ocr_text": "Overall Width: 60\nOverall Height: 90\nt=3.2\n",
            "verify_report": {"ok": True, "score": 0.9, "issues": []},
            **({"slot_length_unread": unread} if unread else {}),
        },
    }


def _codes(ir: dict) -> list[str]:
    return [str(c.get("code")) for c in (ir.get("clarify") or [])]


def test_a_placed_unmeasured_slot_keeps_its_notes() -> None:
    out = main._refresh_verify_on_operator_ir(_ir(clarify=[STALE_VLM, INFO]), cv_page=None)
    codes = _codes(out)
    assert "slot_position" in codes and "slot_length_note" in codes, codes


def test_stale_and_informational_notes_are_still_disposed_of() -> None:
    out = main._refresh_verify_on_operator_ir(_ir(clarify=[STALE_VLM, STALE_VERIFY, INFO]), cv_page=None)
    codes = _codes(out)
    assert "op_profile_missing" not in codes and "page_autoselected" not in codes, codes
    assert "dimension_mismatch" not in codes, "stale, and the geometry no longer earns it"


def test_a_located_measured_slot_has_an_empty_worklist() -> None:
    out = main._refresh_verify_on_operator_ir(
        _ir(clarify=[STALE_VLM, INFO], position_source="read", unread=0), cv_page=None)
    assert _codes(out) == [], _codes(out)
