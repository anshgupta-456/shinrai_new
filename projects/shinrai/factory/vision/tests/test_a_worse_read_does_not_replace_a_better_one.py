"""A degraded VLM read does not replace a Pipeline A read that verifies better.

MEASURED 2026-09-13 on 590-260625-9253-MH. Pipeline A read a 40 x 50 x 5 plate with its
slot at (20, 30) -- verify 1.0, parity 1.0. Its confidence was 0.58 and two of its notes
were hard, so the VLM was called; the VLM saw no features and proposed 50 x 50 x 12,
verify 0.0 with four errors. `_pipeline_a_grounded` keeps Pipeline A's read over a
degraded VLM only when the ink positioned its extent, and this outline came from the
contour lane -- so the worse reading replaced the better one wholesale.

Judged by lane the worse one wins; judged by the record it cannot -- and "the record"
means the verifier PASSING Pipeline A's read outright, not scoring it higher: the VLM's
read is raw and its route goes on to apply CV holes, the slot fit and the bolt repair,
so a raw degraded read often ends well. Judged by score, a finished mediocre read beat
an unfinished poor one and 074-NAM and NGN both regressed (2026-09-13). The numbers here
are not that drawing's.
"""
from __future__ import annotations

import inspect
from types import SimpleNamespace

import factory_pipeline
from factory_kernel.ir import parse_sketch_ir

OCR = "Overall Width: 60\nOverall Height: 90\nt=3.2\n"


def _ir(w: float, h: float, t: float, holes=()):
    parsed = parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h}],
        "dimensions": [
            {"type": "linear", "id": "d_w", "value": w, "target": "plate.w", "source": "ocr_callout"},
            {"type": "linear", "id": "d_h", "value": h, "target": "plate.h", "source": "ocr_callout"},
        ],
        "features": [{"kind": "hole", "id": f"h{i}", "center": list(c), "diameter": 6.0}
                     for i, c in enumerate(holes)],
        "ops": [{"kind": "extrude", "profile": "plate", "height": t}],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed


def _pa(parsed):
    return SimpleNamespace(validation=parsed, confidence=0.58, skipped_vlm=False)


def test_the_better_read_is_kept() -> None:
    good = _ir(60.0, 90.0, 3.2)                       # what the sheet says
    # A degraded proposal: wrong size, and a hole it put outside its own plate, so it
    # carries verify ERRORS -- the contrast this branch actually sees (MH: 0.0, four).
    worse = _ir(90.0, 90.0, 12.0, holes=((200.0, 200.0),)).ir
    kept = factory_pipeline._pipeline_a_outverifies(_pa(good), worse, cv_page=None, ocr_text=OCR)
    assert kept is good.ir


def test_a_read_that_is_not_better_is_not_forced() -> None:
    # Pipeline A got it wrong -- a hole outside its plate, so it verifies with an
    # error -- and the VLM's read verifies clean. The record says theirs; theirs it is.
    poor = _ir(90.0, 90.0, 12.0, holes=((200.0, 200.0),))
    theirs = _ir(60.0, 90.0, 3.2).ir
    assert factory_pipeline._pipeline_a_outverifies(_pa(poor), theirs, cv_page=None, ocr_text=OCR) is None


def test_nothing_to_compare_against_keeps_what_exists() -> None:
    good = _ir(60.0, 90.0, 3.2)
    assert factory_pipeline._pipeline_a_outverifies(_pa(good), None, cv_page=None, ocr_text=OCR) is good.ir
    assert factory_pipeline._pipeline_a_outverifies(None, None, cv_page=None, ocr_text=OCR) is None


def test_a_read_that_merely_scores_higher_does_not_win() -> None:
    """Both flawed: Pipeline A's has one hole off the plate, the VLM's has two. Higher
    score, still not clean -- and not kept, because the VLM's route is not finished."""
    ours = _ir(60.0, 90.0, 3.2, holes=((200.0, 200.0),))
    theirs = _ir(90.0, 90.0, 12.0, holes=((200.0, 200.0), (300.0, 300.0))).ir
    assert factory_pipeline._pipeline_a_outverifies(_pa(ours), theirs, cv_page=None, ocr_text=OCR) is None


def test_an_empty_pipeline_a_read_never_wins() -> None:
    empty = parse_sketch_ir({"units": "mm", "view": "front", "entities": [], "features": [],
                             "dimensions": [], "ops": []})
    assert factory_pipeline._pipeline_a_outverifies(_pa(empty), None, cv_page=None, ocr_text=OCR) is None


def test_the_degraded_branch_asks_the_record() -> None:
    src = inspect.getsource(factory_pipeline._run_factory_fugu_pipeline)
    i = src.index("The VLM did not deliver")       # the degraded branch, not the status line
    tail = src[i:i + 1500]
    assert "_pipeline_a_grounded(pa)" in tail
    assert "_pipeline_a_outverifies(" in tail, "the record is asked when the lane rule declines"
