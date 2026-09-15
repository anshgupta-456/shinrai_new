"""A child part of a multi-part document gets its own trace instead of none.

`NullRecorder()` was the right first answer and the wrong long-term one. A child writes
the same `StageId`s as its parent into the same `{job}/trace/trace.json`, so handing it
the parent's recorder would have the last child overwrite the document's own trace.

The cost was that a multi-part job produced **no STAGE trace for any of its parts** --
and those are exactly the jobs that go wrong. Three separate holes in the multi-part
branch were each found by reading source, one at a time, because there was nothing
recorded to read:

  * a child page was never offered the repair a single-page job gets (2026-09-14);
  * a joined document was never verified (2026-09-14) -- `score: None` never meant
    "nothing wrong", it meant nobody looked;
  * a joined document was never repaired (2026-09-15) -- the ninth recorded instance of
    an operator that is registered and cannot be reached.

Raw model answers were never the problem: `recording()` is opened once in the public
wrapper, so a child's `extraction_record` blobs already landed under the parent. What was
missing is the reasoning BETWEEN them.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("factory_kernel")

import factory_pipeline as FP  # noqa: E402
from factory_kernel.trace_store import NullRecorder, TraceRecorder  # noqa: E402


def _parent(tmp_path: Path) -> TraceRecorder:
    return TraceRecorder(tmp_path, job_id="JOB1", tenant_id="t1", pipeline_sha="abc")


# ---------------------------------------------------------------- it records at all

def test_a_child_gets_a_real_recorder(tmp_path) -> None:
    child = FP._child_recorder(_parent(tmp_path), "page-01")
    assert not isinstance(child, NullRecorder)
    assert child.enabled is True


def test_it_does_not_write_where_the_parent_writes(tmp_path) -> None:
    """THE reason `NullRecorder` was there: the same `StageId`s into the same file means
    the last child overwrites the document's own trace."""
    parent = _parent(tmp_path)
    child = FP._child_recorder(parent, "page-01")
    assert Path(child.job_dir) != Path(parent.job_dir)
    assert Path(parent.job_dir) in Path(child.job_dir).parents


def test_two_parts_of_one_page_do_not_collide(tmp_path) -> None:
    """A page drawing two plates produces `page-01` and `page-01b` -- the same two ids
    the picker offers, so a trace can be read against the part list."""
    parent = _parent(tmp_path)
    a = FP._child_recorder(parent, "page-01")
    b = FP._child_recorder(parent, "page-01b")
    assert Path(a.job_dir) != Path(b.job_dir)


def test_the_child_trace_is_findable(tmp_path) -> None:
    """Named with the id the operator already sees in `GET /parts`."""
    child = FP._child_recorder(_parent(tmp_path), "page-02")
    assert child.job_dir.name == "page-02"
    assert child.job_dir.parent.name == "children"


def test_the_child_carries_the_parents_identity(tmp_path) -> None:
    parent = _parent(tmp_path)
    child = FP._child_recorder(parent, "page-01")
    assert child.trace.job_id == "JOB1#page-01"
    assert child.trace.tenant_id == "t1"
    assert child.trace.pipeline_sha == "abc"


# ---------------------------------------------------------------- and stays fail-soft

def test_tracing_off_stays_off(tmp_path) -> None:
    """`FACTORY_TRACE=0` is one kill switch, not two -- a child must not re-enable it."""
    assert isinstance(FP._child_recorder(NullRecorder(), "page-01"), NullRecorder)


def test_a_recorder_with_no_job_dir_gives_nothing(tmp_path) -> None:
    rec = TraceRecorder(None, job_id="x")
    assert isinstance(FP._child_recorder(rec, "page-01"), NullRecorder)


def test_an_unusable_directory_is_survived(tmp_path) -> None:
    """A trace is a record, never a gate: if the directory cannot be made, the part is
    still modelled."""
    blocker = tmp_path / "blocked"
    blocker.write_text("not a directory", encoding="utf-8")
    rec = TraceRecorder(blocker, job_id="x")
    assert isinstance(FP._child_recorder(rec, "page-01"), NullRecorder)


def test_rubbish_in_place_of_a_recorder_is_survived() -> None:
    assert isinstance(FP._child_recorder(None, "page-01"), NullRecorder)
    assert isinstance(FP._child_recorder(object(), "page-01"), NullRecorder)


# ---------------------------------------------------------------- the wiring

def test_the_child_loop_actually_uses_it() -> None:
    """Pinned at the source. This is the branch where three unreachable operators hid;
    a recorder that exists and is not passed would be the fourth thing to find later."""
    import inspect

    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "rec=_child_recorder(rec, _child_id)" in src, (
        "children still run with no stage trace"
    )
    assert "rec=NullRecorder()," not in src, "a child is still being silenced"


def test_the_child_id_matches_the_part_the_operator_sees() -> None:
    import inspect

    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "_child_id = page_part_id(index, _nth)" in src
