"""What a run noticed about itself has to reach the job record, on every exit.

MEASURED 2026-09-15, and it cost a whole corpus sweep. `parts_disagreement` and
`family_disagreement` were written into `source_pages` -- the obvious place, and the one
that reaches NOTHING on a single-page job: `ir.metadata["source_pages"]` is `None` for
**6 of the 9 corpus drawings**, surviving only on the multi-page path. So a sweep that ran
the triage correctly on all nine, and got `parts_drawn` back from every one of them,
recorded not a single disagreement -- and that reads as *"the two readers agree
everywhere"* when it means *"nobody wrote it down."*

A record that silently lands nowhere is worse than no record, because it answers the
question it was built to ask, wrongly.

Same failure and same fix as the page report itself, whose own comment records THREE
attempts before a ContextVar set in the body and read once in the wrapper worked. This is
the third instance of a record built correctly that reached nothing.
"""
from __future__ import annotations

import pytest

pytest.importorskip("factory_kernel")

import factory_pipeline as FP  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402


def _result(meta=None):
    out = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 80.0, "height": 50.0}],
        "features": [], "dimensions": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0, "op": "add"}],
        "metadata": dict(meta or {}),
    })
    assert out.ir is not None, out.errors
    return out


def _with(observed, fn):
    token = FP._OBSERVED.set(observed)
    try:
        return fn()
    finally:
        FP._OBSERVED.reset(token)


def test_an_observation_reaches_the_ir() -> None:
    note = {"text": "plate", "looked": "shaft", "mode": "off"}
    out = _with({"family_disagreement": note},
                lambda: FP._stamp_observations(_result()))
    assert out.ir.metadata["family_disagreement"] == note


def test_it_does_not_need_source_pages() -> None:
    """THE bug. `source_pages` is absent from `ir.metadata` on a single-page job, so a
    record that rides it is invisible on two thirds of the corpus."""
    out = _with({"parts_disagreement": {"ink": 2, "looked": 1}},
                lambda: FP._stamp_observations(_result()))
    assert "source_pages" not in out.ir.metadata
    assert out.ir.metadata["parts_disagreement"] == {"ink": 2, "looked": 1}


def test_several_observations_all_survive() -> None:
    out = _with({"family_disagreement": {"a": 1}, "parts_disagreement": {"b": 2}},
                lambda: FP._stamp_observations(_result()))
    assert out.ir.metadata["family_disagreement"] == {"a": 1}
    assert out.ir.metadata["parts_disagreement"] == {"b": 2}


def test_it_never_overwrites_what_the_ir_already_says() -> None:
    """The IR's own metadata is the geometry's record; an observation is a note beside
    it, not a correction to it."""
    out = _with({"family_disagreement": {"from": "observer"}},
                lambda: FP._stamp_observations(
                    _result({"family_disagreement": {"from": "the ir"}})))
    assert out.ir.metadata["family_disagreement"] == {"from": "the ir"}


def test_nothing_observed_changes_nothing() -> None:
    out = _with(None, lambda: FP._stamp_observations(_result()))
    assert "family_disagreement" not in out.ir.metadata


def test_a_result_with_no_ir_is_survived() -> None:
    """Always-emit: a record is never worth failing a job for."""
    from types import SimpleNamespace

    empty = SimpleNamespace(ir=None)
    assert _with({"x": 1}, lambda: FP._stamp_observations(empty)) is empty


def test_recording_is_additive_and_never_raises() -> None:
    token = FP._OBSERVED.set(None)
    try:
        FP._observe("one", 1)
        FP._observe("two", 2)
        assert FP._OBSERVED.get() == {"one": 1, "two": 2}
    finally:
        FP._OBSERVED.reset(token)


# ---------------------------------------------------------------- the wiring

def test_the_wrapper_stamps_and_resets() -> None:
    """A ContextVar set in the body and read in the wrapper -- and one job's notes must
    never be handed to the next."""
    import inspect

    wrapper = inspect.getsource(FP.run_factory_fugu_pipeline)
    assert "_stamp_observations(" in wrapper, "nothing ever stamps what was observed"
    assert "_OBSERVED.set(None)" in wrapper, "one job's notes could reach the next"


def test_the_disagreements_use_it_rather_than_source_pages() -> None:
    import inspect

    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert '_observe("family_disagreement"' in src
    assert '_observe("parts_disagreement"' in src
    assert 'source_pages["family_disagreement"]' not in src, (
        "still writing where a single-page job cannot see it"
    )
    assert 'source_pages["parts_disagreement"]' not in src
