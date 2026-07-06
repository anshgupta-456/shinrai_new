"""Deprecated — use factory_pipeline.run_factory_fugu_pipeline.

Kept as a thin shim for eval scripts and tests migrating off the legacy hybrid loop.
"""
from __future__ import annotations

from factory_pipeline import run_factory_fugu_pipeline
from factory_ocr import fallback_clarify_stub, fallback_ir_from_ocr, harvest_plate_dims

extract_sketch_hybrid = run_factory_fugu_pipeline
extract_sketch_hybrid_verified = run_factory_fugu_pipeline

# Legacy test aliases
_fallback_clarify_stub = fallback_clarify_stub
_fallback_ir_from_ocr = fallback_ir_from_ocr
_harvest_plate_dims = harvest_plate_dims
