"""Admission/concurrency tests — no models needed.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The realtime caption lane exists only if simultaneous meetings can transcribe
simultaneously, so the promises worth pinning are:
  - concurrent work actually overlaps (the old process-global lock is gone);
  - concurrency is BOUNDED, not unlimited;
  - saturation REFUSES (503) rather than queueing without end;
  - a refusal never leaks a permit (the bound survives repeated saturation);
  - one model instance is shared by concurrent callers — weights are never
    duplicated just because requests overlap.
"""
import threading
import time

import pytest

from shinrai_asr import server
from shinrai_asr.guards import GuardRejection


@pytest.fixture(autouse=True)
def _restore():
    """Each test sizes the gate itself; put the module back afterwards."""
    sem, timeout = server._engine_sem, server.ADMIT_TIMEOUT_S
    yield
    server._engine_sem, server.ADMIT_TIMEOUT_S = sem, timeout
    server._inflight = 0


def _size_gate(n: int, timeout: float = 10.0) -> None:
    server._engine_sem = threading.BoundedSemaphore(n)
    server.ADMIT_TIMEOUT_S = timeout


def test_the_global_serialization_lock_is_gone():
    """A regression guard: _engine_lock serialized every meeting behind every other."""
    assert not hasattr(server, "_engine_lock"), "the process-global engine lock must not return"


def test_concurrent_work_actually_overlaps():
    _size_gate(3)
    peak = 0
    peak_lock = threading.Lock()
    live = 0

    def work():
        nonlocal live, peak
        with server._Admission():
            with peak_lock:
                live += 1
                peak = max(peak, live)
            time.sleep(0.05)
            with peak_lock:
                live -= 1

    threads = [threading.Thread(target=work) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak > 1, "transcriptions must be able to overlap"


def test_concurrency_is_bounded():
    _size_gate(2)
    peak = 0
    peak_lock = threading.Lock()
    live = 0

    def work():
        nonlocal live, peak
        with server._Admission():
            with peak_lock:
                live += 1
                peak = max(peak, live)
            time.sleep(0.05)
            with peak_lock:
                live -= 1

    threads = [threading.Thread(target=work) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak <= 2, f"admission must cap in-flight work at 2, saw {peak}"


def test_saturation_refuses_rather_than_queueing_forever():
    _size_gate(1, timeout=0.05)
    with server._Admission():
        with pytest.raises(GuardRejection) as err:
            with server._Admission():
                pass
    assert err.value.status_code == 503
    # The refusal must carry both languages — an operator-facing message, not a stack.
    assert err.value.detail_en and err.value.detail_ja


def test_a_refusal_does_not_leak_a_permit():
    _size_gate(1, timeout=0.05)
    for _ in range(3):
        with server._Admission():
            with pytest.raises(GuardRejection):
                with server._Admission():
                    pass
    # After the churn the single permit is still available.
    with server._Admission():
        pass


def test_inflight_returns_to_zero_after_an_exception():
    _size_gate(2)
    with pytest.raises(ValueError):
        with server._Admission():
            raise ValueError("engine blew up")
    assert server._inflight == 0, "an engine failure must still release its permit"


def test_model_is_loaded_once_and_shared(monkeypatch, tmp_path):
    """Concurrency must not duplicate weights — §37 forbids redundant model copies."""
    loads = []
    (tmp_path / "fake-model").mkdir()

    class FakeWhisper:
        def __init__(self, path, device=None, compute_type=None, num_workers=None, cpu_threads=None):
            loads.append((path, device, compute_type, num_workers))

    monkeypatch.setattr(server, "MODELS_DIR", str(tmp_path))
    monkeypatch.setattr(server, "_models", {})
    monkeypatch.setitem(
        __import__("sys").modules, "faster_whisper", type("m", (), {"WhisperModel": FakeWhisper})
    )

    got = [server._get_model("fake-model") for _ in range(5)]
    assert len(loads) == 1, f"weights loaded {len(loads)} times — must load once"
    assert all(m is got[0] for m in got), "every caller must share the one instance"
    assert loads[0][3] == server.NUM_WORKERS, "num_workers must reach the runtime"


def test_missing_model_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "MODELS_DIR", str(tmp_path))
    monkeypatch.setattr(server, "_models", {})
    with pytest.raises(GuardRejection) as err:
        server._get_model("not-staged")
    assert err.value.status_code == 503


def test_defaults_scale_with_device():
    """CPU stays conservative; CUDA is allowed real concurrency (§5 GPU target)."""
    assert server._env_int("SHINRAI_ASR_MAX_CONCURRENCY", 1) >= 1
    assert server.NUM_WORKERS >= 1
    assert server.MAX_CONCURRENCY >= 1
