"""sketchir_grammar — the schema is what the prompt teaches, bounded, in llama.cpp's subset.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sketchir_grammar as g  # noqa: E402

SKILL = VISION / "skills" / "cad_extraction.md"


def _prompt_examples() -> list[dict]:
    """The JSON documents the extraction prompt shows the model, verbatim."""
    text = SKILL.read_text(encoding="utf-8")
    # Only the blocks under "Mini-examples" are JSON; the schema block above them is
    # pseudo-notation (`"mm" | "in"`), deliberately.
    _, _, tail = text.partition("## Mini-examples")
    docs = []
    for block in re.findall(r"```\n(\{.*?\})\n```", tail, flags=re.S):
        docs.append(json.loads(block))
    assert len(docs) >= 2, "the prompt's mini-examples were not found — the regex or the skill moved"
    return docs


def _schema():
    return g.extraction_json_schema(dim_budget=12, feature_budget=20)


# ── the subset ──────────────────────────────────────────────────────────────


def test_schema_uses_only_the_llama_cpp_safe_subset():
    assert g.unsupported_keywords(_schema()) == []


def test_every_object_states_additional_properties():
    """llama.cpp defaults the omission to false; JSON Schema to true. Never leave it."""
    assert g.objects_missing_additional_properties(_schema()) == []


def test_the_prompts_own_examples_conform():
    """A grammar that forbids what the prompt shows would fight the model on every
    token. Both mini-examples in cad_extraction.md must validate unchanged."""
    schema = _schema()
    for i, doc in enumerate(_prompt_examples()):
        assert g.violations(schema, doc) == [], f"example {i}"


def test_property_order_matches_the_prompt_examples():
    """llama.cpp emits properties in DECLARED order. The examples' key order is the
    order the model has learned; the schema must declare the same order."""
    schema = _schema()
    for doc in _prompt_examples():
        declared = list(schema["properties"])
        seen = [k for k in doc if k in declared]
        assert seen == sorted(seen, key=declared.index), (seen, declared)
        for ent in doc.get("entities", []):
            decl = list(schema["properties"]["entities"]["items"]["properties"])
            keys = [k for k in ent if k in decl]
            assert keys == sorted(keys, key=decl.index), keys
        for feat in doc.get("features", []):
            decl = list(schema["properties"]["features"]["items"]["properties"])
            keys = [k for k in feat if k in decl]
            assert keys == sorted(keys, key=decl.index), keys


# ── the budgets ─────────────────────────────────────────────────────────────


def test_budgets_bound_the_arrays():
    schema = g.extraction_json_schema(dim_budget=7, feature_budget=9)
    assert schema["properties"]["dimensions"]["maxItems"] == 7
    assert schema["properties"]["features"]["maxItems"] == 9
    assert schema["properties"]["entities"]["maxItems"] == g.ENTITY_BUDGET


def test_zero_budget_means_unbounded_like_the_prompt():
    schema = g.extraction_json_schema(dim_budget=0, feature_budget=0)
    assert "maxItems" not in schema["properties"]["dimensions"]
    assert "maxItems" not in schema["properties"]["features"]


def test_the_measured_runaway_violates_the_grammar():
    """152 holes against a budget of 20: the shape the 2026-09-04 re-score produced. If
    the server had sampled under this grammar it could not have been emitted — so seeing
    it back IS the proof the grammar was not in force."""
    doc = {
        "units": "mm", "view": "front",
        "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 495, "height": 660}],
        "dimensions": [],
        "features": [
            {"kind": "hole", "id": f"h{i}", "center": [60, 20 * i], "diameter": 9} for i in range(152)
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6}],
    }
    bad = g.violations(_schema(), doc)
    assert bad and "maxItems 20" in bad[0], bad


# ── response_format and mode ────────────────────────────────────────────────


def test_response_format_shapes():
    schema = _schema()
    rf = g.response_format_for("json_schema", schema)
    assert rf["type"] == "json_schema"
    assert rf["json_schema"]["schema"] is schema
    assert rf["json_schema"]["name"] == g.SCHEMA_NAME
    assert g.response_format_for("json_object", None) == {"type": "json_object"}
    assert g.response_format_for("off", None) is None
    # json_schema without a schema cannot be sent as such — it degrades to the old ask
    assert g.response_format_for("json_schema", None) == {"type": "json_object"}


@pytest.mark.parametrize(
    "raw, mode",
    [
        (None, "json_schema"),
        ("json_schema", "json_schema"),
        ("1", "json_schema"),
        ("json_object", "json_object"),
        ("legacy", "json_object"),
        ("0", "off"),
        ("off", "off"),
    ],
)
def test_grammar_mode_env(monkeypatch, raw, mode):
    if raw is None:
        monkeypatch.delenv("FACTORY_VLM_JSON_SCHEMA", raising=False)
    else:
        monkeypatch.setenv("FACTORY_VLM_JSON_SCHEMA", raw)
    assert g.grammar_mode() == mode


@pytest.mark.parametrize(
    "status, text, expected",
    [
        (400, '{"error":{"message":"response_format type must be one of ..."}}', True),
        (400, "Failed to parse JSON schema into grammar", True),
        (422, '{"detail":[{"loc":["body","response_format"],"msg":"extra fields not permitted"}]}', True),
        (400, "the request exceeds the available context size", False),
        (400, "image too large", False),
        (500, "grammar", False),
        (200, "response_format", False),
    ],
)
def test_schema_rejection_detection(status, text, expected):
    assert g.is_schema_rejection(status, text) is expected


# ── the conformance checker ─────────────────────────────────────────────────


def test_violations_catch_each_class_of_departure():
    schema = _schema()
    base = {
        "units": "mm", "view": "front",
        "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 10, "height": 5}],
        "dimensions": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 1}],
    }
    assert g.violations(schema, base) == []
    assert any("unexpected property" in v for v in g.violations(schema, {**base, "notes": "x"}))
    assert any("not in enum" in v for v in g.violations(schema, {**base, "units": "cm"}))
    assert any("missing required" in v for v in g.violations(schema, {k: v for k, v in base.items() if k != "ops"}))
    assert any("expected number" in v for v in g.violations(
        schema, {**base, "entities": [{"id": "p", "kind": "rect", "width": "10"}]}
    ))
    assert any("maxItems" in v for v in g.violations(
        schema, {**base, "entities": [{"id": "p", "kind": "rect", "corner": [0, 0, 0]}]}
    ))


def test_violations_accept_null_where_the_schema_allows_it():
    schema = _schema()
    doc = {
        "units": "mm", "view": "front", "entities": [], "dimensions": [],
        "features": [{"kind": "feature", "id": "cf1", "feature_type": "chamfer", "center": None,
                      "params": {"distance": 5}}],
        "manufacturing": None,
        "ops": [],
    }
    assert g.violations(schema, doc) == []


def test_violations_are_bounded():
    schema = _schema()
    doc = {"units": "mm", "view": "front", "entities": [], "dimensions": [], "ops": [],
           **{f"extra{i}": i for i in range(50)}}
    assert len(g.violations(schema, doc, limit=5)) == 5


# ── referential integrity: what a JSON Schema cannot say ────────────────────


def test_dangling_targets_finds_dimensions_that_reference_nothing():
    """complex_drawing_1, 2026-09-05: nine linear dimensions targeting h1..h9 with NO
    features. `grammar=json_schema` and `schema_violations=[]` — the shape was right and
    the content referred to nothing, because "this id must exist elsewhere in the document"
    is a cross-field constraint no JSON Schema can express."""
    doc = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 495, "height": 660}],
        "features": [],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 495, "target": "plate.w"},
            {"type": "linear", "id": "d1", "value": 120, "target": "h1"},
            {"type": "linear", "id": "d2", "value": 180, "target": "h2"},
        ],
    }
    bad = g.dangling_targets(doc)
    assert len(bad) == 2, bad
    assert "'h1'" in bad[0] and "names no entity or feature" in bad[0]


def test_a_target_that_names_an_entity_or_feature_is_not_dangling():
    doc = {
        "entities": [{"kind": "rect", "id": "plate"}],
        "features": [{"kind": "hole", "id": "h1"}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 10, "target": "plate.w"},   # attribute
            {"type": "linear", "id": "a", "value": 10, "target": "plate"},     # bare entity
            {"type": "linear", "id": "b", "value": 10, "target": "h1"},        # a feature
        ],
    }
    assert g.dangling_targets(doc) == []


def test_dangling_targets_never_raises_on_odd_input():
    assert g.dangling_targets(None) == []
    assert g.dangling_targets({"dimensions": [None, 3, "x"]}) == []
    assert g.dangling_targets({"dimensions": [{"target": ""}]}) == []


def test_a_schema_conformant_document_can_still_be_dangling():
    """The two checks are independent by construction, and this is the case that proves it:
    zero schema violations, nine dangling references."""
    schema = g.extraction_json_schema(dim_budget=32, feature_budget=32)
    doc = {
        "units": "mm",
        "view": "front",
        "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 495, "height": 660}],
        "dimensions": [
            {"type": "linear", "id": f"d{i}", "value": 100 + i, "target": f"h{i}"}
            for i in range(1, 10)
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6, "op": "add"}],
    }
    assert g.violations(schema, doc) == []
    assert len(g.dangling_targets(doc)) == 9
