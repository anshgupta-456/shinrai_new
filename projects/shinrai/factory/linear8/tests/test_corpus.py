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
