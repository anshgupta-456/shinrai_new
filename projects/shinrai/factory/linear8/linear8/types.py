"""Linear-8 Stage 1–2 data contracts.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PageRaster:
    #: Spec §4.1 names this `page_id` ("page_001"). Provenance (§7.1) refers to
    #: pages by it, so it is stored, not derived at each use site.
    page_id: str
    #: Spec §4.1 `source_file`, per page -- a page must be traceable to its drawing
    #: without carrying the RasterResult alongside it.
    source_file: Path
    page_number: int
    image_path: Path
    width_px: int
    height_px: int
    dpi: float
    vector_segments: tuple[tuple[float, float, float, float], ...]
    rendered: bool
    #: What the SOURCE actually held, per axis, measured from the image object's
    #: MATRIX (not its bbox: on a /Rotate page the bbox is in a different frame).
    #: 0.0 when the page carries no embedded image -- a vector page has no "scan dpi".
    #: Spec D2: 71% of this corpus is 204 x 98 dpi, ITU-T G3 fax standard.
    native_dpi_x: float
    native_dpi_y: float
    #: native_dpi_x / native_dpi_y. > 1 means a circle was an ELLIPSE in the source.
    #: Spec D3: median 2.08 here. Rendering the page resamples to square pixels, but
    #: the vertical pixels were interpolated, so hole-radius error stays anisotropic.
    pixel_aspect_source: float
    #: The page's /Rotate, and whether the renderer put the page upright. Spec D4:
    #: only 39% of these pages arrive upright. Resolved once, here, never downstream.
    page_rotate: int
    upright_applied: bool
    #: How far the CONTENT is rotated, measured (0 when nothing measured it).
    #: `/Rotate` fixes a page that DECLARES its rotation; this is the page fed
    #: into the fax upside down with /Rotate 0, which geometry -- not being
    #: orientation-aware -- would otherwise read sideways.
    #:
    #: DEFAULTED, DELIBERATELY. `drawing_pipeline/tests` builds `PageRaster`
    #: directly, so adding these as REQUIRED fields broke that tree with nothing
    #: red on this side -- the second time a widened contract did that (the
    #: first was `parse_paddle`). A field this stage may not have measured is an
    #: absence, and absence has a value here rather than a missing argument.
    content_rotate: int = 0
    content_margin: float = 0.0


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
            f"  {page.page_id}  {page.width_px}x{page.height_px}px"
            f"  native={page.native_dpi_x:.0f}x{page.native_dpi_y:.0f}dpi"
            f"  aspect={page.pixel_aspect_source:.2f}"
            f"  rot={page.page_rotate}"
            f"  segs={len(page.vector_segments)}  {page.image_path.name}"
            for page in self.pages
        )
        return "\n".join(lines)


@dataclass(frozen=True)
class Read:
    engine: str
    page: int
    bbox_px: tuple[float, float, float, float]
    text: str
    confidence: float | None


@dataclass(frozen=True)
class DualReadResult:
    source: Path
    sha256: str
    pages: tuple[PageRaster, ...]
    paddle: tuple[Read, ...]
    uocr: tuple[Read, ...]
    engines_answered: tuple[str, ...]
    #: (engine, status) for BOTH engines, always. An empty column is not
    #: self-explaining: absent_by_config and errored both yield () and both
    #: drop out of engines_answered, and those are opposite facts on a run.
    engine_status: tuple[tuple[str, str], ...]
    page_errors: tuple[tuple[int, str, str], ...]
    #: (page, engine, reason) for every item the engine RETURNED and Stage 2
    #: could not store. A 200 OK whose schema drifted yields no page_error at
    #: all, so without this a blind run and a genuinely blank corpus print
    #: identically -- the L-018 instrument failure, in the stage that owns yield.
    items_dropped: tuple[tuple[int, str, str], ...]
    seconds: float
    #: PaddleOCR's LATIN engine, a third reader on the same server.
    #:
    #: The Japanese engine does not read Latin, it TRANSLITERATES it, at high
    #: confidence, so nothing downstream can tell a reading from a garbling.
    #: Measured on `013-260303-4586-HT` page 1, one image, three settings:
    #:
    #:     auto   59 items  'TEL048-2229830'    '1332-0011'
    #:     japan  59 items  'TEL048-2229830'    '1332-0011'
    #:     en     29 items  '048 - 222 - 9830'  'T3320011'
    #:
    #: `auto` does NOT rescue it -- it chooses per REQUEST from the page's CJK
    #: ratio, so a page of Japanese prose carrying Latin fields stays on the JA
    #: engine and those fields are destroyed. Its output above is byte-identical
    #: to `japan`, which is the proof the re-read never fired.
    #:
    #: LAST, AND DEFAULTED, ON PURPOSE. A defaulted field cannot precede a
    #: non-defaulted one, and appending keeps every existing construction of this
    #: dataclass valid -- the same mistake made earlier in this tree broke six
    #: tests by making new fields required in the middle.
    paddle_en: tuple[Read, ...] = ()

    def as_text(self) -> str:
        answered = ",".join(self.engines_answered) or "(none)"
        lines = [
            "STAGE 2 DUAL READ",
            "INPUT",
            f"  source={self.source}",
            f"  sha256={self.sha256}",
            f"  pages={len(self.pages)}",
        ]
        lines.extend(
            f"    page {page.page_number:02d}  {page.width_px}x{page.height_px}px  {page.image_path.name}"
            for page in self.pages
        )
        lines.extend(
            [
                "OUTPUT",
                f"  engines_answered={answered}",
                f"  engine_status={_status_text(self.engine_status)}",
                f"  page_errors={len(self.page_errors)}",
                f"  items_dropped={len(self.items_dropped)}",
                f"  seconds={self.seconds:.3f}",
                f"  paddle n={len(self.paddle)} chars={_chars(self.paddle)}",
            ]
        )
        lines.extend(_read_line(item) for item in self.paddle)
        lines.append(
            f"  paddle_en n={len(self.paddle_en)} chars={_chars(self.paddle_en)}"
        )
        lines.extend(_read_line(item) for item in self.paddle_en)
        lines.append(f"  uocr n={len(self.uocr)} chars={_chars(self.uocr)}")
        lines.extend(_read_line(item) for item in self.uocr)
        lines.extend(_error_line(item) for item in self.page_errors)
        lines.extend(_drop_line(item) for item in self.items_dropped)
        return "\n".join(lines)


def _status_text(status: tuple[tuple[str, str], ...]) -> str:
    return " ".join(f"{engine}={state}" for engine, state in status)


def _chars(reads: tuple[Read, ...]) -> int:
    return sum(len(item.text) for item in reads)


def _read_line(item: Read) -> str:
    box = ",".join(f"{n:g}" for n in item.bbox_px)
    conf = _CONF_FMT[item.confidence is not None](item.confidence)
    return f"    page {item.page:02d}  [{box}]  conf={conf}  {item.text}"


def _error_line(item: tuple[int, str, str]) -> str:
    page, engine, reason = item
    return f"    page {page:02d}  {engine}  {reason}"


def _drop_line(item: tuple[int, str, str]) -> str:
    page, engine, reason = item
    return f"    page {page:02d}  {engine}  DROPPED  {reason}"


def _conf_value(value: float | None) -> str:
    return f"{value:.2f}"


def _conf_blank(value: float | None) -> str:
    return "-"


_CONF_FMT = {True: _conf_value, False: _conf_blank}
