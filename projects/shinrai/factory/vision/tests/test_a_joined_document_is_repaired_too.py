"""A joined document is offered the repair every single-part job already gets.

Last session closed the hole where a multi-part join shipped with no `verify_report` at
all. It stamped the report and stopped there, which left the joined IR as the one geometry
in this pipeline that could be told exactly what was wrong with it and never offered an
operator that fixes it: `repair_unbuildable_geometry` is reached from the Mechanical Review
stage and from `finalize_verified`, and a join returns through neither.

MEASURED 2026-09-15, every code one the repair loop already answers:

  * `182-260302-NAM` shipped **0.0 and no solid** on `path_geometry_invalid` -- a single
    arc claiming R5 across a 40 mm chord -- while `arc_to_chord`, written for exactly that
    and correctly gated on exactly that code, sat unreached.
  * `452-260702-100-KS-452` shipped 0.0 carrying `dimension_mismatch`,
    `feature_count_underfit` and `bend_geometry`.

THE RULE A JOIN NEEDS AND A SINGLE PART DOES NOT: a repair may not cost a body. Every
operator was written for ONE part, so turned loose on four parts side by side the cheapest
way to answer a complaint about part three is to stop having part three -- and
`repair_verifies_better` would approve, because the score goes up.
"""
from __future__ import annotations

import pytest

pytest.importorskip("factory_kernel")

import factory_pipeline as FP  # noqa: E402

#: An arc of radius 5 cannot span a chord of 40 -- `182-260302-NAM` exactly.
IMPOSSIBLE_ARC = {
    "kind": "path", "id": "p1_outline", "closed": True, "start": [0.0, 0.0],
    "segments": [
        {"kind": "line", "to": [80.0, 0.0]},
        {"kind": "arc", "to": [80.0, 40.0], "radius": 5.0, "sweep": "ccw", "large": False},
        {"kind": "line", "to": [0.0, 40.0]},
        {"kind": "line", "to": [0.0, 0.0]},
    ],
}


def _joined(entities, meta=None):
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": list(entities),
        "features": [],
        "dimensions": [],
        "ops": [{"kind": "extrude", "profile": e["id"], "height": 3.0, "op": "add"}
                for e in entities],
        "metadata": {
            "keep_all_bodies": True,
            "pages_modelled": [1, 2],
            "ocr_text": "80 x 40 plate t3\n72 x 54 plate t3\n",
            **(meta or {}),
        },
    }


def _rect(i, w=72.0, h=54.0):
    return {"kind": "rect", "id": f"p{i}_plate", "corner": [0.0, 0.0],
            "width": w, "height": h}


def test_the_join_asks_for_the_repair_at_all() -> None:
    """The wiring. A report that is stamped and never acted on fixes nothing."""
    import inspect

    src = inspect.getsource(FP._verify_joined_document)
    assert "_repair_joined_document(" in src, (
        "the joined document is judged and never offered a repair"
    )


def test_an_impossible_arc_in_a_join_is_repaired() -> None:
    """`182-260302-NAM`: one unbuildable segment cost the whole document."""
    combined = _joined([IMPOSSIBLE_ARC, _rect(2)])
    out = FP._verify_joined_document(combined)
    kinds = []
    for ent in out["entities"]:
        if ent.get("kind") == "path":
            kinds = [s.get("kind") for s in ent.get("segments") or []]
    assert kinds, "the path disappeared"
    assert "arc" not in kinds, f"the impossible arc survived: {kinds}"


def test_the_repair_keeps_every_body() -> None:
    """THE central refusal. Four parts in, four parts out."""
    combined = _joined([IMPOSSIBLE_ARC, _rect(2), _rect(3, 50.0, 50.0)])
    out = FP._verify_joined_document(combined)
    assert len(out["entities"]) == 3, [e.get("id") for e in out["entities"]]


def test_a_repair_that_costs_a_body_is_refused(monkeypatch) -> None:
    """The guard itself, with a repair that really does delete a part."""
    import factory_kernel.ir as K

    def _delete_a_part(ir, report, *, ocr_text, cv_page=None, vision_degraded=False):
        stripped = ir.model_dump(mode="json")
        stripped["entities"] = stripped["entities"][:1]
        stripped["ops"] = stripped["ops"][:1]
        parsed = K.parse_sketch_ir(stripped)
        assert parsed.ir is not None
        return parsed.ir, report

    monkeypatch.setattr(FP, "repair_unbuildable_geometry", _delete_a_part)
    combined = _joined([IMPOSSIBLE_ARC, _rect(2)])
    assert FP._repair_joined_document(
        combined, K.parse_sketch_ir(combined).ir,
        FP.verify_sketch_ir(K.parse_sketch_ir(combined).ir, ocr_text=""),
        ocr_text="",
    ) is None


def test_the_documents_own_metadata_survives_the_repair() -> None:
    """`keep_all_bodies` and `pages_modelled` are the document's record of itself; the
    repair works on geometry and knows nothing about them."""
    combined = _joined([IMPOSSIBLE_ARC, _rect(2)])
    out = FP._verify_joined_document(combined)
    assert out["metadata"]["keep_all_bodies"] is True
    assert out["metadata"]["pages_modelled"] == [1, 2]


def test_a_clean_join_is_left_alone() -> None:
    """A document that was already right must not be rewritten."""
    combined = _joined([_rect(1, 80.0, 40.0), _rect(2)])
    before = [dict(e) for e in combined["entities"]]
    out = FP._verify_joined_document(combined)
    assert out["entities"] == before
    assert "joined_document_repaired" not in out.get("metadata", {})


def test_it_is_still_verified_and_the_report_is_the_repaired_one() -> None:
    """The report must judge what ships -- the whole point of verifying last."""
    combined = _joined([IMPOSSIBLE_ARC, _rect(2)])
    out = FP._verify_joined_document(combined)
    rep = out["metadata"].get("verify_report")
    assert rep is not None, "a joined document must always carry a report"
    codes = {i.get("code") for i in rep.get("issues", [])}
    assert "path_geometry_invalid" not in codes, rep


def test_an_unrepairable_join_still_ships() -> None:
    """Always-emit: nothing here may turn a bad document into no document."""
    combined = _joined([_rect(1, 80.0, 40.0), _rect(2)], meta={"ocr_text": "6-Ø9\n"})
    out = FP._verify_joined_document(combined)
    assert len(out["entities"]) == 2
