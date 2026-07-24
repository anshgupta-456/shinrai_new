"""analysis._overlaps: the chunk-overlap metric must measure the neighbor
context the retriever actually embeds (content length beyond the primary span),
not the char-span ADJACENCY that always read ~0 (the report's "0% overlap"
artifact — spans track the clean primary_content, but `content` carries the
prepended overlap tail)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analysis import _overlaps


def _chunk(length, char_start, char_end):
    return {"length": length, "char_start": char_start, "char_end": char_end, "doc": "d", "sha": ""}


def test_overlap_recovered_from_content_minus_span():
    # interior chunk: content 362 chars, primary span 300 → ~62 overlap
    chunks = [_chunk(300, 0, 300), _chunk(362, 300, 600)]
    ov = _overlaps(chunks)
    assert ov == [0.0, 62.0]


def test_no_overlap_when_content_equals_span():
    # overlap=0 chunker: content length == primary span → 0, as it should
    assert _overlaps([_chunk(300, 0, 300), _chunk(300, 300, 600)]) == [0.0, 0.0]


def test_ignores_missing_or_degenerate_spans():
    chunks = [
        _chunk(200, None, None),   # no span
        _chunk(0, 0, 300),         # no content length observed
        _chunk(250, 300, 300),     # zero-width span
        _chunk(362, 600, 900),     # valid → 62
    ]
    assert _overlaps(chunks) == [62.0]


def _run_all() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"  PASS  {t.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"  FAIL  {t.__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(_run_all())
