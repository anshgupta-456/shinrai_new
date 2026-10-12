"""CPU thread budget — no models needed.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

faster-whisper runs on CTranslate2, whose CPU default is 4 threads whatever the machine has. On a 16-thread laptop that
left three quarters of it idle while a 14-second clip took 63 s (4.4x slower than real time), and every minute of audio
costs minutes of waiting for the person who uploaded it. The transcriber now sizes its threads from the machine:
half the logical cores, never fewer than 4 (the laptop also runs Core, the Brain and the frontend), overridable with
SHINRAI_ASR_CPU_THREADS; on a GPU the library default stands.
"""
import pytest

from shinrai_asr import server


def test_half_the_cores_on_a_big_machine(monkeypatch):
    monkeypatch.setattr(server, "DEVICE", "cpu")
    monkeypatch.setattr(server.os, "cpu_count", lambda: 16)
    assert server._default_cpu_threads() == 8


def test_never_fewer_than_four(monkeypatch):
    monkeypatch.setattr(server, "DEVICE", "cpu")
    for cores in (1, 2, 4, 6):
        monkeypatch.setattr(server.os, "cpu_count", lambda c=cores: c)
        assert server._default_cpu_threads() == 4


def test_an_unknown_core_count_still_gets_a_budget(monkeypatch):
    monkeypatch.setattr(server, "DEVICE", "cpu")
    monkeypatch.setattr(server.os, "cpu_count", lambda: None)
    assert server._default_cpu_threads() >= 4


def test_a_gpu_keeps_the_library_default(monkeypatch):
    monkeypatch.setattr(server, "DEVICE", "cuda")
    monkeypatch.setattr(server.os, "cpu_count", lambda: 64)
    assert server._default_cpu_threads() == 0


def test_the_budget_reaches_the_model(monkeypatch, tmp_path):
    """The number is only worth anything if WhisperModel is actually given it."""
    seen = {}

    class FakeModel:
        def __init__(self, path, **kw):
            seen.update(kw)

    import sys, types

    fake = types.ModuleType("faster_whisper")
    fake.WhisperModel = FakeModel
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    (tmp_path / "m").mkdir()
    monkeypatch.setattr(server, "MODELS_DIR", str(tmp_path))
    monkeypatch.setattr(server, "CPU_THREADS", 8)
    monkeypatch.setattr(server, "_models", {})
    server._get_model("m")
    assert seen.get("cpu_threads") == 8


def test_health_reports_the_budget():
    import inspect

    assert "cpu_threads" in inspect.getsource(server)
    assert '"cpu_threads": CPU_THREADS' in inspect.getsource(server)
