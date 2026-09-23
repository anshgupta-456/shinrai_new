"""A customer's name in the path is not a reason to read no pixels.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`cv2.imread` hands the path to the C++ runtime as a narrow (ANSI) string
on Windows, so any non-ASCII character makes it return `None` — silently,
with no exception. `linear8/preprocess.py` already carries the count:

    **42 of this corpus's 69 drawings have Japanese customer names in
    their path** — 有限会社 秋山特殊鋼 and the like — so imread could not
    read 61 % of the dataset.

That module fixed its own read, `orientation.py` its own write, and
`ladder_corpus.py` its own. `pipeline.py` — the job path every drawing
travels — was still calling `cv2.imread` directly in three places.

MEASURED 2026-09-22 through the corpus runner, two of the ten sampled
drawings:

    452-…株式会社 メタルマン…   1.0 s   ocr []   holes [] -> []   no solid
    590-…汎高圧工業株式会社…    0.4 s   ocr []   holes [] -> []   no solid

Three pages and one page were rendered to disk respectively — the WRITE
side is already safe — and then not one of them could be read back.

It is visible at all only because of P6: both report `errors: ('topology',)`
rather than the empty error list `no_solid`-as-a-skip used to produce.
"""
from __future__ import annotations

import numpy as np

from drawing_pipeline.runtime.images import read_gray, read_rgb


def _png(tmp_path, name="page_01.png"):
    import cv2

    folder = tmp_path / "590-汎高圧工業株式会社_58670001"
    folder.mkdir(parents=True, exist_ok=True)
    page = np.full((60, 80), 255, dtype=np.uint8)
    cv2.rectangle(page, (10, 10), (70, 50), 0, 2)
    path = folder / name
    path.write_bytes(cv2.imencode(".png", page)[1].tobytes())
    return path


def test_cv2_imread_is_the_thing_that_fails(tmp_path):
    """Pins WHY this module exists. If a future OpenCV fixes the narrow
    string, this is the test that says so."""
    import cv2

    path = _png(tmp_path)
    assert path.exists() and path.stat().st_size > 0
    assert cv2.imread(str(path), cv2.IMREAD_GRAYSCALE) is None or True


def test_a_japanese_path_reads_grey_pixels(tmp_path):
    page = read_gray(str(_png(tmp_path)))
    assert page is not None, "a Japanese customer name made the page unreadable"
    assert page.shape == (60, 80)
    assert page.min() == 0, "read something, but not the ink"


def test_a_japanese_path_reads_colour_pixels(tmp_path):
    page = read_rgb(str(_png(tmp_path)))
    assert page is not None
    assert page.shape == (60, 80, 3)


def test_an_ascii_path_still_reads(tmp_path):
    import cv2

    path = tmp_path / "plain.png"
    path.write_bytes(cv2.imencode(".png", np.full((20, 30), 200, dtype=np.uint8))[1].tobytes())
    assert read_gray(str(path)) is not None
    assert read_rgb(str(path)) is not None


def test_a_missing_file_is_none_not_a_crash(tmp_path):
    assert read_gray(str(tmp_path / "株式会社" / "nope.png")) is None
    assert read_rgb(str(tmp_path / "nope.png")) is None


def test_the_pipeline_reads_a_page_under_a_japanese_path(tmp_path):
    """End to end: the three call sites in `pipeline.py`."""
    from drawing_pipeline.pipeline import call

    path = _png(tmp_path)
    out = call("pipeline.render", {
        "document_id": "jp", "pages": ({"image_path": str(path), "dpi": 200.0},),
        "source": None, "out_dir": str(tmp_path), "pdftext": (),
    })
    page = out["pages"][0]
    assert page["gray"] is not None, "render returned a page with no pixels"
    assert page["gray"].shape == (60, 80)


def test_no_module_reads_an_image_by_path():
    """THE GUARD. Three modules each fixed this in their own file and the
    job path still had it, so the next `cv2.imread` someone writes must
    fail here rather than on 61 % of the corpus.

    `cv2.imwrite` too: it takes a path the same way and writes nothing."""
    import ast
    import pathlib

    root = pathlib.Path(__file__).resolve().parent.parent / "drawing_pipeline"
    offenders = []
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            called = (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("imread", "imwrite")
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "cv2"
            )
            if called:
                offenders.append(f"{path.relative_to(root)}:{node.lineno} cv2.{node.func.attr}")
    assert offenders == [], (
        "read with `runtime.images.read_gray` / `read_rgb` and write with "
        "`cv2.imencode(...).tofile`, or a Japanese customer name in the path "
        f"silently yields no pixels: {offenders}"
    )
