"""What the call count says, and what it cost to act on it.

MEASURED 2026-09-15 by counting every outbound call one job makes. 452-260702-100-KS-452
— three pages, four parts — costs **33 calls**, of which **15 are model round-trips**:

    3 x /render            one per page
    1 x /ingest            the whole document, for the split decision
    3 x read_page_extent   MODEL, one per page, to decide the split
    4 x (ingest + doc-lane fuse + CONDUCTOR + extract)   one per part
    2 x emit

THE CONDUCTOR-PER-CHILD LOOKS REDUNDANT AND IS NOT. Four model calls for a document-level
plan, on a child that is one cropped part on one page, where `max_vision_pages` is
trivially 1 — and the conductor already carries a deterministic `_heuristic_plan` for when
it is switched off. Every reason to think the model call was free to drop.

It was not. Dropping it took KS-452 from **14 holes / 0.55** to **3 holes / 0.20**, losing
every one of the twelve chain-placed Ø13 perimeter holes, while the call count fell 33 ->
23. The plan feeds `resolve_worker_backend` and `max_vision_pages`, so a cheaper plan is a
WEAKER READ, not the same read arrived at more cheaply. Reverted.

The lesson is the measurement, not the intuition: a call that looks redundant from the
trace is still doing work until a drawing says otherwise. Fewer calls is not the goal;
better drawings is the goal.

WHAT WAS ACTUALLY WASTE: `_unlimited_ocr_baseline` dialling a service that is off. This
deployment disables Unlimited-OCR by pointing `FACTORY_UNLIMITED_OCR_URL` at
`http://127.0.0.1:1`, an unroutable loopback port, so `if not UNLIMITED_OCR_URL` passes
and every page attempts a connection that cannot succeed — four per multi-part job. The
connection is refused instantly so the time cost is small; what matters is that the trace
showed a document lane being consulted when nothing was consulted.
"""
from __future__ import annotations

import inspect

import pytest

pytest.importorskip("factory_kernel")

import factory_conductor as FC  # noqa: E402
import pixelrag_doc as PD  # noqa: E402


def test_a_child_still_gets_the_real_planner() -> None:
    """The revert, pinned. Nothing may quietly stop children planning again."""
    import factory_pipeline as FP

    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "use_model" not in src, "the cheap-plan switch is back"
    assert "is_child" not in src, "children are being told apart again"
    assert "plan_factory_extraction(" in src


def test_the_conductor_has_no_cheap_mode() -> None:
    """A switch nothing sets is a switch someone sets later. It measured worse; it is
    gone rather than left available."""
    src = inspect.getsource(FC.plan_factory_extraction)
    assert "use_model" not in src
    assert "conductor_enabled()" in src, "the real switch is untouched"


def test_a_switched_off_document_lane_is_not_dialled() -> None:
    """`http://127.0.0.1:1` is how this deployment says OFF."""
    assert PD._document_lane_url("http://127.0.0.1:1") is None
    assert PD._document_lane_url("http://127.0.0.1:1/v1/parse") is None
    assert PD._document_lane_url("http://localhost:1") is None
    assert PD._document_lane_url("") is None
    assert PD._document_lane_url(None) is None


def test_a_real_url_is_still_used() -> None:
    for url in ("http://host.docker.internal:9010", "http://10.0.0.5:9010/v1/parse"):
        assert PD._document_lane_url(url) == url, url


def test_a_port_that_merely_starts_with_one_is_not_off() -> None:
    """`:1` is off; `:9010`, `:1234` and `:18` are ports."""
    for url in ("http://127.0.0.1:1234", "http://127.0.0.1:18/v1/parse"):
        assert PD._document_lane_url(url) == url, url


def test_the_baseline_asks_before_dialling() -> None:
    src = inspect.getsource(PD._unlimited_ocr_baseline)
    assert "_document_lane_url(" in src, "it still dials an address that cannot answer"
