from pathlib import Path
from shutil import copyfile

from linear8.corpus import format_report, iter_corpus, raster_corpus

FIXTURES = Path(__file__).parent / "fixtures"


def test_iter_corpus_skips_unknown_folders(tmp_path: Path):
    easy = tmp_path / "簡単-pack" / "簡単"
    other = tmp_path / "stl"
    easy.mkdir(parents=True)
    other.mkdir()
    copyfile(FIXTURES / "one_page.pdf", easy / "part.pdf")
    copyfile(FIXTURES / "one_page.pdf", other / "ignore.pdf")
    rows = iter_corpus(tmp_path)
    assert len(rows) == 1
    assert rows[0][0] == "easy"
    assert rows[0][2].name == "part.pdf"


def test_raster_corpus_prints_counts_and_duplicates(tmp_path: Path):
    easy = tmp_path / "簡単-pack" / "簡単"
    standard = tmp_path / "普通-pack" / "普通"
    easy.mkdir(parents=True)
    standard.mkdir(parents=True)
    copyfile(FIXTURES / "one_page.pdf", easy / "alpha.pdf")
    copyfile(FIXTURES / "one_page.pdf", standard / "alpha copy.pdf")
    copyfile(FIXTURES / "one_page.pdf", standard / "beta.pdf")
    # same bytes as alpha — distinct_sha counts unique contents
    copyfile(FIXTURES / "one_page.pdf", easy / "alpha-dup.pdf")

    report = raster_corpus(tmp_path, tmp_path / "out")
    text = format_report(report)
    assert report.files == 4
    assert report.distinct_sha == 1
    assert report.pages == 4
    assert report.empty_page_sets == 0
    assert "files=4" in text
    assert "distinct_sha=1" in text
    assert "alpha.pdf" in text
    assert "STAGE 1 RASTER" in text


def test_manifest_copies_upright_applied(tmp_path: Path):
    """Spec §4.1 identity record includes upright_applied. Render sets it; the
    written 69-file manifest must copy it, or D4 is a live field nobody can read.
    """
    from linear8.corpus import _report_json

    easy = tmp_path / "簡単-pack" / "簡単"
    easy.mkdir(parents=True)
    copyfile(FIXTURES / "one_page.pdf", easy / "part.pdf")
    report = raster_corpus(tmp_path, tmp_path / "out")
    drawing = _report_json(report)["drawings"][0]
    assert drawing["upright_applied"] == [False]
    assert len(drawing["upright_applied"]) == drawing["pages"]
    assert drawing["page_numbers"] == [1]
    assert drawing["image_paths"][0].endswith("page_01.png")


def test_dpi_label_calls_a_scanner_a_scanner_not_a_fax():
    """200x200 sits inside the fax-fine band and is not a fax.

    The bug this pins: checking the fax band before the square check labelled
    every 200x200 scanner page 'ITU-T G3 fax, FINE vertical'.
    """
    from linear8.corpus import _dpi_label

    assert _dpi_label(204, 98) == "ITU-T G3 fax, STANDARD vertical"
    assert _dpi_label(204, 196) == "ITU-T G3 fax, FINE vertical"
    assert _dpi_label(200, 200) == "square-pixel scanner"
    assert _dpi_label(300, 300) == "square-pixel scanner"
