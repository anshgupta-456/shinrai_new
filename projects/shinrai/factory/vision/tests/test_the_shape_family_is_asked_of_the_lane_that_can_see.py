"""What a part IS can be asked of the model. Where it is cannot.

`classify_part_family` decides plate / disk / shaft / bend / tray from **OCR strings**
and never looks at the drawing -- a judgement about shape, made without seeing the shape,
on text that arrives as `ł3.2` when the JA engine transliterates a gauge callout
(MEASURED against the live engine 2026-09-15).

It is load-bearing. Pipeline A branches on the family, so a shaft becomes a REVOLVE and a
plate an EXTRUDE: getting it wrong does not blur a number, it builds the wrong KIND of
solid. The repo already carries the scar -- *"Disk/flange before shaft: concentric φ
drawings used to become shafts or bends."*

WHY THIS QUESTION AND NOT THE OTHERS. A shaft LOOKS like a shaft; the model is the right
instrument for what something IS. It is the wrong instrument for WHERE something is -- on
this stack a model's own bbox scored **IoU≈0** against known positions (AGENTS.md), which
is why the ink lane owns coordinates and the TRUST law says the VLM never draws a bbox.
So: vision answers identity, deterministic code answers position and correctness.

OFF UNTIL MEASURED. The disagreement is recorded on every run; changing the family is
behind `FACTORY_FAMILY_FROM_VISION`, because even "fill in where the text says UNKNOWN"
turns a job that built nothing into one that builds a revolve.
"""
from __future__ import annotations

import pytest

pytest.importorskip("factory_kernel")

import factory_pipeline as FP  # noqa: E402
from engineering_parser.part_family import PartFamily  # noqa: E402
from page_triage import family_map  # noqa: E402


def _v(shape):
    return {1: {"kind": "drawing", "parts_drawn": 1, "has_dimensions": True,
                "shape": shape}}


# ---------------------------------------------------------------- the translation

def test_what_is_drawn_maps_to_what_the_pipeline_branches_on() -> None:
    assert family_map(_v("flat_plate")) == {1: "plate"}
    assert family_map(_v("shaft")) == {1: "shaft"}
    assert family_map(_v("bent_sheet")) == {1: "sheet_metal_bend"}
    assert family_map(_v("l_bracket")) == {1: "l_profile"}
    assert family_map(_v("box_or_tray")) == {1: "tray"}
    assert family_map(_v("disk")) == {1: "disk"}


def test_cannot_tell_maps_to_nothing_not_to_a_guess() -> None:
    assert family_map(_v("other")) == {1: None}
    assert family_map({1: None}) == {1: None}
    assert family_map({1: {"kind": "drawing"}}) == {1: None}


def test_the_model_answers_in_its_own_vocabulary() -> None:
    """The enum it is offered is about the PICTURE. Handing it our taxonomy invites it
    to reason about our words instead of about the drawing."""
    from page_triage import _SCHEMA

    shapes = set(_SCHEMA["properties"]["shape"]["enum"])
    assert "flat_plate" in shapes and "bent_sheet" in shapes
    # `disk` and `shaft` are simply the English for those shapes and are fine to share.
    # What must NOT leak are the pipeline's own terms of art: a model asked about
    # `l_profile` or `sheet_metal_bend` is reasoning about our vocabulary, not the page.
    internal = {"l_profile", "sheet_metal_bend", "multi_part_sheet", "hopper", "unknown"}
    assert not shapes & internal, (
        "the model is being asked in the pipeline's own taxonomy"
    )


# ---------------------------------------------------------------- off by default

def test_it_is_off_by_default(monkeypatch) -> None:
    monkeypatch.delenv("FACTORY_FAMILY_FROM_VISION", raising=False)
    assert FP.family_from_vision_mode() == "off"


def test_off_records_the_disagreement_and_changes_nothing(monkeypatch) -> None:
    monkeypatch.delenv("FACTORY_FAMILY_FROM_VISION", raising=False)
    fam, note = FP._family_with_vision(PartFamily.PLATE, "shaft")
    assert fam is PartFamily.PLATE
    assert note == {"text": "plate", "looked": "shaft", "mode": "off"}


def test_agreement_is_not_a_disagreement(monkeypatch) -> None:
    monkeypatch.delenv("FACTORY_FAMILY_FROM_VISION", raising=False)
    fam, note = FP._family_with_vision(PartFamily.PLATE, "plate")
    assert fam is PartFamily.PLATE and note is None


def test_no_opinion_changes_nothing(monkeypatch) -> None:
    """A failed look, `FACTORY_PAGE_TRIAGE=0`, or a model that said `other`."""
    for mode in ("0", "fill", "1"):
        monkeypatch.setenv("FACTORY_FAMILY_FROM_VISION", mode)
        fam, note = FP._family_with_vision(PartFamily.PLATE, None)
        assert fam is PartFamily.PLATE and note is None


# ---------------------------------------------------------------- fill

def test_fill_answers_only_where_the_text_could_not(monkeypatch) -> None:
    """`UNKNOWN` is reached when almost no dimensions parse -- the garbled-fax case."""
    monkeypatch.setenv("FACTORY_FAMILY_FROM_VISION", "fill")
    fam, note = FP._family_with_vision(PartFamily.UNKNOWN, "shaft")
    assert fam is PartFamily.SHAFT, note


def test_fill_never_contradicts_a_reading(monkeypatch) -> None:
    """THE point of `fill`: it supplies an answer, it does not overrule one."""
    monkeypatch.setenv("FACTORY_FAMILY_FROM_VISION", "fill")
    fam, note = FP._family_with_vision(PartFamily.PLATE, "shaft")
    assert fam is PartFamily.PLATE
    assert note["mode"] == "fill"


# ---------------------------------------------------------------- on

def test_on_lets_the_look_win(monkeypatch) -> None:
    monkeypatch.setenv("FACTORY_FAMILY_FROM_VISION", "1")
    fam, _ = FP._family_with_vision(PartFamily.PLATE, "shaft")
    assert fam is PartFamily.SHAFT


def test_a_family_we_do_not_know_never_breaks_the_job(monkeypatch) -> None:
    monkeypatch.setenv("FACTORY_FAMILY_FROM_VISION", "1")
    fam, note = FP._family_with_vision(PartFamily.PLATE, "sculpture")
    assert fam is PartFamily.PLATE, note


# ---------------------------------------------------------------- the wiring

def _src() -> str:
    import inspect

    return inspect.getsource(FP._run_factory_fugu_pipeline)


def test_the_pipeline_asks_and_records() -> None:
    src = _src()
    assert "family_map(_verdicts)" in src, "the answer is never read"
    assert "_family_with_vision(" in src, "the answer never reaches the classification"
    assert '_observe("family_disagreement"' in src, (
        "a disagreement is not written down, so no run can settle it"
    )
    # NOT `source_pages`: it is absent from `ir.metadata` on a single-page job, so that
    # spelling recorded nothing on 6 of the 9 corpus drawings (MEASURED 2026-09-15).
    assert 'source_pages["family_disagreement"]' not in src


def test_the_recording_does_not_depend_on_the_switch() -> None:
    """Measure first, act second -- the same discipline as the parts-drawn veto."""
    src = _src()
    lines = src.splitlines()
    at = next(i for i, ln in enumerate(lines)
              if '_observe("family_disagreement"' in ln)
    opener = max(i for i in range(at) if lines[i].strip().startswith("if "))
    assert "_family_note" in " ".join(lines[opener:opener + 2])
    assert "FAMILY_FROM_VISION" not in " ".join(lines[opener:opener + 2])
