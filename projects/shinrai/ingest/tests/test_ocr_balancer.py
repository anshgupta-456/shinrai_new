"""The OCR balancer sends each page to the OCR process with the fewest pages in flight."""
from __future__ import annotations

import asyncio
import importlib.util
import sys
import time
from pathlib import Path

import httpx

_OCR_SERVER_DIR = Path(__file__).resolve().parents[1] / "ocr-server"
URLS = ["http://ocr1", "http://ocr2", "http://ocr3"]


def _load():
    if str(_OCR_SERVER_DIR) not in sys.path:
        sys.path.insert(0, str(_OCR_SERVER_DIR))
    spec = importlib.util.spec_from_file_location("ocr_balancer_under_test", _OCR_SERVER_DIR / "balancer.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


class Fleet:
    """Fake OCR processes behind an httpx transport: each takes `hold` seconds a page, one per request."""

    def __init__(self, hold=0.2, refuse=(), hang=(), slow=None, drain=(), flap=None, drop=(), slow_health=()):
        self.slow_health = set(slow_health)  # a replica busy reading: its /health does not answer in time
        self.health_calls = {u: 0 for u in URLS}
        self.drop = set(drop)  # the connection dies before any answer, like a replica that just exited
        self.flap = dict(flap or {})  # base -> number of calls still to refuse before it is back
        self.hold, self.refuse, self.hang, self.drain = hold, set(refuse), set(hang), set(drain)
        self.slow = slow or {}
        self.calls = {u: 0 for u in URLS}
        self.inside = {u: 0 for u in URLS}
        self.max_inside = {u: 0 for u in URLS}

    async def handler(self, request: httpx.Request) -> httpx.Response:
        base = f"{request.url.scheme}://{request.url.host}"
        if base in self.refuse:
            raise httpx.ConnectError("refused", request=request)
        if request.url.path == "/health":
            self.health_calls[base] += 1
            if base in self.slow_health:
                raise httpx.ReadTimeout("busy reading", request=request)
            return httpx.Response(200, json={"status": "healthy"})
        self.calls[base] += 1
        if base in self.drop:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.", request=request)
        if self.flap.get(base, 0) > 0:
            self.flap[base] -= 1
            return httpx.Response(503, json={"detail": "restarting"}, headers={"x-ocr-draining": "1"})
        if base in self.drain:
            return httpx.Response(503, json={"detail": "restarting"}, headers={"x-ocr-draining": "1"})
        if base in self.hang:
            raise httpx.ReadTimeout("slow", request=request)
        self.inside[base] += 1
        self.max_inside[base] = max(self.max_inside[base], self.inside[base])
        await asyncio.sleep(self.slow.get(base, self.hold))
        self.inside[base] -= 1
        return httpx.Response(200, json={"results": [], "served_by": base})

    def balancer(self, mod):
        client = httpx.AsyncClient(transport=httpx.MockTransport(self.handler))
        return mod.Balancer(URLS, client)


async def _pages(bal, n):
    return await asyncio.gather(*(bal.ocr(b"x", "multipart/form-data; boundary=b") for _ in range(n)))


def test_three_files_at_once_go_to_three_different_processes() -> None:
    mod, fleet = _load(), Fleet()
    bal = fleet.balancer(mod)
    start = time.monotonic()
    out = asyncio.run(_pages(bal, 3))
    elapsed = time.monotonic() - start
    assert all(r.status_code == 200 for r in out)
    assert elapsed < 0.2 * 2, f"three pages took {elapsed:.2f}s — they queued on one process"
    assert sorted(fleet.calls.values()) == [1, 1, 1]


def test_more_pages_than_processes_spread_evenly_and_never_double_up_a_process() -> None:
    mod, fleet = _load(), Fleet()
    bal = fleet.balancer(mod)
    asyncio.run(_pages(bal, 6))
    assert sorted(fleet.calls.values()) == [2, 2, 2]
    assert max(fleet.max_inside.values()) <= 2


def test_a_process_stuck_on_a_long_page_gets_no_more_until_it_is_free() -> None:
    mod, fleet = _load(), Fleet(hold=0.02, slow={"http://ocr1": 0.6})
    bal = fleet.balancer(mod)

    async def go():
        long_page = asyncio.create_task(bal.ocr(b"x", "t"))  # the first page goes to ocr1 and sits there
        await asyncio.sleep(0.05)
        for _ in range(6):
            await bal.ocr(b"x", "t")
        await long_page

    asyncio.run(go())
    assert fleet.calls["http://ocr1"] == 1, "round-robin would have given the busy process more pages"


def test_a_busy_process_is_avoided_while_others_are_idle() -> None:
    mod, fleet = _load(), Fleet(hold=0.3)
    bal = fleet.balancer(mod)

    async def go():
        first = asyncio.create_task(bal.ocr(b"x", "t"))
        await asyncio.sleep(0.05)  # the first page is in flight on one process
        second = await bal.ocr(b"x", "t")
        await first
        return second

    asyncio.run(go())
    assert sorted(fleet.calls.values()) == [0, 1, 1] or sorted(fleet.calls.values()) == [1, 1, 0]


def test_a_process_that_refuses_the_connection_is_skipped_and_the_page_still_reads() -> None:
    mod, fleet = _load(), Fleet(refuse=["http://ocr1"])
    bal = fleet.balancer(mod)
    out = asyncio.run(_pages(bal, 4))
    assert all(r.status_code == 200 for r in out)
    assert fleet.calls["http://ocr1"] == 0


def test_a_timeout_is_reported_not_retried_on_another_process() -> None:
    mod, fleet = _load(), Fleet(hang=["http://ocr1", "http://ocr2", "http://ocr3"])
    bal = fleet.balancer(mod)
    out = asyncio.run(_pages(bal, 1))
    assert out[0].status_code == 504
    assert sum(fleet.calls.values()) == 1, "a page a process already started must not be sent again"


def test_every_process_down_is_a_503() -> None:
    mod, fleet = _load(), Fleet(refuse=URLS)
    mod.WAIT_S = 0
    bal = fleet.balancer(mod)
    assert asyncio.run(_pages(bal, 1))[0].status_code == 503


def test_health_is_up_while_any_process_is_up() -> None:
    mod = _load()
    assert asyncio.run(Fleet(refuse=["http://ocr1", "http://ocr2"]).balancer(mod).health())["backends_up"] == 1
    assert asyncio.run(Fleet(refuse=URLS).balancer(mod).health())["status"] == "down"


def test_a_draining_process_is_skipped_and_the_page_goes_to_another() -> None:
    mod, fleet = _load(), Fleet(drain=["http://ocr1"])
    bal = fleet.balancer(mod)
    out = asyncio.run(_pages(bal, 5))
    assert all(r.status_code == 200 for r in out), "a page a draining process refused must be read elsewhere"
    assert fleet.calls["http://ocr1"] == 1, "after one refusal the draining process is left alone while it restarts"


def test_every_process_draining_is_a_503_not_a_lost_page_report() -> None:
    mod, fleet = _load(), Fleet(drain=URLS)
    mod.WAIT_S = 0
    bal = fleet.balancer(mod)
    assert asyncio.run(_pages(bal, 1))[0].status_code == 503


def test_a_page_waits_for_a_replica_to_come_back_instead_of_failing() -> None:
    """All three replicas restarting at once is a short outage: the page is held and read when the first one is back."""
    mod = _load()
    mod.WAIT_S = 10
    fleet = Fleet(hold=0.01, flap={u: 3 for u in URLS})  # each refuses its first three calls, as if still restarting
    bal = fleet.balancer(mod)
    out = asyncio.run(_pages(bal, 2))
    assert all(r.status_code == 200 for r in out)


def test_the_wait_is_bounded() -> None:
    mod = _load()
    mod.WAIT_S = 1.5
    fleet = Fleet(drain=URLS)
    bal = fleet.balancer(mod)
    start = time.monotonic()
    assert asyncio.run(_pages(bal, 1))[0].status_code == 503
    assert 1.0 <= time.monotonic() - start < 6.0


def test_a_dropped_connection_is_retried_on_another_process_not_a_500() -> None:
    mod, fleet = _load(), Fleet(hold=0.01, drop=["http://ocr1"])
    bal = fleet.balancer(mod)
    out = asyncio.run(_pages(bal, 4))
    assert all(r.status_code == 200 for r in out)


def test_replicas_reading_pages_are_busy_not_down_and_are_not_asked() -> None:
    # 2026-11-27 on the model box: every replica was reading, each missed the health check, and the balancer said
    # "down, 0 of 3" — the bring-up then reads that as a dead service.
    mod, fleet = _load(), Fleet(hold=0.5, slow_health=URLS)
    bal = fleet.balancer(mod)

    async def run():
        pages = asyncio.ensure_future(_pages(bal, 3))
        await asyncio.sleep(0.1)
        h = await bal.health()
        await pages
        return h

    h = asyncio.run(run())
    assert h == {"status": "healthy", "backends_up": 3, "backends_busy": 3, "backends": 3}
    assert fleet.health_calls == {u: 0 for u in URLS}, "a replica holding pages is not kept waiting by a health check"


def test_a_replica_that_answered_a_page_recently_is_up_though_its_health_times_out() -> None:
    mod, fleet = _load(), Fleet(hold=0.01, slow_health=URLS)
    bal = fleet.balancer(mod)
    asyncio.run(_pages(bal, 1))  # one replica has just answered a page
    h = asyncio.run(bal.health())
    assert (h["status"], h["backends_up"], h["backends_busy"]) == ("healthy", 1, 1)
    mod.RECENT_ANSWER_S = 0  # long silence: a replica that answers nothing at all is down
    assert asyncio.run(bal.health()) == {"status": "down", "backends_up": 0, "backends_busy": 0, "backends": 3}


def test_a_replica_resting_after_a_refusal_is_down_even_with_pages_counted() -> None:
    mod, fleet = _load(), Fleet()
    bal = fleet.balancer(mod)
    bal.resting_until["http://ocr1"] = time.monotonic() + 60
    bal.inflight["http://ocr1"] = 1
    h = asyncio.run(bal.health())
    assert (h["backends_up"], h["backends_busy"]) == (2, 0)
