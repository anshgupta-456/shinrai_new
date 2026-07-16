"""product_bridge.py — call the PRODUCT's own extraction, never a reimplementation.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Why this exists: ``factory_eval_results.md`` reports facet numbers (65.8% image-only,
80.3% full-pipeline, 47.6% on the 72-corpus) produced by ``eval/eud_accuracy.py``, which
drives the product's OWN front-ends:

    --live            -> vision/extract_eud.py::extract_sketch_ir_via_eud   (image -> EUD -> SketchIR)
    --full-pipeline   -> vision/factory_pipeline.py::run_factory_fugu_pipeline  (OCR -> vision -> merge -> verify)

For v2's numbers to be *continuous* with that report (same model, same corpus, same
scoring math via metrics/_v1.py), v2 must call the SAME functions — not a prompt of its
own. This module is the thin bridge: it puts the factory tree on sys.path, points the
product's env at the selected model, and runs its extractor.

Heavy + WS/dev-env only (imports the factory vision + kernel packages). Every import is
lazy so the benchmark still installs and preflights on a bare laptop.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Any

#: benchmark/shinrai_bench/pipeline/product_bridge.py -> parents[3] == projects/shinrai/factory
FACTORY_ROOT = Path(__file__).resolve().parents[3]


class ProductUnavailable(RuntimeError):
    """The product's vision/kernel tree could not be imported (wrong tree, or the
    factory deps aren't installed in this env)."""


def _ensure_paths() -> None:
    for p in (FACTORY_ROOT / "kernel", FACTORY_ROOT / "vision"):
        if p.is_dir() and str(p) not in sys.path:
            sys.path.insert(0, str(p))


def set_model_env(*, url: str | None, backend: str | None, model_id: str | None) -> dict[str, str]:
    """Point the product's extractor at the selected model.

    The product reads FACTORY_GENIUS_URL / FACTORY_VISION_BACKEND / FACTORY_VISION_MODEL
    (exactly what factory_eval_results.md §8 exports), so selecting a model in v2 means
    setting them before the call — the same thing v1's factory_bench.py did."""
    applied: dict[str, str] = {}
    if url:
        os.environ["FACTORY_GENIUS_URL"] = url
        applied["FACTORY_GENIUS_URL"] = url
    if backend:
        os.environ["FACTORY_VISION_BACKEND"] = backend
        applied["FACTORY_VISION_BACKEND"] = backend
    if model_id:
        os.environ["FACTORY_VISION_MODEL"] = model_id
        applied["FACTORY_VISION_MODEL"] = model_id
    return applied


def _ir_dict(res: Any) -> dict[str, Any]:
    ir = getattr(res, "ir", None)
    return ir.model_dump() if ir is not None else {}


def extract_eud_ir(image: Path, *, ocr_markdown: str = "") -> dict[str, Any]:
    """image -> EUD -> SketchIR via the product's front-end.

    Identical to ``eud_accuracy.py --live`` (the report's image-only lane)."""
    _ensure_paths()
    try:
        from extract_eud import extract_sketch_ir_via_eud  # type: ignore[import-not-found]
    except Exception as exc:  # noqa: BLE001
        raise ProductUnavailable(f"cannot import vision/extract_eud: {exc}") from exc
    return _ir_dict(asyncio.run(extract_sketch_ir_via_eud(image, ocr_markdown=ocr_markdown)))


def run_full_pipeline_ir(image: Path, *, ingest_url: str,
                         tenant: str = "benchmark", product: str = "factory") -> dict[str, Any]:
    """The product's FULL pipeline in-process (OCR -> vision -> merge -> verify).

    Identical to ``eud_accuracy.py --full-pipeline <ingest_url>`` — the lane that produced
    the report's 80.3% (14 drawings) and 47.6% (72 drawings). Use this when the Factory
    HTTP API (:8420) is not running but the sidecars are."""
    _ensure_paths()
    try:
        from factory_pipeline import run_factory_fugu_pipeline  # type: ignore[import-not-found]
    except Exception as exc:  # noqa: BLE001
        raise ProductUnavailable(f"cannot import vision/factory_pipeline: {exc}") from exc
    return _ir_dict(asyncio.run(run_factory_fugu_pipeline(
        image, tenant_id=tenant, product=product, ingest_url=ingest_url)))
