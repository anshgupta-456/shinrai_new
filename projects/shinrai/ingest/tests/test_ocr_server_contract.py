"""OCR server contract gate (INGEST-PLAN step 7, Mac side).

1. The pure formatting module maps PaddleOCR 2.x output to OCR_API_SPEC
   items verbatim (bbox from quad, polygon forwarded, confidence clamped).
2. THE integration: real LiteParse, pointed at a mock OCR_API_SPEC server,
   OCRs a no-text PDF — OCR text merges into the parse, the adapter marks
   ocr_used, and the OCR bbox comes back as canonical points.

The real-Paddle run (≤15s/page on the JP-scan fixtures) is the WS gate.
"""
from __future__ import annotations

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from tests.fixtures.build_fixtures import build_rect_pdf

# import the engine-free formatting module by path (ocr-server is a separate
# image lane, deliberately outside the shinrai_ingest package)
_FMT_PATH = Path(__file__).resolve().parents[1] / "ocr-server" / "formatting.py"
_spec = importlib.util.spec_from_file_location("ocr_formatting", _FMT_PATH)
fmt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fmt)


# ── formatting (pure) ────────────────────────────────────────────────────────
def test_paddle2_page_maps_to_spec_items():
    page = [
        [[[10.0, 20.0], [110.0, 20.0], [110.0, 44.0], [10.0, 44.0]], ("請求書", 0.97)],
        [[[10.0, 60.0], [80.0, 58.0], [81.0, 80.0], [11.0, 82.0]], ("合計", 1.2)],  # clamp
    ]
    items = fmt.format_paddle2_page(page)
    assert len(items) == 2
    first = items[0]
    assert first["text"] == "請求書"
    assert first["bbox"] == [10.0, 20.0, 110.0, 44.0]
    assert first["confidence"] == 0.97
    assert first["polygon"] == [[10.0, 20.0], [110.0, 20.0], [110.0, 44.0], [10.0, 44.0]]
    # rotated quad → axis-aligned min/max; confidence clamped to 1.0
    second = items[1]
    assert second["bbox"] == [10.0, 58.0, 81.0, 82.0]
    assert second["confidence"] == 1.0


def test_paddle2_empty_and_malformed_results():
    assert fmt.format_paddle2_page(None) == []
    assert fmt.format_paddle2_page([]) == []
    items = fmt.format_paddle2_page(
        [
            "garbage",
            [[[0, 0], [1, 0], [1, 1]], ("tri", 0.9)],  # 3-pt poly → skip
            [[[0, 0], [0, 0], [0, 0], [0, 0]], ("zero", 0.9)],  # degenerate → skip
            [[[0.0, 0.0], [5.0, 0.0], [5.0, 5.0], [0.0, 5.0]], ("ok", 0.5)],
        ]
    )
    assert [i["text"] for i in items] == ["ok"]


def test_language_normalization():
    assert fmt.normalize_language("ja") == "japan"
    assert fmt.normalize_language("JA") == "japan"
    assert fmt.normalize_language("en") == "en"
    assert fmt.normalize_language("xx") == "xx"


# ── the LiteParse↔OCR-seam integration (mock server, REAL engine client) ─────
CANNED_TEXT = "スキャン文書のテキストです。これは光学文字認識の結果。"


class _MockOcrHandler(BaseHTTPRequestHandler):
    calls: list[str] = []

    def do_POST(self):
        type(self).calls.append(self.path)
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        body = json.dumps(
            {
                "results": [
                    {
                        "text": CANNED_TEXT,
                        "bbox": [21.0, 21.0, 396.0, 62.0],  # pixels @150dpi
                        "confidence": 0.93,
                        "polygon": [[21.0, 21.0], [396.0, 21.0], [396.0, 62.0], [21.0, 62.0]],
                    }
                ]
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture()
def mock_ocr_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockOcrHandler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    _MockOcrHandler.calls = []
    yield f"http://127.0.0.1:{server.server_port}/ocr"
    server.shutdown()


def test_liteparse_merges_ocr_text_through_the_seam(mock_ocr_url):
    parser = LiteParseTextParser(ocr_server_url=mock_ocr_url, dpi=150.0)
    doc = parser.parse(build_rect_pdf(), "scan.pdf")

    assert _MockOcrHandler.calls, "LiteParse never called the OCR server"
    assert CANNED_TEXT.split("。")[0] in doc.text
    assert doc.ocr_used is True
    assert doc.source_kind == "ocr"
    # the OCR pixel bbox came back as sane points (21px@150dpi ≈ 10pt)
    ocr_regions = [r for r in doc.layout_regions if "スキャン" in (r.content or "")]
    assert ocr_regions, "OCR text item missing from regions"
    x0, y0, x1, y1 = ocr_regions[0].bbox
    assert 0 <= x0 < x1 <= 200 and 0 <= y0 < y1 <= 100  # within the 200x100pt page
