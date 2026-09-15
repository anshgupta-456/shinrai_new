"""The extraction skill must forbid the failure that throws away good readings.

MEASURED 2026-09-15, in the live log, twice in one document:

    qwen9b returned 3 dimension(s) targeting nothing it declared —
      "$.dimensions[9].target: 'h1' names no entity or feature"
    qwen9b returned 3 dimension(s) targeting nothing it declared —
      "$.dimensions[3].target: 'ha1' names no entity or feature"

WHAT IT ACTUALLY COSTS, checked in the source rather than assumed (an earlier version of
this docstring claimed `dimension_target_missing` and it was wrong): `dangling_targets` is
a RE-SAMPLE PREDICATE in `extract_sketch_qwen9b.py`. An answer carrying one costs another
attempt, and when the attempts run out that answer is used anyway. The verifier's
`dimension_target_missing` is deliberately narrower — restricted to `<id>.w` / `<id>.h`,
because orphaned HOLE targets are ordinary and `feature_count_underfit` already reports
them — so a bare `h1` never reaches it. The cost is wasted samples, not a rejected read.

AND THE RULE IS NOT ENOUGH. MEASURED 2026-09-15 with this rule live in the running image:
`596-260702-3147-BIN` still returned a dimension targeting `plate.t`, `225-260702-100-KS`
five targeting `h1`, `tn7098` eight. Prompt-side instruction does not close this; the
deterministic answer is open (`docs/planning/known-issues.md` K-033). These tests pin the
rule's presence and self-consistency, which is all a skill test can pin.

`cad_extraction.md` described `dimensions[].target` and never said the id had to exist.
Worse, `ha1` is an id from the skill's OWN hole-array example: a 9B model reproduces the
dimension that points at it and drops the feature it points to. So the rule is stated in
OUTPUT DISCIPLINE, where the model attends, and the examples are labelled as owning their
ids rather than offering them as names to reuse.
"""
from __future__ import annotations

from pathlib import Path

SKILL = (
    Path(__file__).resolve().parents[1] / "skills" / "cad_extraction.md"
).read_text(encoding="utf-8")


def _flat(text: str) -> str:
    """Markdown wraps prose, so a phrase can straddle a newline. Compare on the words."""
    return " ".join(text.split())


def _output_discipline() -> str:
    start = SKILL.index("## OUTPUT DISCIPLINE")
    return SKILL[start:SKILL.index("\n## ", start + 10)]


def test_the_rule_exists_at_all() -> None:
    assert "EVERY `target` MUST NAME SOMETHING YOU DECLARED" in _flat(SKILL)


def test_it_is_in_the_output_discipline_block() -> None:
    """Not buried in the schema section. This is a rule about what may be EMITTED, and
    it belongs where the other hard output rules are."""
    assert "MUST NAME SOMETHING YOU DECLARED" in _flat(_output_discipline())


def test_it_says_what_to_do_instead() -> None:
    """A prohibition the model cannot act on is not a rule. Either model the shape or
    drop the dimension."""
    block = _output_discipline()
    assert "model it or drop the dimension" in _flat(block)


def test_it_names_the_consequence() -> None:
    assert "dimension_target_missing" in _flat(_output_discipline())


def test_the_schema_section_points_back_to_the_rule() -> None:
    """Where `target` is defined is where a reader looks it up."""
    idx = SKILL.index("`dimensions[].target` is the entity/feature id")
    nearby = _flat(SKILL[idx:idx + 500])
    assert "must exist in" in nearby
    assert "rule 5" in nearby


def test_the_examples_do_not_offer_their_ids_as_names() -> None:
    """`ha1` was copied out of the example into real readings with no feature behind
    it. The examples have to say they own their ids."""
    idx = SKILL.index("`dimensions[].target` is the entity/feature id")
    nearby = _flat(SKILL[idx:idx + 500])
    assert "ha1" in nearby and "not names you may reuse" in nearby


def test_the_examples_are_still_self_consistent() -> None:
    """The rule is only teachable if every example obeys it: each `target` in an
    example must name an id that example declares."""
    import json
    import re

    blocks = re.findall(r"```\n(\{.*?\})\n```", SKILL, re.DOTALL)
    assert blocks, "the mini-examples disappeared"
    checked = 0
    for raw in blocks:
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue          # a shape sketch, not a literal example
        ids = {str(e.get("id")) for e in obj.get("entities", []) if isinstance(e, dict)}
        ids |= {str(f.get("id")) for f in obj.get("features", []) if isinstance(f, dict)}
        for dim in obj.get("dimensions", []):
            target = str(dim.get("target") or "")
            base = target.split(".", 1)[0]
            assert base in ids, f"example dimension targets undeclared {target!r}: {ids}"
            checked += 1
    assert checked >= 5, f"only {checked} example dimensions checked"
