"""Beam size of the FINAL transcript — no models needed.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A recording is transcribed with beam search (5): that is the verbatim record the minutes and the citations rest on. On a
CPU-only box it is also where the time goes, so it is an operator knob (SHINRAI_ASR_BEAM_SIZE; 1 = greedy). The default is
unchanged: speed bought with accuracy should be chosen against the operator's own audio.
"""
import inspect

from shinrai_asr import server


def test_the_default_is_the_beam_the_record_was_always_made_with():
    assert server.BEAM_SIZE == 5


def test_a_bad_value_falls_back_to_the_default(monkeypatch):
    for bad in ("fast", "0", "-3", ""):
        monkeypatch.setenv("SHINRAI_ASR_BEAM_SIZE", bad)
        assert server._env_int("SHINRAI_ASR_BEAM_SIZE", 5) == 5
    monkeypatch.setenv("SHINRAI_ASR_BEAM_SIZE", "1")
    assert server._env_int("SHINRAI_ASR_BEAM_SIZE", 5) == 1


def test_both_final_decodes_use_it_and_none_is_hardcoded():
    """The general-model pass and the Japanese re-run must follow the knob, or half the setting is a lie."""
    src = inspect.getsource(server)
    assert src.count("beam_size=BEAM_SIZE") == 2
    assert "beam_size=5" not in src


def test_live_captions_stay_greedy():
    assert server.WINDOW_BEAM == 1
    assert "beam_size=WINDOW_BEAM" in inspect.getsource(server)


def test_health_reports_it():
    assert '"beam_size": BEAM_SIZE' in inspect.getsource(server)
