"""Nobody there to read the drawing is not "the drawing could not be read".

MEASURED 2026-09-11. The OCR, the document lane and the vision model sit behind a tunnel
to the GPU box; the tunnel dropped, and a four-page customer PDF -- 306 x 50 with six
holes, once the tunnel was back -- was reported as `source_pages_unread` + `no_entities`:
a verdict on the drawing for what was an outage of the plane. The operator read it as
the reader being wrong, and asked why every drawing errors.

Three things are pinned here. The wait is bounded and tested without waiting. A plane
that is down after the wait is named in its own code, and the run builds nothing. A
plane that answers leaves the old verdict exactly as it was -- an empty read from a
working service is still an unread drawing.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import factory_pipeline
import reading_plane


# ── the wait itself ────────────────────────────────────────────────────────────────

def _fake_probe(sequence: list[list[str]]):
    """`services_down` that answers from a script, so 'came back on the third ask' is
    a fact of the test and not of the network."""
    calls: list[int] = []

    async def probe(*_a, **_k):
        calls.append(1)
        return list(sequence[min(len(calls), len(sequence)) - 1])

    return probe, calls


def _fake_clock(step: float = 10.0):
    now = {"t": 0.0}

    def clock() -> float:
        return now["t"]

    async def sleep(s: float) -> None:
        now["t"] += s

    return clock, sleep, now


def test_the_wait_returns_as_soon_as_the_plane_answers(monkeypatch) -> None:
    probe, calls = _fake_probe([["ocr", "vision"], ["vision"], []])
    monkeypatch.setattr(reading_plane, "services_down", probe)
    clock, sleep, now = _fake_clock()
    down, waited = asyncio.run(reading_plane.wait_for_reading_plane(
        wait_s=100.0, poll_s=10.0, clock=clock, sleep=sleep))
    assert down == []
    assert len(calls) == 3
    assert waited == 20.0


def test_the_wait_is_bounded(monkeypatch) -> None:
    probe, calls = _fake_probe([["ocr"]])
    monkeypatch.setattr(reading_plane, "services_down", probe)
    clock, sleep, now = _fake_clock()
    down, waited = asyncio.run(reading_plane.wait_for_reading_plane(
        wait_s=35.0, poll_s=10.0, clock=clock, sleep=sleep))
    assert down == ["ocr"]
    assert 35.0 <= waited < 45.0, waited


def test_a_plane_that_answers_costs_nothing(monkeypatch) -> None:
    probe, calls = _fake_probe([[]])
    monkeypatch.setattr(reading_plane, "services_down", probe)
    clock, sleep, now = _fake_clock()
    down, waited = asyncio.run(reading_plane.wait_for_reading_plane(
        wait_s=100.0, poll_s=10.0, clock=clock, sleep=sleep))
    assert down == [] and waited == 0.0 and len(calls) == 1


def test_a_deployment_with_no_services_configured_probes_nothing() -> None:
    assert asyncio.run(reading_plane.services_down(probes=[])) == []


# ── the pipeline's verdict ─────────────────────────────────────────────────────────

def _pages(tmp_path: Path, n: int) -> list[Path]:
    pages = []
    for i in range(1, n + 1):
        p = tmp_path / f"page-{i}.png"
        p.write_bytes(b"page")
        pages.append(p)
    return pages


def _run(monkeypatch, pages: list[Path], *, ingest, down, wait):
    async def document_lane(*args, **kwargs):
        return "", None

    async def fail_if_planned(*args, **kwargs):
        raise AssertionError("nothing to plan on an unread document")

    monkeypatch.setattr(factory_pipeline, "ingest_sketch", ingest)
    monkeypatch.setattr(factory_pipeline, "services_down", down)
    monkeypatch.setattr(factory_pipeline, "wait_for_reading_plane", wait)
    monkeypatch.setattr(factory_pipeline, "hybrid_doc_markdown", document_lane)
    monkeypatch.setattr(factory_pipeline, "plan_factory_extraction", fail_if_planned)
    return asyncio.run(factory_pipeline.run_factory_fugu_pipeline(
        pages[0], tenant_id="test-tenant", product="factory", vision_images=pages,
    ))


def test_a_plane_still_down_after_the_wait_is_named_and_builds_nothing(
    tmp_path: Path, monkeypatch,
) -> None:
    pages = _pages(tmp_path, 2)

    async def nothing_read(*a, **k):
        return {"chunks": [], "regions": []}

    async def down(*a, **k):
        return ["ocr", "vision"]

    async def still_down(*a, **k):
        return ["ocr", "vision"], 240.0

    result = _run(monkeypatch, pages, ingest=nothing_read, down=down, wait=still_down)
    assert result.ir is not None
    codes = {c.code for c in result.ir.clarify}
    assert "service_unavailable" in codes, codes
    assert "source_pages_unread" not in codes, codes
    assert not result.ir.entities
    assert result.ir.metadata["service_unavailable"]["services"] == ["ocr", "vision"]
    assert result.ir.metadata["retryable"] is True


def test_a_plane_that_answers_leaves_the_old_verdict_alone(
    tmp_path: Path, monkeypatch,
) -> None:
    """An empty read from a WORKING service is an unread drawing, exactly as before."""
    pages = _pages(tmp_path, 2)
    asked: list[int] = []

    async def nothing_read(*a, **k):
        return {"chunks": [], "regions": []}

    async def all_up(*a, **k):
        asked.append(1)
        return []

    async def never_called(*a, **k):
        raise AssertionError("no wait when every service answers")

    result = _run(monkeypatch, pages, ingest=nothing_read, down=all_up, wait=never_called)
    codes = {c.code for c in result.ir.clarify}
    assert "source_pages_unread" in codes and "service_unavailable" not in codes, codes
    assert asked == [1]


def test_a_plane_that_comes_back_inside_the_wait_is_read_again(
    tmp_path: Path, monkeypatch,
) -> None:
    pages = _pages(tmp_path, 2)
    reads: list[int] = []

    async def empty_then_page_one(*a, **k):
        reads.append(1)
        if len(reads) == 1:
            return {"chunks": [], "regions": []}
        return {"chunks": [{"content": "PLATE 120 x 80 t=6 4-φ7", "page_start": 1,
                            "page_end": 1}], "regions": []}

    async def down(*a, **k):
        return ["vision"]

    async def came_back(*a, **k):
        return [], 20.0

    result = _run(monkeypatch, pages, ingest=empty_then_page_one, down=down, wait=came_back)
    codes = {c.code for c in result.ir.clarify}
    assert len(reads) == 2, "the document must be read again once the plane answers"
    assert "service_unavailable" not in codes, codes
    # page 2 of 2 is still unread on the second read: the ordinary verdict stands
    assert "source_pages_unread" in codes, codes
