"""A document made of several parts still has to be checked before it is quoted.

MEASURED 2026-09-14 on 452-260702-100-KS-452. Every single-part exit from the pipeline
stamps `metadata.verify_report`; the multi-page join -- `return parse_sketch_ir(combined)`
-- stamped nothing. So the drawings that need checking MOST, the ones carrying four parts
at three gauges, were the ones that shipped with no report at all:

    verify_report present: False | score: None | errors: none

`errors: none` there does not mean "nothing wrong". It means nobody looked. Asked
directly, the same joined IR answers immediately and sensibly:

    feature_count_underfit: ~18 holes called out, 2 modelled   [error]
    dimension_mismatch: 3 dimensions do not match geometry     [warn]
    score 0.55

THE REPORT MUST BE THE ONE THAT JUDGED THE GEOMETRY. Each child page was verified inside
its own pipeline run, but `_repair_child_page` reforms it afterwards and
`normalize_holes_in_plate` moves the holes again after the join -- so every child report
is stale by the time the document exists, in both directions. The only honest thing to
judge is the joined IR, last, once it is final.

`_QUOTE_CRITICAL_CODES` already treats a missing report as `verify_report_missing`, so a
joined document was never mistaken for quote-ready. It was simply silent: the operator
got no score, no issue list, and no reason.
"""
from __future__ import annotations

import pytest

pytest.importorskip("factory_kernel")

import factory_pipeline as FP  # noqa: E402

#: Two plates side by side, as `combine_page_irs` lays them out: prefixed ids, the
#: second shifted clear of the first. Two holes against a document calling out ten.
#:
#: The two callouts are DIFFERENT on purpose. `_expected_feature_count` treats a callout
#: as a statement about the part rather than an occurrence in a string, so the same
#: `3-Ø13` on two pages is three holes, not six -- which is right, and makes a fixture
#: that repeats one callout unable to express a document-wide count at all.
JOINED = {
    "schema_version": 2,
    "units": "mm",
    "view": "front",
    "entities": [
        {"kind": "rect", "id": "p1_plate", "corner": [0.0, 0.0],
         "width": 272.0, "height": 145.0},
        {"kind": "rect", "id": "p1b_plate", "corner": [300.0, 0.0],
         "width": 308.0, "height": 308.0},
    ],
    "features": [
        {"kind": "hole", "id": "p1_h1", "center": [88.0, 46.0], "diameter": 6.0},
        {"kind": "hole", "id": "p1b_h1", "center": [462.0, 120.0], "diameter": 6.0},
    ],
    "dimensions": [],
    "ops": [
        {"kind": "extrude", "profile": "p1_plate", "height": 3.2, "op": "add"},
        {"kind": "extrude", "profile": "p1b_plate", "height": 3.2, "op": "add"},
    ],
    "metadata": {"ocr_text": "[page 1]\n4-Ø13\n[page 2]\n6-Ø9\n"},
}


def _joined(**over):
    out = {k: (list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v)
           for k, v in JOINED.items()}
    out.update(over)
    return out


def test_the_joined_document_carries_a_report() -> None:
    out = FP._verify_joined_document(_joined())
    report = (out.get("metadata") or {}).get("verify_report")
    assert isinstance(report, dict), "a joined document shipped unverified"
    assert "score" in report and "issues" in report, report


def test_the_report_is_about_the_joined_geometry() -> None:
    """Ten holes called out across the document, two modelled."""
    out = FP._verify_joined_document(_joined())
    codes = [i.get("code") for i in (out["metadata"]["verify_report"].get("issues") or [])]
    assert "feature_count_underfit" in codes, codes


def test_a_failing_report_reaches_the_operator_worklist() -> None:
    """Every other exit turns a hard issue into clarify; this one must too, or the
    report is written down where nobody reads it."""
    out = FP._verify_joined_document(_joined())
    codes = {c.get("code") for c in (out.get("clarify") or []) if isinstance(c, dict)}
    assert "feature_count_underfit" in codes, out.get("clarify")


def test_existing_clarify_is_kept() -> None:
    """`pages_modelled` is what tells the operator why there are four parts. Verifying
    the document must not displace it."""
    start = _joined(clarify=[{"code": "pages_modelled", "message_en": "x", "message_ja": "x"}])
    out = FP._verify_joined_document(start)
    codes = {c.get("code") for c in (out.get("clarify") or []) if isinstance(c, dict)}
    assert "pages_modelled" in codes, out.get("clarify")


def test_a_clean_document_is_not_given_invented_problems() -> None:
    # Clean means the holes the callouts state, of the sizes they state: four Ø13 and six
    # Ø9. (This used to be ten Ø13 on the first plate -- the right TOTAL, but six more
    # Ø13 than `4-Ø13` states, which `hole_count_exceeds_callout` now refuses, 2026-09-25.)
    clean = _joined(
        features=[*({"kind": "hole", "id": f"p1_h{i}", "center": [20.0 * (i + 1), 46.0],
                     "diameter": 13.0} for i in range(4)),
                  *({"kind": "hole", "id": f"p1b_h{i}", "center": [320.0 + 40.0 * i, 150.0],
                     "diameter": 9.0} for i in range(6))],
        metadata={"ocr_text": "[page 1]\n4-Ø13\n[page 2]\n6-Ø9\n"},
    )
    out = FP._verify_joined_document(clean)
    report = out["metadata"]["verify_report"]
    hard = [i for i in report.get("issues") or [] if i.get("severity") == "error"]
    assert not hard, hard
    assert not (out.get("clarify") or []), out.get("clarify")


def test_an_unparseable_join_is_not_a_crash() -> None:
    """Always-emit: a join the schema refuses still returns, it just carries no report."""
    broken = _joined(entities=[{"kind": "rect", "id": "p1_plate"}])
    out = FP._verify_joined_document(broken)
    assert isinstance(out, dict)
    assert (out.get("metadata") or {}).get("verify_report") is None


def test_the_document_is_judged_against_its_own_recorded_text() -> None:
    """The report cites what the record says. A document whose text names no holes
    cannot be faulted for missing them."""
    quiet = _joined(metadata={"ocr_text": "[page 1]\nSPHC t3.2\n"})
    out = FP._verify_joined_document(quiet)
    codes = [i.get("code") for i in (out["metadata"]["verify_report"].get("issues") or [])]
    assert "feature_count_underfit" not in codes, codes


def test_the_join_actually_calls_it() -> None:
    """The helper is only worth having if the multi-page branch uses it, AFTER the
    holes are laid out -- the report has to judge the geometry that ships."""
    import inspect

    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    assert "_verify_joined_document(combined)" in src, "the join never verifies"
    norm = src.find("normalize_holes_in_plate(")
    call = src.find("_verify_joined_document(combined)")
    assert norm != -1 and call > norm, (
        "the document must be judged after its holes are laid out, not before"
    )


def test_a_hole_count_can_actually_reach_its_repair() -> None:
    """REGISTERING AN OPERATOR IS NOT THE SAME AS BEING ABLE TO REACH IT.

    `repair_ir_from_verify` has carried hole operators all along, and
    `repair_unbuildable_geometry` returned before every one of them when the hole count
    was a part's only fault -- which is the ordinary shape of a plate that read correctly
    and lost its pattern. MEASURED 2026-09-14 on KS-452: the perimeter operator resolved
    all twelve holes when asked directly and the pipeline never asked it.

    Fifth recorded instance of this class of miss.
    """
    # The count itself must NOT open the gate -- that lets the midline-row repair
    # answer it and call four invented positions verified. The pattern is reached
    # instead by being offered on its own terms, above the gate.
    assert "feature_count_underfit" not in FP.REPAIRABLE_CODES, sorted(FP.REPAIRABLE_CODES)
    import inspect
    src = inspect.getsource(FP.repair_unbuildable_geometry)
    assert "_perimeter_holes_resolve(ir, ocr_text)" in src, "the operator is unreachable"


def test_the_arbiter_still_decides() -> None:
    """Widening the gate must not widen what is ACCEPTED: `repair_verifies_better` is
    still the only thing that says a repair earned its place."""
    import inspect

    src = inspect.getsource(FP.repair_unbuildable_geometry)
    assert "repair_verifies_better(report, fresh, parsed.clarify)" in src, src[-400:]


def test_a_stated_pattern_is_offered_without_a_complaint_first() -> None:
    """A STATED PATTERN IS NOT A VERIFY FAILURE.

    MEASURED 2026-09-14 on KS-452: the child page drawing the 308 plate never raises
    `feature_count_underfit`, because `_expected_feature_count` reads `n-φd` callouts and
    is deliberately blind to a count written in prose. So a page whose holes exist only in
    its description expects none, cannot underfit, and verifies clean with one hole --
    and a repair gated behind that complaint is never once asked. Three rebuilds went by
    with the operator resolving all twelve when called directly.

    Sixth instance of an operator that exists and cannot be reached from the route that
    needs it.
    """
    import inspect

    src = inspect.getsource(FP.repair_unbuildable_geometry)
    offer = src.find("_perimeter_holes_resolve(ir, ocr_text)")
    bail = src.find("if report.ok")
    assert offer != -1, "the stated pattern is never offered"
    assert bail != -1 and offer < bail, (
        "a clean report must not stop a pattern the sheet states from being placed"
    )


def test_the_arbiter_gates_the_offer_too() -> None:
    """Offering it unconditionally must not mean accepting it unconditionally."""
    import inspect

    src = inspect.getsource(FP.repair_unbuildable_geometry)
    head = src[:src.find("if report.ok:")]
    assert "repair_verifies_better(report, fresh, parsed.clarify)" in head, head[-500:]
