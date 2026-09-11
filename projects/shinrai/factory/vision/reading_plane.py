"""Is anybody there to read the drawing? Asked only when a document came back empty.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. The OCR, the document lane and the vision model sit behind a tunnel to the GPU box,
and the tunnel drops. When it does, every upload comes back with nothing read on any
page, and the pipeline reported that as ``source_pages_unread`` + ``no_entities`` -- a
verdict on the DRAWING ("its pages could not be read") for what was an outage of the
PLANE ("nobody was there to read them"). MEASURED 2026-09-11: a four-page customer PDF
that reads 306 x 50 with six holes once the tunnel is back was shown to the operator as
a drawing with no geometry, and the operator concluded the reader was wrong.

This module asks the services directly, and waits a bounded while for them to come back
-- the tunnel self-heals in minutes -- before the run gives up. A drawing that reads
empty while every service answers is still an unread drawing, and is reported as one;
this only separates the two.

It owns no geometry and reads no text. Every probe is a GET with a short timeout, and
every knob is an environment variable so a deployment without a tunnel can turn the
wait down to nothing.
"""
from __future__ import annotations

import asyncio
import os
import time
from typing import Awaitable, Callable

import httpx

#: One probe's timeout. Health endpoints answer in milliseconds; a probe that takes
#: longer than this is a probe of a dead tunnel, which hangs rather than refuses.
PROBE_TIMEOUT_S = float(os.environ.get("FACTORY_READING_PLANE_PROBE_TIMEOUT", "4"))
#: How long a run waits for the plane to come back before it gives up. The FE polls a
#: job for 1800 s; four minutes is inside that and outside a tunnel's usual reconnect.
WAIT_S = float(os.environ.get("FACTORY_READING_PLANE_WAIT_S", "240"))
#: How often it asks again while waiting.
POLL_S = float(os.environ.get("FACTORY_READING_PLANE_POLL_S", "10"))


def reading_service_probes() -> list[tuple[str, str]]:
    """``(name, health URL)`` for every reading service this deployment is configured with.

    Read at call time, not import time, so a test or a deployment can change the
    environment and be believed.
    """
    from factory_ocr import DEFAULT_INGEST_URL, DIRECT_OCR_URL

    probes: list[tuple[str, str]] = []
    if DEFAULT_INGEST_URL:
        probes.append(("ingest", DEFAULT_INGEST_URL.rstrip("/") + "/health"))
    if DIRECT_OCR_URL:
        base = DIRECT_OCR_URL.rstrip("/")
        if base.endswith("/ocr"):
            base = base[: -len("/ocr")]
        probes.append(("ocr", base + "/health"))
    vl = os.environ.get("FACTORY_QWEN9B_VL_URL", "").rstrip("/")
    if vl:
        probes.append(("vision", vl + "/models"))
    return probes


async def _answers(url: str, timeout_s: float) -> bool:
    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            resp = await client.get(url)
            return resp.status_code < 500
    except Exception:  # noqa: BLE001 -- a probe that raises is a service that is down
        return False


async def services_down(
    probes: list[tuple[str, str]] | None = None, *, timeout_s: float = PROBE_TIMEOUT_S
) -> list[str]:
    """Names of the configured reading services that do not answer. ``[]`` when all do."""
    probes = reading_service_probes() if probes is None else probes
    if not probes:
        return []
    answered = await asyncio.gather(*(_answers(url, timeout_s) for _, url in probes))
    return [name for (name, _), ok in zip(probes, answered) if not ok]


async def wait_for_reading_plane(
    *,
    wait_s: float | None = None,
    poll_s: float | None = None,
    probes: list[tuple[str, str]] | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> tuple[list[str], float]:
    """Poll until every service answers or the wait runs out.

    Returns ``(still_down, waited_s)``: the services that never came back (empty when
    they all did) and how long was spent finding out. ``clock`` and ``sleep`` are
    injectable so the wait can be tested without waiting.
    """
    wait_s = WAIT_S if wait_s is None else wait_s
    poll_s = POLL_S if poll_s is None else poll_s
    started = clock()
    down = await services_down(probes)
    while down and (clock() - started) < wait_s:
        await sleep(max(0.0, min(poll_s, wait_s - (clock() - started))))
        down = await services_down(probes)
    return down, clock() - started
