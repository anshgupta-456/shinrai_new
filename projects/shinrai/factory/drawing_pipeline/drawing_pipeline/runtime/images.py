"""Reading a page off disk, with the customer's name still in the path.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`cv2.imread` takes a path and hands it to the C++ runtime as a narrow
(ANSI) string on Windows, so any non-ASCII character makes it return
`None` — silently, with no exception and no message. `linear8/preprocess.py`
already carries the count for this corpus:

    **42 of this corpus's 69 drawings have Japanese customer names in
    their path** — 有限会社 秋山特殊鋼 and the like — so imread could not
    read 61 % of the dataset.

Three modules had each fixed their own read or write in place
(`linear8/preprocess.py`, `linear8/orientation.py`, `ladder_corpus.py`),
and `pipeline.py` — the job path every drawing travels — had not. This is
that fix, in one place, so the next caller inherits it.

MEASURED 2026-09-22 through the corpus runner, on two of ten sampled
drawings:

    452-…株式会社 メタルマン…   1.0 s   ocr []   holes [] -> []   no solid
    590-…汎高圧工業株式会社…    0.4 s   ocr []   holes [] -> []   no solid

Three pages and one page respectively were RENDERED to disk — the write
side already encodes in memory — and then not one could be read back.

`np.fromfile` opens the file through Python's own wide-character handling
and `cv2.imdecode` does the decoding, which is the same work with no path
in it.
"""
from __future__ import annotations


def _buffer(path):
    """The file as bytes, or an empty buffer when it is not there.

    `imdecode` ASSERTS on an empty buffer rather than returning None, so a
    missing file would die inside OpenCV instead of returning `None` the
    way `cv2.imread` does for one."""
    import numpy as np

    try:
        return np.fromfile(str(path), dtype=np.uint8)
    except (OSError, ValueError):
        return np.empty(0, dtype=np.uint8)


def _decode(path, flag):
    import cv2

    buf = _buffer(path)
    return _DECODE[buf.size > 0](buf, flag, cv2)


_DECODE = {
    True: lambda buf, flag, cv2: cv2.imdecode(buf, flag),
    False: lambda _buf, _flag, _cv2: None,
}


def read_gray(path):
    """A single-channel page, or `None` — the same contract as `imread`."""
    import cv2

    return _decode(path, cv2.IMREAD_GRAYSCALE)


def read_rgb(path):
    """An RGB page, or `None`.

    RGB, not BGR: `cv2.imdecode` returns BGR exactly as `imread` does, and
    every consumer downstream of Stage 1 expects RGB. Converting here
    keeps the two reads of the same file from disagreeing about channel
    order — `test_pipeline.py` already records that as a live defect."""
    import cv2

    decoded = _decode(path, cv2.IMREAD_COLOR)
    return _RGB[decoded is not None](decoded, cv2)


_RGB = {
    True: lambda decoded, cv2: cv2.cvtColor(decoded, cv2.COLOR_BGR2RGB),
    False: lambda _decoded, _cv2: None,
}
