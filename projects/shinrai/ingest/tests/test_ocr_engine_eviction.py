"""A PaddleOCR engine that has thrown the OneDNN primitive error is rebuilt, not reused.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED (H200, 2026-09-04). The `japan` engine threw `could not execute a primitive`
once at 19:13 the previous evening, after a run of successful requests, and then failed
12 of its next 21 — page-dependent, deterministic per page — while the separately cached
`en` engine kept working on the same pages. The process had been up since 18:12; the
pages had not changed. One customer drawing (normaldrawing_2) read zero of two pages on
two consecutive re-scores and fell to `source_pages_unread` — correctly fail-closed, and
entirely avoidable.

These tests use fakes for the engine: the property under test is the cache's behaviour
on that error, which is engine-free.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_OCR_SERVER_DIR = Path(__file__).resolve().parents[1] / "ocr-server"


def _load_server():
    if str(_OCR_SERVER_DIR) not in sys.path:
        sys.path.insert(0, str(_OCR_SERVER_DIR))
    spec = importlib.util.spec_from_file_location("ocr_server_under_test", _OCR_SERVER_DIR / "server.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


class _Engine:
    def __init__(self, name: str, *, poison_times: int = 0):
        self.name = name
        self.poison_times = poison_times
        self.calls = 0

    def ocr(self, array, cls=False):
        self.calls += 1
        if self.calls <= self.poison_times:
            raise RuntimeError("could not execute a primitive")
        return [[("box", ("text", 0.9))]]


@pytest.fixture
def server(monkeypatch):
    mod = _load_server()
    built: list[_Engine] = []

    def fake_get_engine(lang: str):
        import threading

        with mod._engines_guard:
            if lang not in mod._engines:
                fresh = _Engine(f"{lang}#{len(built) + 1}")
                built.append(fresh)
                mod._engines[lang] = fresh
                mod._engine_locks[lang] = threading.Lock()
            return mod._engines[lang], mod._engine_locks[lang]

    monkeypatch.setattr(mod, "_get_engine", fake_get_engine)
    mod.ENGINE_POOL = 1  # these tests are about ONE engine's cache; the pool has its own tests (test_ocr_engine_pool.py)
    mod._engines.clear()
    mod._engine_locks.clear()
    mod._built = built  # type: ignore[attr-defined]
    return mod


def test_a_poisoned_engine_is_evicted_and_the_request_succeeds_on_a_fresh_one(server) -> None:
    import threading

    poisoned = _Engine("japan#0", poison_times=1)
    server._engines["japan"] = poisoned
    server._engine_locks["japan"] = threading.Lock()

    out = server._ocr_locked("japan", array=None)

    assert out == [[("box", ("text", 0.9))]]
    assert poisoned.calls == 1, "the poisoned engine was tried exactly once"
    assert server._engines["japan"] is not poisoned, "and is no longer the cached engine"
    assert len(server._built) == 1 and server._built[0].calls == 1


def test_a_fresh_engine_that_also_fails_raises_instead_of_looping(server) -> None:
    import threading

    server._engines["japan"] = _Engine("japan#0", poison_times=1)
    server._engine_locks["japan"] = threading.Lock()
    # every rebuilt engine is poisoned too
    original = server._get_engine

    def always_poisoned(lang: str):
        engine, lock = original(lang)
        engine.poison_times = 99
        return engine, lock

    server._get_engine = always_poisoned
    with pytest.raises(RuntimeError, match="could not execute a primitive"):
        server._ocr_locked("japan", array=None)
    assert len(server._built) == 1, "one rebuild, not a retry loop"


def test_an_unrelated_runtime_error_propagates_without_eviction(server) -> None:
    import threading

    class Broken(_Engine):
        def ocr(self, array, cls=False):
            self.calls += 1
            raise RuntimeError("CUDA out of memory")

    broken = Broken("japan#0")
    server._engines["japan"] = broken
    server._engine_locks["japan"] = threading.Lock()
    with pytest.raises(RuntimeError, match="CUDA out of memory"):
        server._ocr_locked("japan", array=None)
    assert server._engines["japan"] is broken, "only the poison error evicts"
    assert server._built == []


def test_evicting_a_language_that_was_never_loaded_is_a_no_op(server) -> None:
    server._evict_engine("klingon")
    assert "klingon" not in server._engines


def test_eviction_is_per_language(server) -> None:
    import threading

    en = _Engine("en#0")
    server._engines["en"] = en
    server._engine_locks["en"] = threading.Lock()
    server._engines["japan"] = _Engine("japan#0", poison_times=1)
    server._engine_locks["japan"] = threading.Lock()

    server._ocr_locked("japan", array=None)
    assert server._engines["en"] is en, "the healthy en engine is untouched"
