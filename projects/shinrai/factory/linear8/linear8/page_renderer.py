"""Spec §5 name for Stage 1 RENDER.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The implementation is `linear8.render`. This module is the import wrap the spec
calls `page_renderer.py` — no second raster.
"""

from linear8.render import RasterStage, raster

__all__ = ["RasterStage", "raster"]
