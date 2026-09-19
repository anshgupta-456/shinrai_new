"""§4.2 2c — the ladder's output must actually settle, and an absent rung is
not a disagreement.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`test_ocr_consensus.py` builds its own paired rows and `test_ocr_region_refiner.py`
checks the ladder's own shape, so both halves were green while the seam between
them was broken. These tests drive the REAL producer into the REAL consumer.
"""
from __future__ import annotations

from drawing_pipeline.ocr.consensus import settle
from drawing_pipeline.ocr.region_refiner import (
    ENGINES,
    TREATMENTS,
    UOCR_TREATMENTS,
    engines_for,
    run_ladder,
)

_RESTORED = tuple(
    name for name in TREATMENTS if "esrgan" in name or "swinir" in name
)


def _ladder_readings(text: str = "660") -> tuple[dict, ...]:
    """What `run_ladder` really emits: 48 rows of {treatment, engine, text}."""
    region = {"id": "r1", "final_bbox": (0, 0, 50, 20)}
    out = run_ladder(
        (region,),
        read_page=lambda t, e, img: ({"text": text, "bbox": (0, 0, 50, 20)},),
        read_sheet=lambda t, e, sheet: {0: text},
    )
    return out[0]["readings"]


def test_the_ladder_output_can_be_settled() -> None:
    """Both engines read the same string under every rung -> unanimous.

    Before the seam was closed this returned text='', consensus=False and 24
    dissents: `settle` read only the paired {paddle, uocr} shape, so the
    ladder's own rows collapsed to 24 keyed by treatment with every engine text
    empty. A region both engines agreed on completely could not be settled.
    """
    readings = _ladder_readings()
    assert len(readings) == sum(len(engines_for(t)) for t in TREATMENTS)
    assert sorted(readings[0]) == ["engine", "text", "treatment"]

    out = settle(readings)
    assert out["text"] == "660"
    assert out["consensus"] is True
    # Both PaddleOCR engines read EVERY rung (they answer in ~1 s), so two
    # readers speak on all 24 and the rung is settleable everywhere. UOCR adds a
    # third voice on its own 8. Nothing is `not_run` here because no rung was
    # left with fewer than two speakers.
    assert out["agreement_support"] == len(TREATMENTS)
    assert out["dissenting"] == (), "a rung one engine read is not a disagreement"
    assert out["not_run"] == ()
    assert out["agreement"] == 1.0
    assert out["paddle_support"] == len(TREATMENTS)
    assert out["paddle_en_support"] == len(TREATMENTS)
    assert out["uocr_support"] == len(UOCR_TREATMENTS)


def test_a_silent_reader_cannot_veto_an_agreement() -> None:
    """The Latin engine is CORRECTLY silent on Japanese text.

    Under a unanimity rule that silence would destroy an agreement the other two
    genuinely reached -- every Japanese region in the corpus unsettled for the
    sake of a reader with no opinion. Majority-of-speakers is what makes a third
    reader safe to add.
    """
    rows = tuple(
        {"treatment": name, "engine": engine, "text": text}
        for name in TREATMENTS
        for engine, text in (("paddle", "見積依頼"), ("paddle_en", ""), ("uocr", "見積依頼"))
    )
    out = settle(rows)
    assert out["consensus"] is True, "two readers agreed; the third said nothing"
    assert out["text"] == "見積依頼"
    assert out["paddle_en_support"] == 0
    assert out["dissenting"] == ()


def test_a_rung_that_never_ran_is_not_a_disagreement() -> None:
    """ESRGAN/SwinIR are undeployed here, so four rungs produce nothing.

    Recording those as dissent put four phantom disagreements on every region
    in the corpus and capped `agreement` at 20/24 = 0.833, so a unanimous
    reading could never report as unanimous. The spec makes dissent diagnostic;
    an absent rung must not be spelled like a real disagreement.
    """
    assert len(_RESTORED) == 4, _RESTORED
    ran = tuple(
        {"treatment": name, "paddle": "660", "uocr": "660"}
        for name in TREATMENTS
        if name not in _RESTORED
    )
    out = settle(ran)

    assert out["consensus"] is True
    assert out["agreement"] == 1.0, "every rung that spoke agreed"
    assert out["dissenting"] == (), "an absent rung is not a dissent"
    assert set(out["not_run"]) == set(_RESTORED)
    assert out["treatments_run"] == len(TREATMENTS) - 4
    assert out["treatments_available"] == len(TREATMENTS)
    assert len(out["readings"]) == len(ENGINES) * len(TREATMENTS), "every slot still reported"


def test_a_real_disagreement_is_still_a_dissent() -> None:
    """The absent-rung fix must not swallow the thing dissent is FOR."""
    rows = tuple(
        {"treatment": name, "paddle": "660", "uocr": "66O"}
        for name in TREATMENTS
    )
    out = settle(rows)
    assert out["consensus"] is False
    assert out["agreement_support"] == 0
    assert len(out["dissenting"]) == len(TREATMENTS)
    assert out["not_run"] == ()


def test_agreement_stays_in_range_when_a_rung_is_added() -> None:
    """The spec: adding a treatment is additive, "a row in the grid, not a
    branch". A hardcoded /24 made a 25th rung report agreement 1.04."""
    rows = tuple(
        {"treatment": name, "paddle": "660", "uocr": "660"} for name in TREATMENTS
    )
    out = settle(rows)
    assert 0.0 <= out["agreement"] <= 1.0
    assert out["agreement"] == 1.0
    assert out["treatments_available"] == len(TREATMENTS)


def test_a_reader_out_of_its_depth_cannot_veto_an_agreement() -> None:
    """The REAL behaviour, measured -- not the silence first assumed here.

    PaddleOCR-latin does not return nothing for Japanese text, it returns
    garbage: `HR` for 見積回答, `*` for 見積依頼. That is a vote, not a silence, so
    the majority rule has to survive an actively WRONG third reader and not just
    an absent one.
    """
    rows = tuple(
        {"treatment": name, "engine": engine, "text": text}
        for name in TREATMENTS
        for engine, text in (("paddle", "見積依頼"), ("paddle_en", "*"), ("uocr", "見積依頼"))
    )
    out = settle(rows)
    assert out["consensus"] is True, "two readers agreed; the third was wrong"
    assert out["text"] == "見積依頼"
    assert out["paddle_en_text"] == "*", "its reading is still recorded, not hidden"
    assert out["agreement_support"] == len(TREATMENTS)


def test_three_readers_that_all_disagree_settle_nothing() -> None:
    """Majority means two, not 'whoever is most confident'."""
    rows = tuple(
        {"treatment": name, "engine": engine, "text": text}
        for name in TREATMENTS
        for engine, text in (("paddle", "660"), ("paddle_en", "66O"), ("uocr", "6GO"))
    )
    out = settle(rows)
    assert out["consensus"] is False
    assert out["text"] == ""
    assert len(out["dissenting"]) == len(TREATMENTS)
