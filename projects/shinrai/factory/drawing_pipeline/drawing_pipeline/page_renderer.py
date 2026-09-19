"""Spec §5 name for Stage 1 RENDER.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Thin wrap of `linear8.page_renderer` — no reimplementation.
"""

from linear8.page_renderer import RasterStage, raster

__all__ = ["RasterStage", "raster"]
