"""A worse reading does not replace a better one just because the model finished.

Every drawing reaches the vision model, including the ones Pipeline A had already
read correctly. The older guards do not cover that: `_pipeline_a_grounded` and
`_pipeline_a_outverifies` are reached only under `if not vision_result.ok`, and the
comment there says so — "this cannot fire while vision is working". The model that
broke 162-260701-940-BIN did not FAIL; it read badly.

MEASURED the moment the gate came out: `596-260702-3147-BIN` went from **1.0 /
quote_ready / 38 s** to **0.3**, one hole at Ø4 becoming three in a different layout with
`feature_count_underfit` + `outline_rebuilt`.

WHERE THE QUESTION IS ASKED took three attempts, and the first two are the point of this
file:

  1. in the branch that assembles a successful VLM read — `[GUARD]` never printed for
     596-BIN, which does not take that branch;
  2. in `finalize_verified`, whose own docstring says *"every route returns through
     here"* — a print at its first line did not fire once for that drawing either;
  3. in the public wrapper, where `_stamp_page_report` already lives for exactly this
     reason: it is the only place every exit passes through.

Eighth recorded instance of an operator that exists and cannot be reached.

A JOINED DOCUMENT IS NEVER SWAPPED, and that guard is not theoretical. The child pages of
a multi-part sheet call the INNER pipeline, so each publishes its own reading and the
contextvar ends the loop holding the LAST CHILD's. Comparing a four-part document against
one child's plate and preferring the plate would delete three parts to fix a score.
"""
from __future__ import annotations

import inspect
from types import SimpleNamespace

import pytest

pytest.importorskip("factory_kernel")

import factory_pipeline as FP  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402

TEXT = "80 x 150 plate t5"


def _parsed(features=(), meta=None, w=80.0, h=150.0):
    out = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": w, "height": h}],
        "features": list(features), "dimensions": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 5.0, "op": "add"}],
        "metadata": {"ocr_text": TEXT, **(meta or {})},
    })
    assert out.ir is not None, out.errors
    return out


#: A read the verifier refuses: the sheet calls out six holes, the model modelled one.
BAD_TEXT = "80 x 150 plate t5\n6-Ø9\n"


def _bad_shipped():
    return parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 80.0, "height": 150.0}],
        "features": [{"kind": "hole", "id": "h1", "center": [40.0, 75.0],
                      "diameter": 9.0}],
        "dimensions": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 5.0, "op": "add"}],
        "metadata": {"ocr_text": BAD_TEXT},
    })


def _good_a():
    holes = [{"kind": "hole", "id": f"h{i}", "center": [12.0 * (i + 1), 75.0],
              "diameter": 9.0} for i in range(6)]
    out = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 80.0, "height": 150.0}],
        "features": holes,
        # A FINISHED read carries the numbers it read; without them the verifier raises
        # `ocr_underfit` and Pipeline A loses on a fault of the fixture, not the rule.
        "dimensions": [
            {"type": "linear", "id": "w", "value": 80.0, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 150.0, "target": "plate.h"},
            {"type": "linear", "id": "t", "value": 5.0, "target": "plate.t"},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 5.0, "op": "add"}],
        "metadata": {"ocr_text": BAD_TEXT},
    })
    assert out.ir is not None, out.errors
    return out


def _with_pa(pa, fn):
    token = FP._PIPELINE_A.set(pa)
    try:
        return fn()
    finally:
        FP._PIPELINE_A.reset(token)


def _pa(validation):
    return SimpleNamespace(validation=validation)


def test_a_failing_shipped_read_loses_to_a_clean_one() -> None:
    """596-BIN exactly: the model finished, and what it finished does not verify."""
    shipped = _bad_shipped()
    out = _with_pa(_pa(_good_a()), lambda: FP._keep_the_better_read(shipped))
    assert out is not shipped, "the better reading was thrown away"
    holes = [f for f in out.ir.features if f.kind == "hole"]
    assert len(holes) == 6, holes
    assert out.ir.metadata.get("kept_pipeline_a_over_vision") is True


def test_a_clean_shipped_read_is_never_replaced() -> None:
    """The narrow rule: a read that verifies is finished, whatever the scores say."""
    shipped = _parsed()
    out = _with_pa(_pa(_good_a()), lambda: FP._keep_the_better_read(shipped))
    assert out is shipped


def test_pipeline_a_must_verify_to_win() -> None:
    bad_a = _parsed(features=[{"kind": "hole", "id": "h1", "center": [500.0, 500.0],
                               "diameter": 6.0}])          # off the plate
    shipped = _bad_shipped()
    out = _with_pa(_pa(bad_a), lambda: FP._keep_the_better_read(shipped))
    assert out is shipped


def test_a_joined_document_is_never_swapped() -> None:
    """THE dangerous case. Children call the inner pipeline, so the contextvar holds the
    LAST CHILD's read; preferring it would delete the other parts."""
    joined = _parsed(meta={"keep_all_bodies": True})
    out = _with_pa(_pa(_good_a()), lambda: FP._keep_the_better_read(joined))
    assert out is joined
    joined2 = _parsed(meta={"pages_modelled": [1, 1, 2]})
    assert _with_pa(_pa(_good_a()), lambda: FP._keep_the_better_read(joined2)) is joined2


def test_no_pipeline_a_read_changes_nothing() -> None:
    shipped = _bad_shipped()
    assert FP._keep_the_better_read(shipped) is shipped
    empty = parse_sketch_ir({"schema_version": 2, "units": "mm", "view": "front",
                             "entities": [], "features": [], "dimensions": [], "ops": []})
    assert _with_pa(_pa(empty), lambda: FP._keep_the_better_read(shipped)) is shipped


def test_it_is_asked_where_every_exit_passes() -> None:
    """Not in a branch, and not in `finalize_verified` -- 596-BIN reaches neither."""
    wrapper = inspect.getsource(FP.run_factory_fugu_pipeline)
    assert "_keep_the_better_read(" in wrapper, (
        "the only funnel every exit passes through does not ask the question"
    )
    assert "_keep_the_better_read(" not in inspect.getsource(FP.finalize_verified)


def test_pipeline_a_reaches_the_wrapper_without_being_threaded() -> None:
    body = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert body.count("_PIPELINE_A.set(pa)") >= 2, (
        "every place Pipeline A runs must publish its read"
    )
    assert "_PIPELINE_A.set(None)" in inspect.getsource(FP.run_factory_fugu_pipeline), (
        "one job's reading must never be handed to the next"
    )


def test_the_older_degraded_guards_are_untouched() -> None:
    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "_pipeline_a_grounded(pa)" in src
    assert "_pipeline_a_outverifies(" in src


# --- better is enough; clean was too high a bar (MEASURED 2026-09-15 on 7098-TN) -------
#
# Its doc lane had been looping, so the drawing ran on 187 characters, the VLM came back
# DEGRADED, the older guard kept Pipeline A's read and it shipped at 0.65. Restoring the
# text made the model healthy, and this guard became the only thing between the operator
# and its answer -- the trace records both reads against the SAME text, **A at 0.65 and
# the model at 0.0**, and the 0.0 one shipped, because A's carries `synthetic_dimension`
# and so is not `ok`. A's outline is a 6-point polygon that corroborates the CV
# silhouette; the model's is a 9-segment path that does not, with holes off the plate.


def _a_read_that_is_better_but_not_clean():
    """FOUR of the six holes the sheet calls out.

    Verified: `ok=False, score 0.65, feature_count_underfit` -- against the shipped read's
    `0.3, ocr_underfit + feature_count_underfit`. That is 7098-TN's exact shape (A at 0.65,
    the model at 0.0), and the whole point of the fixture: an A read that is plainly
    better and plainly not perfect. A six-hole version verifies CLEAN at 1.0 and would
    pass under the old rule too, proving nothing.
    """
    out = _good_a()
    ir = out.ir.model_dump()
    ir["features"] = [f for f in ir["features"] if f["kind"] == "hole"][:4]
    return parse_sketch_ir(ir)


def test_a_better_but_unclean_pipeline_a_read_still_wins() -> None:
    """THE fix. `ours.ok` alone let a 0.0 read beat a 0.65 one."""
    shipped = _bad_shipped()
    a = _a_read_that_is_better_but_not_clean()
    out = _with_pa(_pa(a), lambda: FP._keep_the_better_read(shipped))
    assert out is not shipped, "a read that verifies far better was still thrown away"


def test_a_worse_pipeline_a_read_still_loses() -> None:
    """The widening must not become 'swap whenever both are imperfect'."""
    bad_a = _parsed(features=[{"kind": "hole", "id": "h1", "center": [500.0, 500.0],
                               "diameter": 6.0}])          # off the plate
    shipped = _bad_shipped()
    assert _with_pa(_pa(bad_a), lambda: FP._keep_the_better_read(shipped)) is shipped


def test_a_clean_shipped_read_is_still_never_replaced() -> None:
    """Unchanged and load-bearing: `theirs.ok` short-circuits before any comparison."""
    shipped = _parsed()
    a = _a_read_that_is_better_but_not_clean()
    assert _with_pa(_pa(a), lambda: FP._keep_the_better_read(shipped)) is shipped


def test_the_comparison_uses_the_repos_own_rule() -> None:
    """Not a bespoke score test -- `repair_verifies_better` judges issues as well as
    score, and both reads are verified against the SAME text, which is why a score
    comparison is legitimate here and is not the cross-run trap of L-018."""
    import inspect

    src = inspect.getsource(FP._keep_the_better_read)
    assert "repair_verifies_better(theirs, ours" in src
    assert src.count("verify_sketch_ir(") == 2, "the two reads must face the same text"
