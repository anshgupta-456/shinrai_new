"""The direct OCR rescue answers on a slow box: upright first, the rotation sweep only when it can finish.

MEASURED 2026-11-27 on the .206 box (CPU OCR shared with Corporate), the saddle photo (normaldrawing_1, one page
rendered 7306 x 5189), straight to the OCR server:

    language=japan                       50.6 s   30 items, garbled
    language=auto                       124.2 s   23 items: 3.2t R551 550 1150 R576 475 100 ...
    language=auto, orientations=0,90,270 370.7 s   23 items

Ingest's PDF reader gives up on its OCR request at ~60 s (503 after 61.05 s), so ingest read nothing, and this rescue
asked for the sweep under the 120 s ingest timeout it shared -- ReadTimeout every time. Three runs of the saddle
built no solid (`service_unavailable`). On .53 the same drawing passed.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

pytest.importorskip("factory_kernel")

import factory_ocr as F  # noqa: E402

UPRIGHT = [{"text": "1150", "bbox": [0, 0, 10, 10]}, {"text": "R551", "bbox": [0, 20, 10, 30]}]
SWEPT = UPRIGHT + [{"text": "550", "bbox": [40, 0, 50, 10]}]


class _Server:
    """Answers like the OCR server, taking the scripted seconds of a fake clock per request."""

    def __init__(self, seconds: dict[str, float], fail: set[str] = frozenset()):
        self.seconds, self.fail, self.now, self.calls, self.connects = seconds, fail, 0.0, [], []

    def client(self, timeout=None, **_kw):
        server = self
        server.connects.append(getattr(timeout, "connect", None))
        timeout = getattr(timeout, "read", timeout)

        class _Client:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            async def post(self, url, data=None, files=None):
                turns = (data or {}).get("orientations", "")
                server.calls.append((turns, float(timeout)))
                took = server.seconds.get(turns, 1.0)
                if took > float(timeout):
                    server.now += float(timeout)
                    raise httpx.ReadTimeout("read timed out")
                server.now += took
                if turns in server.fail:
                    return httpx.Response(503, json={"error": "busy"})
                return httpx.Response(200, json={"results": SWEPT if "90" in turns else UPRIGHT})

        return _Client()


@pytest.fixture
def page(tmp_path: Path) -> Path:
    p = tmp_path / "page.png"
    p.write_bytes(b"\x89PNG fake")
    return p


def _wire(monkeypatch, server: _Server, orientations: str = "0,90,270") -> None:
    monkeypatch.setattr(F, "DIRECT_OCR_URL", "http://ocr:8829")
    monkeypatch.setattr(F, "DIRECT_OCR_ORIENTATIONS", orientations)
    monkeypatch.setattr(F.httpx, "AsyncClient", server.client)
    monkeypatch.setattr(F, "_clock", lambda: server.now)


def test_the_saddle_photo_is_read_upright_when_the_sweep_cannot_finish(monkeypatch, page) -> None:
    server = _Server({"0": 124.2, "0,90,270": 370.7})
    _wire(monkeypatch, server)
    items = asyncio.run(F.direct_ocr_items(page))
    assert [i["text"] for i in items] == ["1150", "R551"]
    assert [c[0] for c in server.calls] == ["0"], "the sweep was asked although it could not finish"


def test_the_rescue_waits_longer_than_the_ingest_timeout(monkeypatch, page) -> None:
    server = _Server({"0": 124.2, "0,90,270": 370.7})
    _wire(monkeypatch, server)
    asyncio.run(F.direct_ocr_items(page))
    assert server.calls[0][1] >= 600 > F.INGEST_TIMEOUT
    assert server.connects[0] is not None and server.connects[0] <= 10, "an OCR that is not there would hang the job"


def test_a_fast_page_still_gets_the_sweep(monkeypatch, page) -> None:
    server = _Server({"0": 4.0, "0,90,270": 12.0})
    _wire(monkeypatch, server)
    items = asyncio.run(F.direct_ocr_items(page))
    assert [i["text"] for i in items] == ["1150", "R551", "550"]
    assert [c[0] for c in server.calls] == ["0", "0,90,270"]
    assert server.calls[1][1] == F.DIRECT_OCR_SWEEP_BUDGET


def test_a_sweep_that_runs_out_of_time_keeps_the_upright_read(monkeypatch, page) -> None:
    server = _Server({"0": 4.0, "0,90,270": 900.0})
    _wire(monkeypatch, server)
    assert [i["text"] for i in asyncio.run(F.direct_ocr_items(page))] == ["1150", "R551"]


def test_a_sweep_the_server_refuses_keeps_the_upright_read(monkeypatch, page) -> None:
    server = _Server({"0": 4.0, "0,90,270": 5.0}, fail={"0,90,270"})
    _wire(monkeypatch, server)
    assert [i["text"] for i in asyncio.run(F.direct_ocr_items(page))] == ["1150", "R551"]


def test_an_upright_read_that_fails_is_nothing(monkeypatch, page) -> None:
    server = _Server({"0": 4.0}, fail={"0"})
    _wire(monkeypatch, server)
    assert asyncio.run(F.direct_ocr_items(page)) == []
    assert [c[0] for c in server.calls] == ["0"]


def test_upright_only_is_one_request(monkeypatch, page) -> None:
    server = _Server({"0": 4.0})
    _wire(monkeypatch, server, orientations="0")
    asyncio.run(F.direct_ocr_items(page))
    assert [c[0] for c in server.calls] == ["0"]


def test_no_orientations_leaves_the_server_its_default(monkeypatch, page) -> None:
    server = _Server({"": 4.0})
    _wire(monkeypatch, server, orientations="")
    assert [i["text"] for i in asyncio.run(F.direct_ocr_items(page))] == ["1150", "R551"]
    assert [c[0] for c in server.calls] == [""]


def test_the_text_rescue_takes_the_same_route(monkeypatch, page) -> None:
    server = _Server({"0": 124.2, "0,90,270": 370.7})
    _wire(monkeypatch, server)
    assert asyncio.run(F.direct_ocr_text(page)) == "1150\nR551"
    assert [c[0] for c in server.calls] == ["0"]
