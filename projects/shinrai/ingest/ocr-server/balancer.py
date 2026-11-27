"""SHINRAI OCR balancer — several OCR server processes behind ONE address (:8829).

Each OCR process reads one page at a time (PaddleOCR is not thread-safe). To read several users' files at once there are several
processes; this sends every page to the process with the fewest pages in flight, so three files uploaded together land on three
different processes. MEASURED on the model box: 3 processes read 9 pages 2.3x faster than 1; 3 engines in one process, and
`uvicorn --workers 3` (the kernel hands connections out unevenly), did not.

Stateless and CPU-light: it never decodes an image, only forwards the request bytes. Backends come from SHINRAI_OCR_BACKENDS
(comma-separated base URLs). A backend that refuses the connection is skipped for the page and rested for a few seconds; a page a
backend has already started is never re-sent (a timeout is reported, not retried).

Run: uvicorn balancer:app --host 0.0.0.0 --port 8829
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import os
import time

import httpx
from fastapi import FastAPI, Request, Response

logger = logging.getLogger("shinrai-ocr-balancer")

REST_SECONDS = 5.0
DRAIN_REST_SECONDS = 20.0  # a draining replica exits within seconds and needs ~40 s to load its models again
# one page can take minutes on a slow CPU, and a page waiting behind others on a busy backend waits too
FORWARD_TIMEOUT_S = float(os.environ.get("SHINRAI_OCR_BALANCER_TIMEOUT_S", "900"))
# Every replica refusing at once (all restarting after a memory drain, or all down) is a short outage, not a verdict on the page: hold the
# page and keep trying for this long before answering 503. A replica needs ~40 s to load its models again.
WAIT_S = float(os.environ.get("SHINRAI_OCR_BALANCER_WAIT_S", "90"))
# A replica reading pages answers /health late or not at all: on the model box under load (2026-11-27) one took 13.8 s, all
# three missed the 3 s check, and the balancer reported "down, 0 of 3" while every replica was reading. Busy is not down:
# a replica holding pages, or one that answered a page this recently, counts as up without being asked.
RECENT_ANSWER_S = float(os.environ.get("SHINRAI_OCR_BALANCER_RECENT_S", "120"))
HEALTH_TIMEOUT_S = float(os.environ.get("SHINRAI_OCR_BALANCER_HEALTH_TIMEOUT_S", "10"))


class Balancer:
    def __init__(self, backends: list[str], client: httpx.AsyncClient | None = None):
        if not backends:
            raise ValueError("SHINRAI_OCR_BACKENDS lists no backend")
        self.backends = [b.rstrip("/") for b in backends]
        self.inflight = {b: 0 for b in self.backends}
        self.resting_until = {b: 0.0 for b in self.backends}
        # when each backend last ANSWERED a page (any HTTP answer: it is alive and reading)
        self.last_answer = {b: float("-inf") for b in self.backends}
        self._turn = itertools.count()
        # No kept-alive connections: a replica that restarted (memory limit) leaves a dead pooled connection behind, and the next page sent
        # down it failed with "server disconnected". A fresh loopback connection per page costs nothing next to a ~10 s page.
        self.client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(FORWARD_TIMEOUT_S, connect=5.0), limits=httpx.Limits(max_keepalive_connections=0)
        )

    def _order(self) -> list[str]:
        """Backends best-first: not resting, fewest in flight; ties go round-robin so an idle pool is used evenly."""
        now = time.monotonic()
        start = next(self._turn) % len(self.backends)
        rotated = self.backends[start:] + self.backends[:start]
        awake = [b for b in rotated if self.resting_until[b] <= now]
        asleep = [b for b in rotated if self.resting_until[b] > now]
        return sorted(awake, key=lambda b: self.inflight[b]) + asleep

    async def ocr(self, body: bytes, content_type: str) -> Response:
        last: Exception | None = None
        deadline = time.monotonic() + WAIT_S
        while True:
            for backend in self._order():
                self.inflight[backend] += 1
                try:
                    res = await self.client.post(f"{backend}/ocr", content=body, headers={"content-type": content_type})
                except httpx.ConnectError as exc:
                    # nothing was sent to the engine, so the page can safely go to the next backend
                    self.resting_until[backend] = time.monotonic() + REST_SECONDS
                    logger.warning("OCR backend %s refused the connection — resting it, trying the next", backend)
                    last = exc
                    continue
                except httpx.TimeoutException:
                    return Response(content=b'{"detail":"OCR backend timed out"}', status_code=504, media_type="application/json")
                except httpx.TransportError as exc:
                    # the connection dropped (replica exited, stale socket): reading a page is repeatable, so another replica reads it
                    self.resting_until[backend] = time.monotonic() + REST_SECONDS
                    logger.warning("OCR backend %s dropped the connection (%s) — resting it, trying the next", backend, type(exc).__name__)
                    last = exc
                    continue
                finally:
                    self.inflight[backend] -= 1
                self.last_answer[backend] = time.monotonic()
                if res.status_code == 503 and res.headers.get("x-ocr-draining"):
                    # the replica is over its memory ceiling and restarting: it did not take the page, so send it elsewhere
                    self.resting_until[backend] = time.monotonic() + DRAIN_REST_SECONDS
                    logger.info("OCR backend %s is draining for a memory restart — next backend", backend)
                    last = RuntimeError("draining")
                    continue
                return Response(
                    content=res.content,
                    status_code=res.status_code,
                    media_type=res.headers.get("content-type", "application/json"),
                )
            if time.monotonic() >= deadline:
                break
            await asyncio.sleep(1.0)  # nobody could take the page: wait for a replica to come back
        logger.error("no OCR backend reachable for %.0f s: %s", WAIT_S, last)
        return Response(content=b'{"detail":"no OCR backend available"}', status_code=503, media_type="application/json")

    async def health(self) -> dict:
        async def one(backend: str) -> str:
            now = time.monotonic()
            if self.resting_until[backend] > now:
                return "down"  # it refused a page or is restarting for its memory limit
            if self.inflight[backend] > 0:
                return "busy"  # it holds pages it accepted: alive, and not to be kept waiting by a health check
            try:
                if (await self.client.get(f"{backend}/health", timeout=HEALTH_TIMEOUT_S)).status_code == 200:
                    return "up"
            except httpx.HTTPError:
                pass
            return "busy" if now - self.last_answer[backend] < RECENT_ANSWER_S else "down"

        states = await asyncio.gather(*(one(b) for b in self.backends))
        alive = sum(1 for s in states if s != "down")
        return {
            "status": "healthy" if alive else "down",
            "backends_up": alive,
            "backends_busy": sum(1 for s in states if s == "busy"),
            "backends": len(states),
        }


def create_app(backends: list[str], client: httpx.AsyncClient | None = None) -> FastAPI:
    balancer = Balancer(backends, client)
    app = FastAPI()
    app.state.balancer = balancer

    @app.post("/ocr")
    async def ocr(request: Request):
        return await balancer.ocr(await request.body(), request.headers.get("content-type", "application/octet-stream"))

    @app.get("/health")
    async def health(response: Response):
        h = await balancer.health()
        if h["status"] != "healthy":
            response.status_code = 503
        return h

    return app


app = create_app([b.strip() for b in os.environ.get("SHINRAI_OCR_BACKENDS", "").split(",") if b.strip()] or ["http://127.0.0.1:8830"])
