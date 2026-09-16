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
    assert page.index == 1
    assert page.path.name == "page_01.png"
    assert page.path.is_file()
    assert page.dpi == 200.0
    assert page.width_px > 0 and page.height_px > 0
    assert page.rendered is True
    assert len(result.sha256) == 64


def test_image_is_a_one_page_set_with_empty_vectors(tmp_path: Path):
    result = raster(FIXTURES / "blank.png", tmp_path)
    assert len(result.pages) == 1
    assert result.pages[0].vector_segments == ()
    assert result.pages[0].path.name == "page_01.png"
    assert result.pages[0].path.is_file()


def test_vector_extraction_always_returns_a_tuple(tmp_path: Path):
    result = raster(FIXTURES / "one_page.pdf", tmp_path)
    assert isinstance(result.pages[0].vector_segments, tuple)
