from pathlib import Path

from linear8 import raster

FIXTURES = Path(__file__).parent / "fixtures"


def test_raster_is_callable():
    assert callable(raster)


def test_unreadable_source_returns_empty_pages(tmp_path: Path):
    src = tmp_path / "missing.pdf"
    result = raster(src, tmp_path / "out")
    assert result.pages == ()
    assert result.source == src


def test_pdf_writes_page_png(tmp_path: Path):
    result = raster(FIXTURES / "one_page.pdf", tmp_path)
    assert len(result.pages) == 1
    page = result.pages[0]
    assert page.page_number == 1
    assert page.image_path.name == "page_01.png"
    assert page.image_path.is_file()
    assert page.dpi == 200.0
    assert page.width_px > 0 and page.height_px > 0
    assert page.rendered is True
    assert len(result.sha256) == 64


def test_image_is_a_one_page_set_with_empty_vectors(tmp_path: Path):
    result = raster(FIXTURES / "blank.png", tmp_path)
    assert len(result.pages) == 1
    assert result.pages[0].vector_segments == ()
    assert result.pages[0].image_path.name == "page_01.png"
    assert result.pages[0].image_path.is_file()


def test_vector_extraction_always_returns_a_tuple(tmp_path: Path):
    result = raster(FIXTURES / "one_page.pdf", tmp_path)
    assert isinstance(result.pages[0].vector_segments, tuple)


def test_the_renderer_is_named_page_renderer():
    """Spec §5: lifted into page_renderer.py, not a second implementation."""
    from linear8.page_renderer import raster as named
    from linear8.render import raster as impl

    assert named is impl


def test_vector_extraction_always_returns_a_tuple(tmp_path: Path):
    result = raster(FIXTURES / "one_page.pdf", tmp_path)
    assert isinstance(result.pages[0].vector_segments, tuple)


def _upside_down_page(tmp_path):
    """A page with its content unmistakably in the BOTTOM-right, i.e. a sheet
    that was fed into the fax the wrong way up."""
    import cv2
    import numpy as np

    page = np.full((160, 120, 3), 255, dtype=np.uint8)
    page[130:155, 80:115] = 0
    path = tmp_path / "upside.png"
    path.write_bytes(cv2.imencode(".png", page)[1].tobytes())
    return path


def _reader_that_reads_upright_best():
    """A stub engine that reads well only when the mark is TOP-LEFT."""
    import cv2
    import numpy as np

    def read(png: bytes):
        image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
        half_h, half_w = image.shape[0] // 2, image.shape[1] // 2
        top_left = int((image[:half_h, :half_w] < 128).sum())
        return (("x" * top_left, 1.0),)

    return read


def test_stage_1_holds_no_engine_by_default(tmp_path):
    """No reader injected -> nothing measured, nothing turned, no cost.

    Stage 1 must stay runnable with no plane at all; the content-orientation
    measurement is what closes the gap when an engine IS available.
    """
    from linear8 import raster

    page = raster(_upside_down_page(tmp_path), tmp_path / "out").pages[0]
    assert page.content_rotate == 0
    assert page.content_margin == 0.0
    assert page.upright_applied is False


def test_a_page_scanned_upside_down_is_straightened(tmp_path):
    """The gap `/Rotate` cannot close: `/Rotate` is 0 and the CONTENT is turned.

    Geometry is not orientation-aware -- `dimension_binding`'s band above/below
    the outline and §6.9's "a top view shares X" are both wrong on a turned
    sheet -- so this has to be settled before geometry, not after.
    """
    import cv2
    import numpy as np

    from linear8 import raster

    result = raster(
        _upside_down_page(tmp_path),
        tmp_path / "out",
        orient=_reader_that_reads_upright_best(),
        apply_orientation=True,
    )
    page = result.pages[0]
    assert page.content_rotate == 180
    assert page.content_margin > 0.0
    assert page.upright_applied is True

    written = cv2.imdecode(
        np.fromfile(str(page.image_path), dtype=np.uint8), cv2.IMREAD_GRAYSCALE
    )
    half_h, half_w = written.shape[0] // 2, written.shape[1] // 2
    top_left = int((written[:half_h, :half_w] < 128).sum())
    bottom_right = int((written[half_h:, half_w:] < 128).sum())
    assert top_left > bottom_right, "the SAVED png is the upright one"


def test_no_reader_means_no_measurement_is_even_attempted(monkeypatch, tmp_path):
    """"Costs nothing" has to be pinned as *not called*, not as *same answer*.

    A reader invoked with None fails inside `_score`, is caught, and yields the
    identical 0-degree result -- so asserting on the output alone cannot tell
    "skipped" from "attempted and failed", and a mutation swapping the map to
    always-measure survived exactly that way.
    """
    import linear8.orientation as orientation

    def must_not_run(*args, **kwargs):
        raise AssertionError("Stage 1 measured orientation with no reader")

    monkeypatch.setattr(orientation, "content_rotation", must_not_run)
    from linear8 import raster

    page = raster(_upside_down_page(tmp_path), tmp_path / "out").pages[0]
    assert page.content_rotate == 0


def test_a_pdf_page_records_its_content_orientation(tmp_path):
    """The PDF path builds its own PageRaster, and a mutation blanking the two
    fields there survived because every orientation test used a PNG source."""
    from linear8 import raster

    calls = []

    def read(png: bytes):
        calls.append(len(png))
        # first frame offered is the rendered one; make the THIRD (180) win
        return (("x" * (40 * (len(calls) == 3)), 1.0),)

    result = raster(
        FIXTURES / "one_page.pdf", tmp_path / "out", orient=read, apply_orientation=True
    )
    page = result.pages[0]
    assert len(calls) == 4, "every frame is offered, always"
    assert page.content_rotate == 180
    assert page.content_margin > 0.0
    assert page.upright_applied is True


def test_page_raster_is_constructible_without_the_orientation_fields():
    """`drawing_pipeline/tests` builds PageRaster directly.

    Adding `content_rotate` / `content_margin` as REQUIRED fields broke that
    tree with nothing red on this side -- the second time a widened contract did
    that; the first was `parse_paddle`'s return type. A field Stage 1 may not
    have measured is an absence, and absence has a value.
    """
    from linear8.types import PageRaster

    page = PageRaster(
        page_id="page_001",
        source_file=Path("d.pdf"),
        page_number=1,
        image_path=Path("page_01.png"),
        width_px=100,
        height_px=100,
        dpi=200.0,
        vector_segments=(),
        rendered=True,
        native_dpi_x=204.0,
        native_dpi_y=98.0,
        pixel_aspect_source=2.08,
        page_rotate=0,
        upright_applied=False,
    )
    assert page.content_rotate == 0
    assert page.content_margin == 0.0


def test_orientation_is_measured_but_not_applied_by_default(tmp_path):
    """MEASURE, DON'T ACT -- and this default is the whole finding.

    Over all 160 pages the recognition detector turned 37. The two
    highest-margin turns were rendered and looked at: both were upright
    landscape drawings that came out on their side. The median margin on the
    pages it left alone is 0.142. An ink-statistic design failed the same test
    before it at 42% wrong, so this gap has defeated two methods.

    A wrong rotation corrupts every measured span on the sheet -- the exact
    failure the detector exists to prevent -- so the angle is RECORDED on every
    page and acted on by nobody until something validates it.
    """
    import cv2
    import numpy as np

    from linear8 import raster

    source = _upside_down_page(tmp_path)
    before = cv2.imdecode(np.fromfile(str(source), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)

    page = raster(
        source, tmp_path / "out", orient=_reader_that_reads_upright_best()
    ).pages[0]

    assert page.content_rotate == 180, "it still MEASURES the turn"
    assert page.content_margin > 0.0, "and records how sure it was"
    assert page.upright_applied is False, "and does not act on it"

    after = cv2.imdecode(
        np.fromfile(str(page.image_path), dtype=np.uint8), cv2.IMREAD_GRAYSCALE
    )
    assert after.shape == before.shape
    assert int(np.abs(after.astype(int) - before.astype(int)).sum()) == 0, (
        "the saved page is byte-for-byte the rendered frame"
    )

