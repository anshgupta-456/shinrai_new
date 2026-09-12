"""An IR that declares a review note is not an IR that failed.

`parse_sketch_ir` reports ok=False for ANY clarify. Pipeline A bounced every such IR
before verifying it -- never checked for parity, never allowed to skip the VLM.
MEASURED 2026-09-12 on 162-260701-940-BIN: an 80 x 150 plate with its two 長穴 located
by the sheet's own 25 | 100 | 25 chain, an IR that verifies at 1.0 with no issues, was
handed to a vision model that saw no features at all, and the part shipped as an
unbroken plate.

This is the THIRD instance of one trap; `repair_unbuildable_geometry` and
`try_verified_repair` in factory_pipeline record the first two, in the same words.
Whether a clarify should keep the VLM in play is the gate's question, and it now asks
it: a HARD code names something the sheet did not state and a model might see; a SOFT
one is a note.
"""
from __future__ import annotations

import ast
import inspect

import pipeline_a


def _source() -> str:
    return inspect.getsource(pipeline_a.run_pipeline_a)


def test_an_ir_with_a_note_is_not_bounced_before_review() -> None:
    src = _source()
    assert "if not parsed.ok or parsed.ir is None:" not in src, \
        "any clarify makes parsed.ok False; only a missing IR is a failed parse"
    assert "if parsed.ir is None:" in src


def test_the_skip_gate_asks_whether_the_clarify_is_hard() -> None:
    src = _source()
    gate = [ln for ln in src.splitlines() if "combined_conf >= MIN_CONF" in ln]
    assert gate, "the VLM-skip gate has moved; find it"
    assert "is_blocking" in gate[0], gate[0]


def test_the_gate_reads_the_ir_it_is_judging() -> None:
    """The codes must come from the IR at gate time -- after repair -- not from the
    dict that was parsed before review."""
    tree = ast.parse(_source())
    assigns = [n for n in ast.walk(tree) if isinstance(n, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == "_codes" for t in n.targets)]
    assert assigns, "_codes is the gate's view of the clarify list"
    text = ast.unparse(assigns[0].value)
    assert "parsed.ir.clarify" in text, text
