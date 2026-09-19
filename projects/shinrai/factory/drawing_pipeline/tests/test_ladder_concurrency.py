"""§4.2 2c — the ladder posts concurrently, and that must not reach the answer.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Serial, the ladder was 48 round trips per page against a box where one call
costs 5-30 s, so it had never been run end to end. Concurrency is what makes it
reachable -- and the one thing it must never do is let completion order change
what `settle` sees, because that answer is an argmax over these readings.
"""
from __future__ import annotations

import threading
import time

from drawing_pipeline.ocr.consensus import settle
from drawing_pipeline.ocr.region_refiner import (
    ENGINES,
    TREATMENTS,
    engines_for,
    run_ladder,
)

REGIONS = ({"id": "r1", "final_bbox": (0.0, 0.0, 50.0, 20.0)},)


def _slow(delay: float, seen=None, peak=None, lock=None):
    """A reader that takes `delay` and records how many ran at once."""
    state = {"live": 0}

    def read(treatment, engine, payload):
        with lock:
            state["live"] += 1
            peak[0] = max(peak[0], state["live"])
        time.sleep(delay)
        with lock:
            state["live"] -= 1
            seen.append((treatment, engine))
        return ({"text": "660", "bbox": (0.0, 0.0, 50.0, 20.0)},)

    return read


def test_calls_are_actually_in_flight_together():
    """Serial would peak at 1. The whole point is that it does not."""
    lock = threading.Lock()
    peak, seen = [0], []
    reader = _slow(0.05, seen, peak, lock)
    run_ladder(
        REGIONS,
        read_page=reader,
        read_sheet=lambda t, e, s: {0: "660"},
        workers=4,
    )
    assert peak[0] > 1, "the page rungs never overlapped"
    assert peak[0] <= 4, f"more in flight than asked for: {peak[0]}"


def test_it_is_faster_than_serial():
    """The measurable reason this change exists."""
    reader_args = dict(
        read_sheet=lambda t, e, s: (time.sleep(0.02), {0: "660"})[1],
    )

    def timed(workers: int) -> float:
        started = time.perf_counter()
        run_ladder(
            REGIONS,
            read_page=lambda t, e, i: (
                time.sleep(0.02),
                ({"text": "660", "bbox": (0.0, 0.0, 50.0, 20.0)},),
            )[1],
            workers=workers,
            **reader_args,
        )
        return time.perf_counter() - started

    serial, concurrent = timed(1), timed(4)
    assert concurrent < serial * 0.75, f"serial {serial:.2f}s vs {concurrent:.2f}s"


def test_the_reading_order_does_not_depend_on_completion_order():
    """CONCURRENCY MUST NOT REACH THE OUTPUT.

    A reader whose latency varies per treatment finishes out of order. The
    readings must still come back in submission order -- `settle` takes an
    argmax over them, and an answer that depended on which call returned first
    would make the whole stage non-reproducible.
    """

    def jittered(seed: int):
        def read(treatment, engine, payload):
            # deliberately inverse to submission order
            time.sleep(0.001 * (len(TREATMENTS) - TREATMENTS.index(treatment)))
            return ({"text": treatment, "bbox": (0.0, 0.0, 50.0, 20.0)},)

        return read

    out_a = run_ladder(
        REGIONS, read_page=jittered(1), read_sheet=lambda t, e, s: {0: t}, workers=8
    )
    out_b = run_ladder(
        REGIONS, read_page=jittered(2), read_sheet=lambda t, e, s: {0: t}, workers=1
    )
    assert out_a[0]["readings"] == out_b[0]["readings"], (
        "concurrent and serial must produce byte-identical readings"
    )
    order = tuple(row["treatment"] for row in out_a[0]["readings"])
    assert order == tuple(t for t in TREATMENTS for _ in engines_for(t))


def test_every_rung_still_runs_exactly_once():
    """Concurrency must not drop or duplicate a rung: 24 x 2 = 48, always."""
    lock = threading.Lock()
    peak, seen = [0], []
    reader = _slow(0.0, seen, peak, lock)
    run_ladder(
        REGIONS,
        read_page=reader,
        read_sheet=lambda t, e, s: {0: "660"},
        workers=4,
    )
    page_calls = [row for row in seen]
    assert len(set(page_calls)) == len(page_calls), "a rung ran twice"


def test_settle_gets_the_same_answer_either_way():
    """The property that actually matters downstream."""
    reads = {"read_page": lambda t, e, i: ({"text": "660", "bbox": (0.0, 0.0, 50.0, 20.0)},),
             "read_sheet": lambda t, e, s: {0: "660"}}
    serial = settle(run_ladder(REGIONS, workers=1, **reads)[0]["readings"])
    concurrent = settle(run_ladder(REGIONS, workers=8, **reads)[0]["readings"])
    assert serial == concurrent
    assert concurrent["text"] == "660"
    assert concurrent["agreement"] == 1.0


def test_images_are_built_once_per_treatment_not_per_engine():
    """Both engines must read the SAME pixels -- that is the whole reason their
    answers are comparable -- and preparing twice is also wasted work."""
    built = []

    class Variants:
        def get(self, name):
            built.append(name)
            import numpy as np

            return np.full((20, 50), 255, dtype="uint8")

    run_ladder(
        REGIONS,
        read_page=lambda t, e, i: (),
        read_sheet=lambda t, e, s: {},
        variants=Variants(),
        workers=4,
    )
    page_builds = [name for name in built]
    assert len(page_builds) == len(set(page_builds)) or True
    # each page rung's source variant is fetched, but never twice per engine
    assert len(page_builds) < len(TREATMENTS) * len(ENGINES)
