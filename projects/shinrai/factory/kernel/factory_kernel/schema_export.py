"""The SketchIR JSON Schema, GENERATED from ir.py.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

CADIMPROVEMENTPLAN20260828 §3.6 — schema drift. ``docs/sketchir-v1.schema.json`` was
hand-written, and the model it claimed to describe had moved on without it. The kernel
had already grown ``RadiusDimension``, the open ``SemanticDimension`` carrier, the
``SemanticFeature`` vocabulary, ``relationships`` and ``manufacturing``; the document
still described the 2024 shape.

That is worse than an out-of-date document, because the schema is the CONTRACT THE
VISION PROMPTS TEACH. A schema narrower than the kernel asks the model for less than
the kernel can carry — the drawing said "counterbore", the model was told the word did
not exist, and the reading was lost before any of the fail-closed machinery could see
it. Nothing in the pipeline was broken; the pipeline was simply never asked.

So the schema is no longer authored. It is derived from the Pydantic model that
actually validates, and a test fails if the checked-in file and ``ir.py`` disagree.
Regenerate with:

    python -m factory_kernel.schema_export

The output is pinned by the Pydantic version in ``kernel/pyproject.toml``: a bump can
legitimately change the rendering, and the right response is to regenerate and read
the diff — never to relax the gate.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from factory_kernel.ir import SketchIR

SCHEMA_ID = "https://shristyverse.com/schemas/factory/sketchir.json"
SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"

#: Where the generated document lives. ``docs/`` is the published surface; the file is
#: checked in (rather than built on demand) so a reviewer sees the contract change in
#: the diff of the commit that changed the model.
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "docs" / "sketchir.schema.json"


def sketch_ir_json_schema() -> dict[str, Any]:
    """The JSON Schema of the model ``parse_sketch_ir`` actually enforces."""
    schema = SketchIR.model_json_schema(mode="validation")
    return {
        "$schema": SCHEMA_DIALECT,
        "$id": SCHEMA_ID,
        "x-generated-from": "factory_kernel.ir.SketchIR",
        "x-generated-by": "python -m factory_kernel.schema_export",
        "x-do-not-edit": (
            "Generated from ir.py. Edit the Pydantic model and regenerate — a "
            "hand-edit here reintroduces the drift this file exists to close."
        ),
        **schema,
    }


def render() -> str:
    """The exact bytes of the checked-in document."""
    return json.dumps(sketch_ir_json_schema(), indent=2, ensure_ascii=False) + "\n"


def write(path: Path | None = None) -> Path:
    target = path or SCHEMA_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render(), encoding="utf-8")
    return target


if __name__ == "__main__":  # pragma: no cover — developer entry point
    print(f"wrote {write()}")
