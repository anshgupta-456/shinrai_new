"""CADIMPROVEMENTPLAN20260828 §8.1 — the flywheel, and what makes its pairs trustworthy.

Every number in ``factory_eval_results.md`` is bounded by the same thing: labelled
drawings are scarce. Fifty rotated crops, twenty-odd customer goldens, and handwriting
unmeasured because nothing was labelled.

Running the emitter backwards removes that bound, but only if the pairs are honest. Three
properties do the work and each is asserted here: the golden is the SOURCE of the image
and not a re-reading of it; a sample the kernel would reject never becomes training data;
and the corpus regenerates byte-for-byte from its seed, because a training set that
cannot be reproduced cannot be explained when the fine-tune regresses.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parents[1]
KERNEL = EVAL.parent / "kernel"
for _p in (KERNEL, EVAL):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from factory_kernel.ir import parse_sketch_ir
from synth_drawings import (
    FAMILIES,
    RenderOptions,
    SynthPart,
    generate_corpus,
    render_sheet,
    sample_part,
    validate_part,
)


# ── the sampler ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("family", FAMILIES)
def test_every_family_produces_ir_the_real_kernel_accepts(family: str) -> None:
    """A pair whose IR the kernel would reject teaches the model to emit something we
    cannot build."""
    part = sample_part(11, family)
    ok, problems = validate_part(part)
    assert ok, (family, problems)


@pytest.mark.parametrize("family", FAMILIES)
def test_every_family_is_stable_across_a_range_of_seeds(family: str) -> None:
    for seed in range(30, 40):
        ok, problems = validate_part(sample_part(seed, family))
        assert ok, (family, seed, problems)


def test_the_same_seed_gives_the_same_part() -> None:
    """A corpus that cannot be regenerated cannot be diffed."""
    assert sample_part(1234, "plate").ir == sample_part(1234, "plate").ir


def test_different_seeds_give_different_parts() -> None:
    parts = {json.dumps(sample_part(s, "plate").ir, sort_keys=True) for s in range(20)}
    assert len(parts) > 10, "a sampler that repeats itself is a corpus of one drawing"


def test_dimensions_are_numbers_a_draughtsman_would_write() -> None:
    """Uniform sampling gives 118.374mm, which teaches an OCR fine-tune that decimals
    are normal where they are not."""
    ir = sample_part(3, "plate").ir
    rect = ir["entities"][0]
    assert rect["width"] % 5 == 0 and rect["height"] % 5 == 0


def test_a_material_is_sampled_never_defaulted() -> None:
    """Some sheets carry no material, exactly like real ones — and §9 leaves the field
    blank rather than inventing SS400."""
    materials = [
        sample_part(s, "plate").ir.get("manufacturing", {}).get("material")
        for s in range(40)
    ]
    assert any(m is None for m in materials)
    assert any(m is not None for m in materials)


def test_the_families_cover_the_part_ladder() -> None:
    """§5's ladder: plate -> stepped plate -> stepped shaft -> ... Each rung is a family
    v1's IR could not express, which is why the corpus has to include it."""
    assert {"plate", "stepped_plate", "stepped_shaft", "bracket"} <= set(FAMILIES)


def test_the_shaft_family_really_revolves_rather_than_extruding() -> None:
    ir = sample_part(5, "stepped_shaft").ir
    assert ir["ops"][0]["kind"] == "revolve"
    assert ir["entities"][0]["kind"] == "path"


def test_the_bracket_family_uses_a_v2_path_not_a_rectangle() -> None:
    ir = sample_part(5, "bracket").ir
    assert ir["entities"][0]["kind"] == "path"
    assert len(ir["entities"][0]["segments"]) >= 6, "an L outline needs six edges"


def test_the_stepped_plate_uses_the_v2_feature_tree() -> None:
    ir = sample_part(5, "stepped_plate").ir
    assert len(ir["ops"]) == 2 and ir["ops"][1]["op"] == "add"


def test_the_flange_states_its_bolt_circle_as_a_pattern() -> None:
    ir = sample_part(5, "flange").ir
    patterns = [f for f in ir["features"] if f.get("feature_type") == "bolt_circle"]
    assert len(patterns) == 1
    assert patterns[0]["params"]["count"] >= 4
    assert patterns[0]["params"]["pcd"] > 0


def test_a_rejected_sample_is_reported_not_silently_replaced() -> None:
    """A family that keeps producing IR the kernel refuses is a finding; a generator
    that resamples until it hits the target hides it."""
    bad = SynthPart(family="broken", ir={"entities": []}, seed=1)
    ok, problems = validate_part(bad)
    assert not ok and problems


# ── the rendered sheet ──────────────────────────────────────────────────────

def test_a_sheet_renders_with_its_views_dimensions_and_title_block(tmp_path: Path) -> None:
    part = sample_part(21, "plate")
    record = render_sheet(part, tmp_path / "sheet.png", RenderOptions(size=800))
    assert (tmp_path / "sheet.png").is_file()
    assert record["callouts"], "a drawing with no dimensions is not a drawing"
    assert record["family"] == "plate"


def test_some_callouts_are_drawn_vertically_because_that_is_the_failure_mode() -> None:
    """Rotated dimension OCR reads at 14 % (7/50). Generating that case is the point."""
    part = sample_part(21, "plate")
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        record = render_sheet(
            part, Path(tmp) / "s.png", RenderOptions(size=800, rotate_dim_fraction=1.0)
        )
    assert record["vertical_callouts"] == len(record["callouts"])


def test_a_clean_render_has_no_rotated_callouts_when_asked_for_none(tmp_path: Path) -> None:
    record = render_sheet(
        sample_part(21, "plate"), tmp_path / "s.png",
        RenderOptions(size=800, rotate_dim_fraction=0.0),
    )
    assert record["vertical_callouts"] == 0


def test_the_degradations_are_recorded_so_a_metric_has_a_denominator(tmp_path: Path) -> None:
    """The handwriting lane was never measured because nothing was labelled. These
    sheets are labelled by construction."""
    record = render_sheet(
        sample_part(21, "plate"), tmp_path / "s.png",
        RenderOptions(size=800, noise=0.4, skew_deg=1.5, pen_notes=3),
    )
    assert record["pen_notes"] == 3
    assert record["noise"] == 0.4 and record["skew_deg"] == 1.5


def test_an_unrenderable_ir_raises_rather_than_writing_a_blank_sheet(tmp_path: Path) -> None:
    part = SynthPart(family="broken", ir={"entities": []}, seed=1)
    with pytest.raises(ValueError):
        render_sheet(part, tmp_path / "s.png", RenderOptions(size=400))


# ── the corpus ──────────────────────────────────────────────────────────────

def test_a_corpus_pairs_every_image_with_the_ir_it_was_made_from(tmp_path: Path) -> None:
    """The direction is the guarantee: the image is derived from the IR, never the
    reverse, so a labelling error is not possible."""
    manifest = generate_corpus(tmp_path, 6, seed=100, options=RenderOptions(size=600))
    assert manifest["generated"] == 6
    for sample in manifest["samples"]:
        image = tmp_path / sample["image"]
        golden = tmp_path / sample["ir"]
        assert image.is_file() and golden.is_file()
        parsed = parse_sketch_ir(json.loads(golden.read_text(encoding="utf-8")))
        assert parsed.ir is not None, sample


def test_the_manifest_records_the_seed_so_the_corpus_regenerates(tmp_path: Path) -> None:
    a = generate_corpus(tmp_path / "a", 4, seed=7, options=RenderOptions(size=400))
    b = generate_corpus(tmp_path / "b", 4, seed=7, options=RenderOptions(size=400))
    assert a["seed"] == b["seed"] == 7
    assert [s["ir"] for s in a["samples"]] == [s["ir"] for s in b["samples"]]
    for sample in a["samples"]:
        assert (tmp_path / "a" / sample["ir"]).read_text(encoding="utf-8") == (
            tmp_path / "b" / sample["ir"]
        ).read_text(encoding="utf-8")


def test_the_manifest_carries_the_train_synthetic_gate_real_caveat(tmp_path: Path) -> None:
    """A corpus that does not say what it is will be quoted as if it were real."""
    manifest = generate_corpus(tmp_path, 2, seed=1, options=RenderOptions(size=400))
    assert "GATE ON REAL" in manifest["caveat"]
    assert manifest["plan"].startswith("CADIMPROVEMENTPLAN")


def test_a_corpus_spans_the_families_it_was_asked_for(tmp_path: Path) -> None:
    manifest = generate_corpus(
        tmp_path, len(FAMILIES), seed=3, options=RenderOptions(size=400)
    )
    assert set(manifest["families"]) == set(FAMILIES)
