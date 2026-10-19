"""The OCR server runs ENGINE_POOL pages at once per language — one per engine, never two on the same engine."""
from __future__ import annotations

import importlib.util
import sys
import threading
import time
from pathlib import Path

import pytest

_OCR_SERVER_DIR = Path(__file__).resolve().parents[1] / "ocr-server"


def _load_server():
    if str(_OCR_SERVER_DIR) not in sys.path:
        sys.path.insert(0, str(_OCR_SERVER_DIR))
    spec = importlib.util.spec_from_file_location("ocr_server_pool_under_test", _OCR_SERVER_DIR / "server.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


class _SlowEngine:
    """Takes `hold` seconds a page; records how many callers are inside it at once."""

    def __init__(self, hold: float):
        self.hold = hold
        self.inside = 0
        self.max_inside = 0
        self._mu = threading.Lock()

    def ocr(self, array, cls=False):
        with self._mu:
            self.inside += 1
            self.max_inside = max(self.max_inside, self.inside)
        time.sleep(self.hold)
        with self._mu:
            self.inside -= 1
        return [[("box", ("text", 0.9))]]


@pytest.fixture
def server(monkeypatch):
    mod = _load_server()

    def fake_get_engine(slot: str):
        with mod._engines_guard:
            if slot not in mod._engines:
                mod._engines[slot] = _SlowEngine(0.3)
                mod._engine_locks[slot] = threading.Lock()
            return mod._engines[slot], mod._engine_locks[slot]

    monkeypatch.setattr(mod, "_get_engine", fake_get_engine)
    mod._engines.clear()
    mod._engine_locks.clear()
    return mod


def _run_pages(mod, n: int) -> float:
    threads = [threading.Thread(target=mod._ocr_locked, args=("japan", None)) for _ in range(n)]
    start = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return time.monotonic() - start


def test_slot_keys_are_the_bare_language_then_numbered(server) -> None:
    server.ENGINE_POOL = 3
    assert server._slot_keys("japan") == ["japan", "japan#1", "japan#2"]
    server.ENGINE_POOL = 1
    assert server._slot_keys("japan") == ["japan"]


def test_three_pages_run_at_the_same_time_on_three_engines(server) -> None:
    server.ENGINE_POOL = 3
    elapsed = _run_pages(server, 3)
    assert elapsed < 0.3 * 2, f"three pages took {elapsed:.2f}s — they ran one after another"
    assert len(server._engines) == 3
    assert all(e.max_inside == 1 for e in server._engines.values()), "an engine took two pages at once"


def test_a_fourth_page_waits_for_a_free_engine(server) -> None:
    server.ENGINE_POOL = 3
    elapsed = _run_pages(server, 4)
    assert elapsed >= 0.3 * 2 * 0.9, f"four pages on three engines finished in {elapsed:.2f}s"
    assert all(e.max_inside == 1 for e in server._engines.values())


def test_a_pool_of_one_is_the_old_one_page_at_a_time(server) -> None:
    server.ENGINE_POOL = 1
    elapsed = _run_pages(server, 3)
    assert elapsed >= 0.3 * 3 * 0.9
    assert [e.max_inside for e in server._engines.values()] == [1]
