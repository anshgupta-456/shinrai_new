"""The pitch reconciliation must live in the ONE head both vision routes run.

MEASURED 2026-09-11 on KS-225. `reconcile_pitch_bound_as_coordinate` was first hooked
into the main route's Dimension Assignment stage and unit-tested green on exactly
KS-225's inputs -- and the job never reached it, because its vision result came back
`degraded` and that route returns early through a different block. A rule that only one
route sees is the divergence `apply_cv_and_bolt_repair`'s own docstring was written
about; that head is the one place both routes pass through.

These tests read the SOURCE so the placement itself is pinned: the head calls it, and
no route body calls it on its own (which would be the first step back to drift).
"""
from __future__ import annotations

import inspect
import re

import factory_pipeline as FP


def test_the_shared_head_reconciles_the_pitch() -> None:
    src = inspect.getsource(FP.apply_cv_and_bolt_repair)
    assert "reconcile_pitch_bound_as_coordinate(ir)" in src


def test_its_notes_reach_the_operator() -> None:
    src = inspect.getsource(FP.apply_cv_and_bolt_repair)
    assert "pitch_notes" in src and 'ir["clarify"] = clarify' in src


def test_no_route_calls_it_on_its_own() -> None:
    """One hook. The moment a second appears, one of them will be the one that runs."""
    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "reconcile_pitch_bound_as_coordinate" not in src


def test_both_routes_run_the_head() -> None:
    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert len(re.findall(r"apply_cv_and_bolt_repair\(", src)) >= 2
