"""CADIMPROVEMENTPLAN20260828 §3.6 — one fallback policy, both extraction lanes.

The retry that rescues a failed VLM extract was spelled inline as

    if not factory_eud_enabled() and not vision_result.ok and allow_gemma_fallback:

so it existed only on the one-shot lane. EUD is the preferred lane, the one traffic is
moving to, and it was the lane WITHOUT the rescue — an asymmetry nobody chose, produced
by a condition that grew a clause.

These pin the policy itself: which lane extracted is not an input to it, and the two
kinds of "no" (policy forbids the retry / the genius is cold) stay distinguishable.
"""
from __future__ import annotations

import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from factory_pipeline import _EVAL_VLM_BACKENDS, vlm_fallback_decision


def _decide(backend: str, *, vision_ok: bool = False, genius_disabled: bool = False):
    return vlm_fallback_decision(
        backend=backend, vision_ok=vision_ok, genius_disabled=genius_disabled
    )


# ── the asymmetry the section is about ──────────────────────────────────────

def test_the_decision_does_not_take_a_lane() -> None:
    """The signature is the fix: a lane cannot be a reason to skip a retry."""
    import inspect

    params = set(inspect.signature(vlm_fallback_decision).parameters)
    assert params == {"backend", "vision_ok", "genius_disabled"}
    assert not any("eud" in p or "lane" in p for p in params)


def test_an_eval_backend_that_failed_is_retried() -> None:
    d = _decide("genie")
    assert d.retry is True
    assert d.reason == "retry_on_gemma"
    assert d.kind == "heuristic"


def test_a_successful_extract_is_never_retried() -> None:
    d = _decide("genie", vision_ok=True)
    assert d.retry is False
    assert d.reason == "vision_ok"
    assert d.message_en == "", "a success needs no note in the trace"


# ── the noes, each distinguishable from the others ──────────────────────────

def test_qwen_lane_never_reaches_the_genius() -> None:
    """The point of the factory-vlm lane is that the drawing stays on the small model."""
    for backend in ("qwen9b", "qwen35", "qwen3.5", "qwen-9b"):
        d = _decide(backend)
        assert d.retry is False, backend
        assert d.reason == "qwen_lane_no_genius"
        assert d.kind == "policy"
        assert d.message_en and d.message_ja


def test_qwen_message_names_the_env_flag_only_when_it_is_set() -> None:
    assert "FACTORY_VLM_NO_GENIUS_FALLBACK" in _decide("qwen9b", genius_disabled=True).message_en
    assert "FACTORY_VLM_NO_GENIUS_FALLBACK" not in _decide("qwen9b").message_en


def test_the_env_flag_blocks_an_otherwise_eligible_backend() -> None:
    d = _decide("genie", genius_disabled=True)
    assert d.retry is False
    assert d.reason == "genius_fallback_disabled"
    assert "FACTORY_VLM_NO_GENIUS_FALLBACK" in d.message_en


def test_a_production_backend_has_nothing_to_fall_back_from() -> None:
    d = _decide("gemma")
    assert d.retry is False
    assert d.reason == "backend_not_eligible"
    assert "nothing to fall back FROM" in d.message_en
    assert "retrying" not in d.message_en.lower()


def test_every_eval_backend_is_eligible() -> None:
    """The eligible set is the one the pipeline already declares — not a second copy."""
    for backend in _EVAL_VLM_BACKENDS:
        assert _decide(backend).retry is True, backend


def test_backend_matching_is_case_and_space_insensitive() -> None:
    assert _decide("  QWEN9B ").reason == "qwen_lane_no_genius"


def test_every_refusal_is_explained_in_both_languages() -> None:
    """A trace a Japanese operator cannot read is a trace that did not explain."""
    for backend in ("qwen9b", "genie", "gemma"):
        for disabled in (False, True):
            d = _decide(backend, genius_disabled=disabled)
            assert d.message_en and d.message_ja, (backend, disabled)
