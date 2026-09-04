"""The extraction lane accepts what v2 can build: paths, ordered add/cut ops, patterns.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The prompt's v2 example is not illustration — it is pushed through the real normaliser,
the real parser and both real emitters, so a construct the prompt teaches is a construct
the kernel builds.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import factory_pipeline as fp  # noqa: E402
import sketchir_grammar as g  # noqa: E402
from extract_sketch import _coerce_path, _normalize_vision_ir  # noqa: E402
from factory_kernel.emit_cadquery import emit_cadquery  # noqa: E402
from factory_kernel.emit_openscad import emit_openscad  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402

SKILL = VISION / "skills" / "cad_extraction.md"


def _v2_example() -> dict:
    _, _, tail = SKILL.read_text(encoding="utf-8").partition("## Mini-examples")
    blocks = [json.loads(b) for b in re.findall(r"```\n(\{.*?\})\n```", tail, flags=re.S)]
    ex = next(b for b in blocks if any(e.get("kind") == "path" for e in b["entities"]))
    return ex


def test_the_prompts_v2_example_normalises_parses_and_emits():
    doc = _normalize_vision_ir(json.loads(json.dumps(_v2_example())))
    kinds = [e["kind"] for e in doc["entities"]]
    assert kinds == ["path", "rect"], "the path survived the normaliser"
    assert [o["op"] for o in doc["ops"]] == ["add", "cut"]
    parsed = parse_sketch_ir(doc)
    assert parsed.ir is not None, parsed.errors
    scad = emit_openscad(parsed.ir)
    cq = emit_cadquery(parsed.ir)
    assert "difference" in scad or "cut" in scad.lower(), "the window is a cut"
    assert "def build()" in cq


def test_the_v2_example_conforms_to_the_grammar():
    schema = g.extraction_json_schema(dim_budget=12, feature_budget=20)
    assert g.violations(schema, _v2_example()) == []


def test_path_coercion_drops_what_it_cannot_build_and_keeps_the_rest():
    item = {"id": "p", "kind": "path", "start": [0, 0], "segments": [
        {"kind": "line", "to": [10, 0]},
        {"kind": "arc", "to": [12, 2], "radius": 2, "dir": "clockwise"},
        {"kind": "arc", "to": [14, 4]},            # no radius → dropped
        {"type": "line", "end": [0, 4]},           # aliases
        {"kind": "line"},                          # no endpoint → dropped
    ]}
    out = _coerce_path(item)
    assert out is not None
    assert [s["kind"] for s in out["segments"]] == ["line", "arc", "line"]
    assert out["segments"][1]["sweep"] == "cw"
    assert out["closed"] is True
    assert _coerce_path({"id": "empty", "kind": "path", "segments": []}) is None


def test_path_aliases_and_op_words_are_understood():
    doc = _normalize_vision_ir({
        "units": "mm", "view": "front",
        "entities": [{"id": "o", "kind": "outline", "start": [0, 0],
                      "segments": [{"kind": "line", "to": [10, 0]}, {"kind": "line", "to": [10, 10]}, {"kind": "line", "to": [0, 10]}]},
                     {"id": "pk", "kind": "rect", "corner": [2, 2], "width": 3, "height": 3}],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "o", "height": 5},
                {"kind": "extrude", "profile": "pk", "height": 2, "op": "subtract"}],
    })
    assert doc["entities"][0]["kind"] == "path"
    assert [o["op"] for o in doc["ops"]] == ["add", "cut"]
    assert parse_sketch_ir(doc).ir is not None


def test_a_document_opening_with_a_cut_is_still_refused_by_the_kernel():
    doc = _normalize_vision_ir({
        "units": "mm", "view": "front",
        "entities": [{"id": "pk", "kind": "rect", "corner": [0, 0], "width": 3, "height": 3}],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "pk", "height": 2, "op": "cut"}],
    })
    assert parse_sketch_ir(doc).ir is None


def test_expand_pattern_result_places_the_holes_before_the_cap():
    doc = {
        "units": "mm", "view": "front",
        "entities": [{"id": "disk", "kind": "circle", "center": [0, 0], "diameter": 200}],
        "dimensions": [], "clarify": [], "metadata": {},
        "features": [{"kind": "feature", "id": "bc1", "feature_type": "bolt_circle", "center": None,
                      "params": {"count": 6, "pcd": 150, "hole_dia": 9}, "confidence": 0.8}],
        "ops": [{"kind": "extrude", "profile": "disk", "height": 10}],
    }
    parsed = parse_sketch_ir(doc)
    assert parsed.ir is not None
    out = fp.expand_pattern_result(parsed)
    holes = [f for f in out.ir.features if getattr(f, "kind", "") == "hole"]
    assert len(holes) == 6
    # and a no-op keeps identity
    plain = parse_sketch_ir({**doc, "features": []})
    assert fp.expand_pattern_result(plain) is plain
