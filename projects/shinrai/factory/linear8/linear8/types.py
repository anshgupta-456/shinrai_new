"""Linear-8 Stage 1 data contracts.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PageRaster:
    index: int
    path: Path
    width_px: int
    height_px: int
    dpi: float
    vector_segments: tuple[tuple[float, float, float, float], ...]
    rendered: bool


@dataclass(frozen=True)
class RasterResult:
    source: Path
    pages: tuple[PageRaster, ...]
    seconds: float
    sha256: str

    def as_text(self) -> str:
        lines = [
            f"source={self.source}",
            f"sha256={self.sha256}",
            f"seconds={self.seconds:.3f}",
            f"pages={len(self.pages)}",
        ]
        lines.extend(
            f"  page {page.index:02d}  {page.width_px}x{page.height_px}px"
            f"  segs={len(page.vector_segments)}  {page.path.name}"
            for page in self.pages
        )
        return "\n".join(lines)
