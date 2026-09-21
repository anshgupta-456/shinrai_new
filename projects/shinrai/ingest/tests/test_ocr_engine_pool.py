"""A busy predictor is not queued behind: a second caller gets a second predictor.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED (Factory drawing lane, 2026-09-20). One page of a customer PDF cost 359 OCR
calls at ~3.75 s each while this server sat at ~105 % CPU — one core of sixteen — because
every call queued behind a single engine lock. The client
(`drawing_pipeline.ocr.region_refiner.WORKERS`) was asking for four at once.

The lock itself is NOT the bug and is not weakened here: concurrent `.ocr()` on ONE
PaddleOCR predictor corrupts results across requests. These tests pin the two halves of
the fix — a second caller gets a DIFFERENT predictor, and no predictor is ever shared —
plus the default, which must stay exactly what it was for every other consumer of this
shared server.
"""
from __future__ import annotations

import importlib.util
import sys
import threading
from pathlib import Path

import pytest

_OCR_SERVER_DIR = Path(__file__).resolve().parents[1] / "ocr-server"


def _load_server(monkeypatch, pool: str | None):
    if pool is None:
        monkeypatch.delenv("SHINRAI_OCR_ENGINE_POOL", raising=False)
    else:
        monkeypatch.setenv("SHINRAI_OCR_ENGINE_POOL", pool)
    if str(_OCR_SERVER_DIR) not in sys.path:
        sys.path.insert(0, str(_OCR_SERVER_DIR))
    spec = importlib.util.spec_from_file_location("ocr_server_pool_under_test", _OCR_SERVER_DIR / "server.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    mod._engines.clear()
    mod._engine_locks.clear()
    mod._replicas.clear()
    built: list[str] = []
    monkeypatch.setattr(mod, "_build_engine", lambda lang: built.append(lang) or f"{lang}#{len(built)}")
    mod._built = built  # type: ignore[attr-defined]
    return mod


def test_one_engine_is_the_default_and_is_exactly_what_it_was(monkeypatch):
    mod = _load_server(monkeypatch, None)
    assert mod.POOL_SIZE == 1
    first = mod._get_engine("japan")
    held = first[1].acquire()
    try:
        # Busy, and still the same engine: with no pool the caller waits, as it always did.
        assert mod._get_engine("japan")[0] is first[0]
        assert mod._replicas == {}
        assert mod._built == ["japan"]
    finally:
        if held:
            first[1].release()


def test_a_busy_engine_hands_the_next_caller_a_different_one(monkeypatch):
    mod = _load_server(monkeypatch, "4")
    first = mod._get_engine("japan")
    first[1].acquire()
    try:
        second = mod._get_engine("japan")
        assert second[0] != first[0], "a busy predictor must not be handed out again"
        assert second[1] is not first[1], "and a replica needs its own lock"
        second[1].acquire()
        try:
            third = mod._get_engine("japan")
            assert third[0] not in (first[0], second[0])
        finally:
            second[1].release()
        # The middle one is free again, so it is reused rather than a fourth being built.
        assert mod._get_engine("japan")[0] == second[0]
    finally:
        first[1].release()


def test_the_pool_never_grows_past_its_size(monkeypatch):
    mod = _load_server(monkeypatch, "3")
    held = []
    for _ in range(3):  # fill the pool: cached engine + 2 replicas, all busy
        slot = mod._get_engine("japan")
        slot[1].acquire()
        held.append(slot)
    try:
        assert len(mod._built) == 3, mod._built
        assert len({slot[0] for slot in held}) == 3, "three busy callers, three predictors"
        # A 4th caller with every slot busy is handed the cached engine and waits on its
        # lock — the old behaviour — rather than growing an unbounded fleet of
        # predictors. Only the identity is checked here: acquiring that lock is what the
        # 4th caller would BLOCK on, and a test that blocks forever is not a test.
        overflow = mod._get_engine("japan")
        assert overflow[0] == held[0][0]
        assert overflow[1].locked(), "and it is the busy one, so the caller queues"
        assert len(mod._built) == 3, "no predictor is built for the overflow caller"
    finally:
        for slot in held:
            if slot[1].locked():
                slot[1].release()


def test_two_threads_never_hold_the_same_predictor(monkeypatch):
    mod = _load_server(monkeypatch, "4")
    start = threading.Barrier(4)
    seen: list[tuple[str, int]] = []
    guard = threading.Lock()

    def worker():
        start.wait()
        engine, lock = mod._get_engine("japan")
        with lock:
            with guard:
                seen.append((engine, threading.get_ident()))
            threading.Event().wait(0.05)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    engines = [engine for engine, _ident in seen]
    assert len(seen) == 4
    # Every thread got a predictor, and no predictor served two threads at once.
    assert len(set(engines)) == len(engines), engines


def test_a_poisoned_language_drops_its_replicas_too(monkeypatch):
    mod = _load_server(monkeypatch, "3")
    first = mod._get_engine("japan")
    first[1].acquire()
    try:
        replica = mod._get_engine("japan")
        assert replica[0] != first[0]
    finally:
        first[1].release()
    assert mod._replicas["japan"]
    mod._evict_engine("japan")
    # The poisoned predictor may BE the replica; rebuilding only slot 0 would leave it
    # in the pool to be handed out again.
    assert mod._replicas.get("japan", []) == []
    assert "japan" not in mod._engines


@pytest.mark.parametrize("value", ["not-a-number", "0", "-2", "", "   "])
def test_a_broken_pool_setting_falls_back_to_one(monkeypatch, value):
    mod = _load_server(monkeypatch, value)
    assert mod.POOL_SIZE == 1
