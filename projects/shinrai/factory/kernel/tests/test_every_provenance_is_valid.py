"""Every provenance a builder can emit must be one the IR model accepts.

`position_source` is a closed Literal, and a value outside it is not a degraded hole --
it is a validation error that rejects the WHOLE SketchIR, so the job ships no geometry
and the viewer is empty.

MEASURED 2026-09-11: `pitch_centred` and `callout_layout` were emitted by readers whose
own tests built dictionaries and checked the dictionaries. Both looked correct in
isolation. End to end, every drawing that stated a hole pitch produced `ir: null`.

So this file does not test a value. It walks the builders' SOURCE for the provenance
strings they can emit and asserts the model admits each one, which is the only version
of this check that keeps working when someone adds the next source.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

import pytest

from factory_kernel.ir import HoleFeature, parse_sketch_ir

_KERNEL = Path(__file__).resolve().parent.parent / "factory_kernel"

#: Files that assign `position_source` from a literal or a local variable.
_BUILDERS = ("ir_from_constraints.py", "cad_j_repair.py", "merge.py")

_ALLOWED = set(get_args(HoleFeature.model_fields["position_source"].annotation))


def _emitted_strings() -> set[str]:
    """Provenance literals the builders can put in the field.

    Collected from the assignments themselves plus the `(located, ..., name)` tuples
    the row-placement helpers return, since those names reach the field through a
    variable rather than as a literal at the assignment site.
    """
    found: set[str] = set()
    for name in _BUILDERS:
        src = (_KERNEL / name).read_text(encoding="utf-8")
        found |= set(re.findall(r'"position_source":\s*"([a-z_]+)"', src))
        found |= set(re.findall(r'"position_source":\s*"([a-z_]+)"\s+if', src))
        # `return positions, False, "pitch_centred"` / `placement = "margin_pitch_chain"`
        found |= set(re.findall(r'return [^\n]*,\s*"([a-z_]+)"\s*$', src, re.MULTILINE))
        found |= set(re.findall(r'placement\s*=\s*"([a-z_]+)"', src))
        found |= set(re.findall(r',\s*placement\s*=[^\n]*"([a-z_]+)"', src))
    return {f for f in found if f not in ("kind", "hole", "slot", "ocr", "proposed")}


def test_the_builders_emit_something_at_all() -> None:
    """A scraper that finds nothing would pass every other test in this file."""
    emitted = _emitted_strings()
    assert len(emitted) >= 4, emitted
    assert "midline_default" in emitted


@pytest.mark.parametrize("value", sorted(_emitted_strings()))
def test_the_model_accepts_it(value: str) -> None:
    assert value in _ALLOWED, (
        "%r is emitted by a builder but rejected by the IR model; a hole carrying it "
        "invalidates the entire SketchIR and the job ships no geometry" % value
    )


@pytest.mark.parametrize("value", sorted(_ALLOWED))
def test_a_whole_ir_survives_each_one(value: str) -> None:
    """The end-to-end consequence, not just the field."""
    ir = {
        "schema_version": 2,
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 38.0, "height": 80.0}],
        "dimensions": [],
        "features": [{"kind": "hole", "id": "h1", "center": [19.0, 7.5],
                      "diameter": 6.0, "position_source": value}],
        "ops": [],
    }
    result = parse_sketch_ir(ir)
    assert result.ir is not None, (value, result.errors)
    assert len(result.ir.features) == 1


def test_an_unknown_provenance_still_fails_loudly() -> None:
    """The set stays closed: this check is worth nothing if anything is accepted."""
    ir = {
        "schema_version": 2,
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 38.0, "height": 80.0}],
        "dimensions": [],
        "features": [{"kind": "hole", "id": "h1", "center": [19.0, 7.5],
                      "diameter": 6.0, "position_source": "wishful_thinking"}],
        "ops": [],
    }
    assert parse_sketch_ir(ir).ir is None
