"""Tier 1: concept vocabulary · independent reasoner · comparator · coverage.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

ADR-0008. The properties under test are the ones that decide whether the numbers can
be trusted: the reasoner never emits geometry, an unevidenced claim can never be a
root cause, coverage ships with a precision companion, and the ownership map sends
each divergence to exactly one stage.
"""
from __future__ import annotations

import pytest

from factory_kernel.comparator import (
    Coverage,
    DivergenceKind,
    DivergenceSeverity,
    compare,
    divergence_table,
)
from factory_kernel.concepts import (
    CONCEPT_VOCAB,
    CONCEPT_VOCAB_VERSION,
    CONCEPTS,
    ExpectedUnderstanding,
    ConceptClaim,
    concepts_in_ir,
    concept_tokens_in_text,
    owner_of,
)
from factory_kernel.reasoner import DeterministicReasoner, read_drawing
from factory_kernel.trace import StageId

PLATE_OCR = "SPHC 3.2t  PLATE 120 x 80  4-φ7  C5"

PLATE_IR = {
    "units": "mm",
    "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 120.0, "height": 80.0}],
    "features": [
        {"id": "h1", "kind": "hole", "diameter": 7.0, "center": [20.0, 40.0]},
        {"id": "h2", "kind": "hole", "diameter": 7.0, "center": [100.0, 40.0]},
        {"id": "h3", "kind": "hole", "diameter": 7.0, "center": [20.0, 10.0]},
        {"id": "h4", "kind": "hole", "diameter": 7.0, "center": [100.0, 10.0]},
    ],
    "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
    "manufacturing": {"material": "SPHC"},
    "metadata": {"part_family": "plate"},
}


# ── the vocabulary ────────────────────────────────────────────────────────────

def test_vocabulary_is_closed_and_every_concept_has_exactly_one_owner():
    assert len(CONCEPTS) == len(CONCEPT_VOCAB)          # no duplicate keys
    for c in CONCEPT_VOCAB:
        assert owner_of(c.key) is c.owner
        assert c.label_en and c.label_ja                # bilingual by construction


def test_vocabulary_version_is_stamped_on_every_result():
    """Adding a concept changes every denominator — results must say which vocab
    produced them or a version bump reads as a regression (ADR-0006 lesson)."""
    result = compare(read_drawing(ocr_text=PLATE_OCR), PLATE_IR)
    assert result.vocab_version == CONCEPT_VOCAB_VERSION
    assert result.coverage.vocab_version == CONCEPT_VOCAB_VERSION


def test_ir_projection_is_lossy_by_design():
    """Comparison happens on semantics; coordinates must not survive projection."""
    got = concepts_in_ir(PLATE_IR)
    assert got["through_hole"] == 4
    assert got["extrude"] == 1
    assert "base_profile" in got
    assert all(isinstance(v, int) for v in got.values())     # counts, never positions


def test_a_carried_but_unrealised_feature_still_counts_as_detected():
    """ADR-0006 keeps a low-confidence chamfer as `proposed`. Detection is what the
    comparator measures — realisation is CAD Generation's concern."""
    ir = {**PLATE_IR, "features": [
        *PLATE_IR["features"],
        {"id": "c1", "kind": "feature", "feature_type": "chamfer", "status": "proposed"},
    ]}
    assert "chamfer" in concepts_in_ir(ir)


def test_blind_holes_are_distinguished_from_through_holes():
    ir = {**PLATE_IR, "features": [{"id": "h1", "kind": "hole", "diameter": 7.0,
                                    "center": [1, 1], "params": {"depth": 5.0}}]}
    got = concepts_in_ir(ir)
    assert got.get("blind_hole") == 1
    assert "through_hole" not in got


# ── the independent reasoner ──────────────────────────────────────────────────

def test_reasoner_never_emits_geometry():
    """The architectural invariant: it cannot express coordinates, so it cannot
    fabricate them, and cannot be promoted to a fallback generator."""
    expected = read_drawing(ocr_text=PLATE_OCR)
    dumped = expected.model_dump()
    assert "entities" not in dumped and "ops" not in dumped
    for claim in expected.claims:
        assert set(claim.model_dump()) <= {
            "key", "present", "count", "qualifier", "confidence", "basis", "evidence",
        }
    # a count is a cardinality; nothing resembling a coordinate pair exists
    assert all(c.count is None or isinstance(c.count, int) for c in expected.claims)


def test_reasoner_reads_the_drawing_not_the_pipeline():
    """It takes OCR text and page count — there is no parameter through which the
    pipeline's IR or reasoning could reach it."""
    import inspect

    params = set(inspect.signature(DeterministicReasoner.read).parameters)
    assert params == {"self", "ocr_text", "page_count", "cv"}


def test_reasoner_finds_named_concepts_with_evidence():
    expected = read_drawing(ocr_text=PLATE_OCR)
    assert "chamfer" in expected.keys()
    assert expected.claim("chamfer").evidenced
    assert expected.claim("chamfer").basis


def test_reasoner_counts_holes_from_a_callout():
    expected = read_drawing(ocr_text=PLATE_OCR)
    holes = expected.claim("through_hole")
    assert holes is not None and holes.count == 4


def test_reasoner_infers_family_and_process():
    expected = read_drawing(ocr_text=PLATE_OCR)
    assert expected.part_family == "plate"
    assert expected.manufacturing_process != "unknown"
    assert expected.intent_en


def test_reasoner_says_nothing_rather_than_guessing_on_empty_text():
    expected = read_drawing(ocr_text="")
    assert expected.keys() == set()
    assert expected.part_family == "unknown"


def test_every_reasoner_claim_states_its_basis():
    expected = read_drawing(ocr_text="SUS304 軸 φ30 キー溝 M8 面取り 4-φ7")
    assert expected.claims
    for c in expected.claims:
        assert c.basis.strip(), f"{c.key} claimed without a basis"


# ── the comparator ────────────────────────────────────────────────────────────

def test_missing_chamfer_is_attributed_to_feature_recognition():
    """The worked example, end to end through the real machinery."""
    ir = {**PLATE_IR}                       # IR has holes but no chamfer
    result = compare(read_drawing(ocr_text=PLATE_OCR), ir)
    miss = next(d for d in result.divergences if d.concept == "chamfer")
    assert miss.kind is DivergenceKind.MISSING
    assert miss.owner is StageId.FEATURE_RECOGNITION
    assert miss.evidenced
    assert result.earliest_owner() is StageId.FEATURE_RECOGNITION


def test_agreement_produces_no_actionable_divergence():
    ir = {**PLATE_IR, "features": [
        *PLATE_IR["features"],
        {"id": "c1", "kind": "feature", "feature_type": "chamfer"},
    ]}
    result = compare(read_drawing(ocr_text=PLATE_OCR), ir)
    assert not [d for d in result.divergences
                if d.concept == "chamfer" and d.kind is DivergenceKind.MISSING]


def test_count_mismatch_is_detected_and_owned():
    ir = {**PLATE_IR, "features": PLATE_IR["features"][:2]}      # 2 holes, drawing says 4
    result = compare(read_drawing(ocr_text=PLATE_OCR), ir)
    d = next(x for x in result.divergences if x.kind is DivergenceKind.COUNT_MISMATCH)
    assert (d.expected, d.actual) == (4, 2)
    assert d.owner is StageId.FEATURE_RECOGNITION


def test_an_unevidenced_claim_is_a_hypothesis_never_a_root_cause():
    """The guard against a reasoner sending someone to fix a correct stage."""
    expected = ExpectedUnderstanding(claims=[
        ConceptClaim(key="keyway", present=True, confidence=0.4,
                     basis="hunch", evidence=[]),          # no evidence
    ])
    result = compare(expected, PLATE_IR)
    d = next(x for x in result.divergences if x.concept == "keyway")
    assert d.severity is DivergenceSeverity.INFO
    assert not d.evidenced
    assert result.earliest_owner() is None
    assert result.diverged is False          # Level 2 must not be triggered


def test_structural_and_cosmetic_misses_differ_in_severity():
    ocr = "PLATE 100x50 t5 長穴 C3"          # slot = structural, chamfer = cosmetic
    result = compare(read_drawing(ocr_text=ocr), PLATE_IR)
    by = {d.concept: d for d in result.divergences}
    assert by["slot"].severity is DivergenceSeverity.ERROR
    assert by["chamfer"].severity is DivergenceSeverity.WARN


def test_extra_concepts_are_reported_but_never_localise_at_tier_1():
    """A deterministic reader cannot see an unlabelled feature, so "the pipeline has
    something I didn't" is the READER'S blind spot — visible, but it must never drive
    root cause. (It did during development: a missing `units` claim, owned by Drawing
    Understanding, out-ranked a genuinely missing chamfer.)"""
    ir = {**PLATE_IR, "features": [
        *PLATE_IR["features"], {"id": "k1", "kind": "feature", "feature_type": "keyway"},
    ]}
    result = compare(read_drawing(ocr_text=PLATE_OCR), ir)
    extra = next(d for d in result.divergences
                 if d.concept == "keyway" and d.kind is DivergenceKind.EXTRA)
    assert extra.severity is DivergenceSeverity.INFO
    assert result.earliest_owner() is StageId.FEATURE_RECOGNITION   # the chamfer, not the keyway


def test_extra_is_promoted_once_the_reader_has_real_recall():
    """Tier 2 can see unlabelled geometry, so an unsupported pipeline concept there
    is a possible fabrication and must be actionable."""
    exp = read_drawing(ocr_text=PLATE_OCR)
    vlm = exp.model_copy(update={"source": "vlm"})
    ir = {**PLATE_IR, "features": [
        *PLATE_IR["features"], {"id": "k1", "kind": "feature", "feature_type": "keyway"},
    ]}
    extra = next(d for d in compare(vlm, ir).divergences
                 if d.concept == "keyway" and d.kind is DivergenceKind.EXTRA)
    assert extra.severity is DivergenceSeverity.WARN


def test_earliest_owner_follows_execution_order():
    """part_family (Mechanical Understanding) outranks chamfer (Feature Recognition)."""
    ir = {k: v for k, v in PLATE_IR.items() if k != "metadata"}   # drops part_family
    result = compare(read_drawing(ocr_text=PLATE_OCR), ir)
    assert result.earliest_owner() is StageId.MECHANICAL_UNDERSTANDING


def test_divergences_are_sorted_by_owning_stage():
    result = compare(read_drawing(ocr_text=PLATE_OCR), {})
    owners = [d.owner for d in result.divergences]
    from factory_kernel.trace import stage_index
    assert owners == sorted(owners, key=stage_index)


# ── coverage ──────────────────────────────────────────────────────────────────

def test_coverage_is_recall_over_the_expected_set():
    result = compare(read_drawing(ocr_text=PLATE_OCR), PLATE_IR)
    cov = result.coverage
    assert "chamfer" in cov.missed_concepts
    assert "through_hole" in cov.captured_concepts
    assert 0.0 < cov.score < 1.0
    assert cov.summary().endswith("%")


def test_coverage_ships_with_a_precision_companion():
    """Recall alone is gameable: a pipeline that emits every feature type scores
    better on coverage than an honest one. `over_captured` is what exposes the
    difference — without it, the metric would reward spraying features."""
    honest = compare(read_drawing(ocr_text=PLATE_OCR), PLATE_IR).coverage
    greedy = compare(read_drawing(ocr_text=PLATE_OCR), {**PLATE_IR, "features": [
        *PLATE_IR["features"],
        *[{"id": f"f{i}", "kind": "feature", "feature_type": t}
          for i, t in enumerate(("chamfer", "fillet", "thread", "keyway", "slot", "pocket"))],
    ]}).coverage

    assert greedy.score > honest.score                  # over-claiming buys recall…
    assert len(greedy.over_captured) > len(honest.over_captured)   # …and this shows it
    assert {"fillet", "thread", "keyway"} <= set(greedy.over_captured)


def test_coverage_against_expected_and_golden_are_never_conflated():
    """One measures agreement, the other correctness. The result says which."""
    exp = read_drawing(ocr_text=PLATE_OCR)
    assert compare(exp, PLATE_IR).coverage.against == "expected"
    assert compare(exp, PLATE_IR, against="golden").coverage.against == "golden"


def test_coverage_is_undefined_rather_than_zero_when_nothing_is_expected():
    """A drawing the reasoner could not read scores None, not 0% — otherwise an
    unreadable scan drags the corpus average down as though it were a failure."""
    result = compare(read_drawing(ocr_text=""), PLATE_IR)
    assert result.coverage.score is None
    assert "undefined" in result.coverage.summary()


def test_divergence_table_is_flat_and_ui_ready():
    rows = divergence_table(compare(read_drawing(ocr_text=PLATE_OCR), PLATE_IR))
    assert rows and set(rows[0]) == {
        "concept", "kind", "severity", "owner", "expected", "actual",
        "evidenced", "statement_en",
    }


@pytest.mark.parametrize("ocr,concept_key", [
    ("4-M8 タップ", "thread"),
    ("P.C.D 80", "bolt_circle"),
    ("ザグリ深さ5", "counterbore"),
    ("キー溝 6x3", "keyway"),
    ("長穴 20x10", "slot"),
    ("C5 面取り", "chamfer"),
])
def test_token_vocabulary_covers_the_common_japanese_callouts(ocr, concept_key):
    assert concept_key in {k for k, _ in concept_tokens_in_text(ocr)}
