"""Pipeline stages.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from .ocr import OcrStage
from .vision_eud import VisionEudStage

#: stage name → class. A pipeline is built from cfg.pipeline.stages ∩ this map;
#: sketchir/verify/cad land here in a later phase (unknown names are skipped).
STAGE_REGISTRY = {
    "ocr": OcrStage,
    "vision_eud": VisionEudStage,
}

__all__ = ["OcrStage", "VisionEudStage", "STAGE_REGISTRY"]
