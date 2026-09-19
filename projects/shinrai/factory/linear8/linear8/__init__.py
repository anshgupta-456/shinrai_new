"""Linear-8: eight total functions, Stage 1 then Stage 2.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""

from linear8.corpus import raster_corpus
from linear8.dual_ocr import DualReadStage, dual_read, dual_read_corpus
from linear8.preprocess import VARIANTS, Preprocessed, preprocess
from linear8.render import RasterStage, raster
from linear8.restore import restored_esrgan, restored_swinir
from linear8.types import DualReadResult, PageRaster, RasterResult, Read

__all__ = [
    "VARIANTS",
    "Preprocessed",
    "preprocess",
    "restored_esrgan",
    "restored_swinir",
    "DualReadResult",
    "DualReadStage",
    "PageRaster",
    "RasterResult",
    "RasterStage",
    "Read",
    "dual_read",
    "dual_read_corpus",
    "raster",
    "raster_corpus",
]
