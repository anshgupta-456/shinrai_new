"""Pipeline stages.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from .factory import FactoryStage
from .ocr import OcrStage
from .vision_eud import VisionEudStage

#: stage name → class. The runner builds a pipeline from the mode's stage list ∩
#: this map (unknown/not-yet-built names are skipped — forward compatible).
STAGE_REGISTRY = {
    "ocr": OcrStage,
    "vision_eud": VisionEudStage,
    "factory": FactoryStage,
}

#: which stages run in each mode. `full` = the Factory API does OCR→vision→SketchIR→
#: verify→CAD internally and returns a job, so it is one client stage here.
MODE_STAGES = {
    "offline_pred": ["vision_eud"],
    "vision_eud": ["ocr", "vision_eud"],
    "full": ["factory"],
}

__all__ = ["OcrStage", "VisionEudStage", "FactoryStage", "STAGE_REGISTRY", "MODE_STAGES"]
