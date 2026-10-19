"""A replica that grows past SHINRAI_OCR_MAX_RSS_MB stops taking pages, finishes its last one, and exits (run_replica.sh restarts it)."""
from __future__ import annotations

import importlib.util
import io
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_OCR_SERVER_DIR = Path(__file__).resolve().parents[1] / "ocr-server"


def _load():
    if str(_OCR_SERVER_DIR) not in sys.path:
        sys.path.insert(0, str(_OCR_SERVER_DIR))
    spec = importlib.util.spec_from_file_location("ocr_server_memory_under_test", _OCR_SERVER_DIR / "server.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


class _FakeTimer:
    started: list = []

    def __init__(self, delay, fn):
        self.delay, self.fn, self.daemon = delay, fn, False

    def start(self):
        _FakeTimer.started.append(self)


class _FakeThreading:
    Lock = staticmethod(threading.Lock)
    Timer = _FakeTimer


@pytest.fixture
def server(monkeypatch):
    mod = _load()
    _FakeTimer.started = []
    monkeypatch.setattr(mod, "threading", _FakeThreading)
    mod.MAX_RSS_MB = 1000
    mod._rss_now = 500
    monkeypatch.setattr(mod, "_rss_mb", lambda: mod._rss_now)
    return mod


def _page(mod):
    assert mod._admit()
    mod._finished()


def test_under_the_limit_nothing_happens(server) -> None:
    for _ in range(5):
        _page(server)
    assert server._draining is False and _FakeTimer.started == []


def test_over_the_limit_the_process_drains_and_schedules_one_exit(server) -> None:
    server._rss_now = 1500
    _page(server)
    assert server._draining is True
    assert len(_FakeTimer.started) == 1
    assert _FakeTimer.started[0].fn is server._exit_now
    assert server._admit() is False, "a draining process takes no more pages"


def test_the_exit_waits_for_the_last_page_in_flight(server) -> None:
    assert server._admit() and server._admit()  # two pages being read
    server._rss_now = 1500
    server._finished()  # first done: over the limit, but a page is still being read
    assert server._draining is True and _FakeTimer.started == []
    server._finished()  # last one done
    assert len(_FakeTimer.started) == 1


def test_a_limit_of_zero_switches_it_off(server) -> None:
    server.MAX_RSS_MB = 0
    server._rss_now = 10**6
    _page(server)
    assert server._draining is False and _FakeTimer.started == []


def test_an_unreadable_rss_never_drains(server, monkeypatch) -> None:
    monkeypatch.setattr(server, "_rss_mb", lambda: None)
    _page(server)
    assert server._draining is False


def test_the_endpoint_answers_503_with_the_drain_header_when_draining(server, monkeypatch) -> None:
    async def fake_page(file, language, orientations):
        return {"results": []}

    monkeypatch.setattr(server, "_ocr_page", fake_page)
    client = TestClient(server.app)
    files = {"file": ("p.png", io.BytesIO(b"x"), "image/png")}
    assert client.post("/ocr", files=files).status_code == 200
    server._rss_now = 5000
    assert client.post("/ocr", files={"file": ("p.png", io.BytesIO(b"x"), "image/png")}).status_code == 200  # this page still completes
    refused = client.post("/ocr", files={"file": ("p.png", io.BytesIO(b"x"), "image/png")})
    assert refused.status_code == 503 and refused.headers["x-ocr-draining"] == "1"


def test_the_tuning_knobs_reach_paddleocr_only_when_set(monkeypatch) -> None:
    monkeypatch.setenv("SHINRAI_OCR_REC_BATCH", "1")
    monkeypatch.delenv("SHINRAI_OCR_CPU_THREADS", raising=False)
    assert _load()._TUNING == {"rec_batch_num": 1}
    monkeypatch.delenv("SHINRAI_OCR_REC_BATCH", raising=False)
    assert _load()._TUNING == {}, "unset means PaddleOCR's own defaults"
