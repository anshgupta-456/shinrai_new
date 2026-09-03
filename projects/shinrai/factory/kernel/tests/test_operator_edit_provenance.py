"""A number a human typed must outrank every machine reading — on the write path, not
just in the rank table.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`_EVIDENCE_RANK["operator"]` is the top rank. That is a statement about the resolver,
and it is only true of the PRODUCT if the two HITL write paths actually stamp it. Before
this file they did not: an operator-added width arrived unstamped (rank 2, below a
machine `ocr_callout` at 5) and an operator-corrected `ocr_w` kept `extent_guess` (rank
1) — so the resolved width came back as the number the human had just overwritten. A
human correction beaten by a machine guess is the one outcome a review surface must
never produce, and these tests hold that.
"""
from __future__ import annotations

import copy

from factory_kernel.engineering_ir import (
    MODIFIED,
    VERIFIED,
    add_element,
    build_envelope,
    transition,
)
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.resolve import resolve


def _measured_job() -> dict:
    """complex_drawing_1 as the resolver saw it: a 991 x 911 plate held up by a guess
    and one printed callout, with the true 495 nowhere in machine evidence."""
    return {
        "units": "mm",
        "view": "front",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0, 0], "width": 991.0, "height": 911.0}
        ],
        "dimensions": [
            {"type": "linear", "id": "ocr_w", "value": 991.0, "target": "plate.w",
             "source": "extent_guess"},
            {"type": "linear", "id": "d2", "value": 660.0, "target": "plate.w",
             "source": "ocr_callout"},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6.0}],
    }


def _width_after(envelope: dict) -> float:
    parsed = parse_sketch_ir(copy.deepcopy(envelope["sketch_ir"]))
    assert parsed.ir is not None, parsed.errors
    return resolve(parsed.ir).rects[0].width


def test_an_operator_added_dimension_is_stamped_operator_and_wins() -> None:
    env = build_envelope(_measured_job())
    add_element(
        env, "dimensions",
        {"type": "linear", "value": 495.0, "target": "plate.w"},
        actor="op",
    )
    added = env["sketch_ir"]["dimensions"][-1]
    assert added["source"] == "operator"
    assert added["id"].startswith("user_")
    assert _width_after(env) == 495.0, "the human's number must beat the machine's"


def test_a_client_supplied_source_on_an_added_dimension_is_overwritten() -> None:
    """The payload does not get to assert its own provenance, for the same reason the
    model does not."""
    env = build_envelope(_measured_job())
    add_element(
        env, "dimensions",
        {"type": "linear", "value": 495.0, "target": "plate.w", "source": "extent_guess"},
        actor="op",
    )
    assert env["sketch_ir"]["dimensions"][-1]["source"] == "operator"


def test_modifying_a_machine_dimension_restamps_it_operator() -> None:
    """The measured defect, exactly: correct ocr_w from 991 to 495 and the plate must
    become 495, not stay 991."""
    env = build_envelope(_measured_job())
    key = next(k for k, e in env["elements"].items() if e["collection"] == "dimensions"
               and env["sketch_ir"]["dimensions"][0]["id"] == "ocr_w" and "ocr_w" in k)
    transition(env, key, MODIFIED, actor="op", value={"value": 495.0})
    item = env["sketch_ir"]["dimensions"][0]
    assert item["id"] == "ocr_w"
    assert item["value"] == 495.0
    assert item["source"] == "operator"
    assert _width_after(env) == 495.0


def test_verifying_without_a_value_does_not_promote_a_machine_reading() -> None:
    """Confirming an element is not the same as typing a number. A VERIFIED action
    carries no value and leaves the machine provenance where it was — the element's
    status records the confirmation."""
    env = build_envelope(_measured_job())
    key = next(k for k in env["elements"] if "ocr_w" in k)
    transition(env, key, VERIFIED, actor="op")
    assert env["sketch_ir"]["dimensions"][0]["source"] == "extent_guess"
    assert env["elements"][key]["status"] == VERIFIED


def test_modifying_a_non_dimension_element_does_not_grow_a_source_field() -> None:
    env = build_envelope(_measured_job())
    key = next(k for k, e in env["elements"].items() if e["collection"] == "entities")
    transition(env, key, MODIFIED, actor="op", value={"width": 495.0})
    assert "source" not in env["sketch_ir"]["entities"][0]


def test_a_modify_that_changes_nothing_does_not_promote_a_machine_reading() -> None:
    """A whole-row payload on a verify click is not an edit. Only a field that actually
    changed earns the operator stamp."""
    env = build_envelope(_measured_job())
    key = next(k for k in env["elements"] if "ocr_w" in k)
    transition(env, key, MODIFIED, actor="op", value={"value": 991.0, "target": "plate.w"})
    assert env["sketch_ir"]["dimensions"][0]["source"] == "extent_guess"


def test_whole_ir_patch_stamps_only_what_the_operator_changed() -> None:
    """The Review form submits the WHOLE IR. Dimensions it round-trips unchanged keep
    their machine provenance (restored from the stored job even if the client dropped
    the field); a new dimension or a changed value is the operator's."""
    from factory_kernel.engineering_ir import stamp_operator_dimension_edits

    stored = _measured_job()
    submitted = copy.deepcopy(stored)
    for d in submitted["dimensions"]:
        d.pop("source", None)                       # the FE does not know about it
    submitted["dimensions"][1]["value"] = 495.0     # d2: 660 -> 495, an edit
    submitted["dimensions"].append(                 # a brand-new one
        {"type": "linear", "id": "user_9", "value": 6.0, "target": "plate.t"}
    )
    out = stamp_operator_dimension_edits(submitted, stored)
    by_id = {d["id"]: d for d in out["dimensions"]}
    assert by_id["ocr_w"]["source"] == "extent_guess", "unchanged: machine provenance restored"
    assert by_id["d2"]["source"] == "operator", "value changed: the human's number"
    assert by_id["user_9"]["source"] == "operator", "new: the human's number"
    assert _width_after({"sketch_ir": out}) == 495.0


def test_whole_ir_patch_with_no_stored_ir_stamps_nothing() -> None:
    from factory_kernel.engineering_ir import stamp_operator_dimension_edits

    submitted = _measured_job()
    out = stamp_operator_dimension_edits(submitted, None)
    assert [d.get("source") for d in out["dimensions"]] == ["extent_guess", "ocr_callout"]
