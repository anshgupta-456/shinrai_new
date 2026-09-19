"""§4.2 2b — comparison needs one spelling. No engineering meaning."""
from __future__ import annotations

from drawing_pipeline.ocr.normalize import STEPS, as_text, normalize


def test_phi_plus_minus_spellings_become_the_same_string() -> None:
    a = normalize("Φ12 ± 0.02")
    b = normalize("φ12±0.02")
    assert a["normalized_text"] == b["normalized_text"] == "φ12 ±0.02"
    assert a["original_text"] == "Φ12 ± 0.02"
    assert b["original_text"] == "φ12±0.02"


def test_nothing_is_translated() -> None:
    out = normalize("面取り")
    assert out["original_text"] == "面取り"
    assert out["normalized_text"] == "面取り"
    assert out["language"] == "ja"


def test_each_step_is_a_named_function() -> None:
    assert tuple(STEPS) == (
        "nfkc",
        "whitespace",
        "cjk_spacing",
        "phi",
        "times",
        "punctuation",
        "plus_minus",
    )
    for name, fn in STEPS.items():
        assert callable(fn), name
        assert fn.__name__ == f"_{name}"


def test_as_text_names_every_step_so_a_bad_rung_is_visible() -> None:
    dump = as_text(normalize("Φ12 ± 0.02"))
    assert dump.startswith("NORMALIZE")
    for name in STEPS:
        assert f"  {name}:" in dump
    assert "normalized: φ12 ±0.02" in dump


def test_times_and_diameter_glyphs_fold() -> None:
    assert normalize("4-Ø12x3")["normalized_text"] == "4-φ12×3"
    assert normalize("4-⌀12✕3")["normalized_text"] == "4-φ12×3"


def test_a_space_touching_cjk_is_an_ocr_artefact_not_content():
    """Japanese script has no inter-word space.

    Measured on a real page: both engines read the same address line and
    differed only by one space -- `株式会社かねよし御中` against
    `株式会社かねよし 御中` -- and that was recorded as a disagreement, so two
    engines that AGREED could not reach consensus.
    """
    for left, right in (
        ("株式会社かねよし御中", "株式会社かねよし 御中"),
        ("板厚3.2", "板厚 3.2"),
        ("φ5穴", "φ5 穴"),
        ("穴は13φ", "穴は 13φ"),
    ):
        assert normalize(left)["normalized_text"] == normalize(right)["normalized_text"], (
            left,
            right,
        )


def test_it_can_never_fold_two_different_numbers_together():
    """The one failure mode normalisation could introduce, and the reason the
    rule requires a CJK neighbour: a confident WRONG number is worse than a
    missed agreement."""
    for left, right in (("6 60", "660"), ("60", "6 0"), ("3.2", "32"), ("1 2", "12")):
        assert normalize(left)["normalized_text"] != normalize(right)["normalized_text"], (
            left,
            right,
        )


def test_latin_spacing_is_left_alone():
    """No CJK neighbour, no folding -- `SS t-6t` keeps its one space."""
    assert normalize("SS t-6t")["normalized_text"] == "SS t-6t"
    assert normalize("bero iron works")["normalized_text"] == "bero iron works"


def test_the_original_is_always_kept():
    """§26: all three forms preserved. The folding is for COMPARISON only, which
    is what makes it safe to fold aggressively."""
    record = normalize("株式会社かねよし 御中")
    assert record["original_text"] == "株式会社かねよし 御中"
    assert record["normalized_text"] == "株式会社かねよし御中"
    assert record["language"] == "ja"

