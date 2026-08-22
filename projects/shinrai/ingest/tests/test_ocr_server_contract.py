"""OCR server contract gate (INGEST-PLAN step 7, Mac side).

1. The pure formatting module maps PaddleOCR 2.x output to OCR_API_SPEC
   items verbatim (bbox from quad, polygon forwarded, confidence clamped).
2. The pure imageprep module holds the detector RESOLUTION CONTRACT: a floor
   to match det_limit_side_len's cap (measured 53%->83% verbatim number
   recall), never downscaling, never breaching the pixel ceiling.
3. THE integration: real LiteParse, pointed at a mock OCR_API_SPEC server,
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

import PIL.Image
import pytest

from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from tests.fixtures.build_fixtures import build_rect_pdf

# import the engine-free ocr-server modules by path (ocr-server is a separate
# image lane, deliberately outside the shinrai_ingest package). server.py
# itself is NOT importable here — it pulls paddle/numpy, which live only in
# that image; these two modules stay engine-free precisely so the contract is
# testable on the Mac.
_OCR_SERVER_DIR = Path(__file__).resolve().parents[1] / "ocr-server"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"ocr_{name}", _OCR_SERVER_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fmt = _load("formatting")
imageprep = _load("imageprep")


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
    assert fmt.normalize_language("auto") == "auto"
    assert fmt.normalize_language("xx") == "xx"


# ── auto language selection (pure) ──────────────────────────────────────────
def _items(*texts: str) -> list[dict]:
    return [{"text": t, "bbox": [0, 0, 1, 1], "confidence": 0.9} for t in texts]


# verbatim from the live JA engine on an English terminal screenshot
# (WhatsApp Image 2026-08-17, 2026-08-21): "macro avg" -> "MaCrO コVB".
_JA_ENGINE_ON_LATIN = _items(
    "ENSEIIBLE", "TEST", "「5", "members.", "held-out", "30％",
    "Precision", "Fecall", "F1-score", "Support", "ō.608", "1.932",
    "MaCrO", "コVB", "Weighted", "日Vg", "0：365",
)
_TRUE_JA_PAGE = _items("請求書", "株式会社スリスティバース", "合計金額", "2026年8月21日")


def test_latin_page_read_by_the_ja_engine_is_detected():
    assert fmt.prefers_latin_engine(_JA_ENGINE_ON_LATIN) is True


def test_a_mostly_latin_page_with_scattered_lookalikes_is_detected():
    """THE regression: a dealer price list scored 0.0506 against a 0.05 gate.

    Six thousandths kept the second pass from running, so the extract read
    "エD-!" and "12円間" where the page says "HD-1" and blank. Items below are
    verbatim from that page's JA-engine output (2026-08-22), so the ratio this
    asserts is the real one, not an invented balance.
    """
    page = _items(
        "Save",
        "SuperPack",
        "Tree",
        "Save",
        "GOLD",
        "Earth",
        "Dealer",
        "price",
        "list",
        "W.e.f.",
        "01-09-2025",
        "HD",
        "SUPER",
        "PACK",
        "DOOR",
        "FRAME",
        "MADE",
        "UP",
        "0F",
        "WPC",
        "PRODUCT",
        "CODE",
        "SIZE(MIM)",
        "RATE",
        "(RFT)",
        "SEALING",
        "DETAIL",
        "321日",
        "エD-!",
        "75×50",
        "100",
        "12円間",
        "50",
        "321日",
        "HD-2",
        "100X63",
        "176",
        "12円町",
        "100",
        "331町",
        "エロ-ク",
    )
    assert fmt.cjk_ratio(page) > 0.05, "fixture must exceed the old gate"
    assert fmt.prefers_latin_engine(page) is True


def test_a_real_japanese_page_keeps_the_ja_engine():
    assert fmt.prefers_latin_engine(_TRUE_JA_PAGE) is False


def test_empty_page_never_triggers_a_second_pass():
    assert fmt.prefers_latin_engine([]) is False
    assert fmt.prefers_latin_engine(_items("", "  ")) is False


def test_latin_result_is_kept_when_it_covers_the_page():
    latin = _items("ENSEMBLE", "TEST", "5", "members,", "held-out", "30%",
                   "precision", "recall", "f1-score", "support", "0.608", "0.932",
                   "macro", "avg", "weighted", "avg", "0.365")
    picked, used = fmt.pick_latin_result(_JA_ENGINE_ON_LATIN, latin)
    assert used is True
    assert picked is latin


def test_a_failed_latin_pass_never_replaces_the_primary_read():
    picked, used = fmt.pick_latin_result(_JA_ENGINE_ON_LATIN, [])
    assert used is False
    assert picked is _JA_ENGINE_ON_LATIN
    # detector found only a fragment → not a better read
    picked, used = fmt.pick_latin_result(_JA_ENGINE_ON_LATIN, _items("TEST"))
    assert used is False
    assert picked is _JA_ENGINE_ON_LATIN


# ── imageprep: the detector resolution contract (pure) ───────────────────────
def _img(w: int, h: int) -> PIL.Image.Image:
    return PIL.Image.new("RGB", (w, h), "white")


def test_under_resolved_page_is_upscaled_to_the_floor():
    # THE fix: 960x720 CAD drawings reached the detector at native size (a
    # ~12px "Ø120" callout) because det_limit_side_len only downscales.
    out, scale = imageprep.fit_for_detector(_img(960, 720), min_side=1440, max_side=2880)
    assert (out.width, out.height) == (1440, 1080)  # long side hits the floor
    assert out.width / out.height == pytest.approx(960 / 720)  # aspect preserved
    assert scale == pytest.approx((1.5, 1.5))


def test_page_at_or_above_the_floor_is_untouched():
    # the dense-JP 300dpi scans det_limit_side_len=2880 was tuned for must be
    # bit-identical to before the floor existed
    for w, h in ((1440, 1080), (2480, 3508), (4000, 3000)):
        src = _img(w, h)
        out, scale = imageprep.fit_for_detector(src, min_side=1440, max_side=2880)
        assert out is src and scale == (1.0, 1.0)


def test_floor_never_exceeds_the_downscale_cap():
    # upscaling past det_limit_side_len would only be undone by PaddleOCR
    out, _ = imageprep.fit_for_detector(_img(500, 500), min_side=4000, max_side=1000)
    assert max(out.width, out.height) == 1000


def test_zero_disables_the_floor():
    # 0 is the SHIPPED DEFAULT: the floor lifted OCR text recall 53%->83% but
    # bought the pipeline zero extra correct dimensions and 47 extra false ones
    # (A/B, 72 drawings). It stays available as a knob, off.
    src = _img(320, 240)
    out, scale = imageprep.fit_for_detector(src, min_side=0, max_side=2880)
    assert out is src and scale == (1.0, 1.0)


def test_upscale_is_skipped_rather_than_breaching_the_pixel_ceiling():
    # fail-soft: never trade an OCR gain for a decoder OOM
    src = _img(100, 100)
    out, scale = imageprep.fit_for_detector(src, min_side=1440, max_side=2880, max_pixels=1000)
    assert out is src and scale == (1.0, 1.0)
    ok, ok_scale = imageprep.fit_for_detector(
        src, min_side=1440, max_side=2880, max_pixels=10_000_000
    )
    assert (ok.width, ok.height) == (1440, 1440) and ok_scale == pytest.approx((14.4, 14.4))


def test_extreme_aspect_ratio_keeps_a_valid_image():
    # a 1px-tall strip is still under the floor, so it takes the upscale path;
    # no side may round to 0 (PIL raises on a 0-px dimension)
    out, _ = imageprep.fit_for_detector(_img(1000, 1), min_side=1440, max_side=2880)
    assert out.width == 1440 and out.height >= 1


# ── THE regression that shipped once: upscaled bboxes never mapped back ──────
def test_items_are_rescaled_back_to_caller_space():
    # Paddle reports in DETECTOR space; OCR_API_SPEC bboxes are in the space of
    # the image the CALLER sent. Upscaling 1.5x without inverting inflates every
    # bbox by 1.5x and the citation rectangle lands off the source — the bbox
    # TRUST spine, silently corrupted. Caught end-to-end (dims fp 86 -> 131).
    items = [{
        "text": "Ø120",
        "bbox": [150.0, 300.0, 450.0, 360.0],      # as measured at 1440x1080
        "confidence": 0.9,
        "polygon": [[150.0, 300.0], [450.0, 300.0], [450.0, 360.0], [150.0, 360.0]],
    }]
    out = imageprep.rescale_items(items, (1.5, 1.5))
    assert out[0]["bbox"] == [100.0, 200.0, 300.0, 240.0]      # back in 960x720
    assert out[0]["polygon"][0] == [100.0, 200.0]
    assert out[0]["polygon"][2] == [300.0, 240.0]
    assert out[0]["text"] == "Ø120" and out[0]["confidence"] == 0.9  # untouched


def test_rescale_inverts_x_and_y_independently():
    # bbox is [x1, y1, x2, y2] -- one factor across all four members skews y
    items = [{"text": "t", "bbox": [100.0, 100.0, 200.0, 200.0],
              "polygon": [[100.0, 100.0], [200.0, 200.0]]}]
    out = imageprep.rescale_items(items, (2.0, 4.0))
    assert out[0]["bbox"] == [50.0, 25.0, 100.0, 50.0]
    assert out[0]["polygon"] == [[50.0, 25.0], [100.0, 50.0]]


def test_rescale_is_a_noop_when_nothing_was_upscaled():
    items = [{"text": "x", "bbox": [1.0, 2.0, 3.0, 4.0], "polygon": [[1.0, 2.0]]}]
    assert imageprep.rescale_items(items, (1.0, 1.0))[0]["bbox"] == [1.0, 2.0, 3.0, 4.0]
    assert imageprep.rescale_items([], (1.5, 1.5)) == []


@pytest.mark.parametrize("size", [(960, 720), (1000, 333), (333, 1000), (3, 1000)])
def test_fit_then_rescale_round_trips_a_known_rectangle(size):
    # THE property: whatever scale is chosen, a box detected on the fitted image
    # maps back onto the source pixel it came from.
    #
    # The awkward sizes are the point. w and h are rounded INDEPENDENTLY, so the
    # achieved x-scale and y-scale diverge (3x1000 -> 4x1440: sx=1.333, sy=1.44).
    # A single scalar scale silently skews every y coordinate -- the bbox TRUST
    # spine, broken again, in the very code that exists to protect it.
    src = _img(*size)
    fitted, scale = imageprep.fit_for_detector(src, min_side=1440, max_side=2880)
    sx, sy = scale
    assert sx == pytest.approx(fitted.width / src.width)
    assert sy == pytest.approx(fitted.height / src.height)

    # a rectangle in SOURCE space, projected into fitted space the way the
    # detector would actually see it (x by sx, y by sy), must survive the trip
    truth = [0.1 * src.width, 0.1 * src.height, 0.6 * src.width, 0.4 * src.height]
    detected = [{
        "text": "t",
        "bbox": [truth[0] * sx, truth[1] * sy, truth[2] * sx, truth[3] * sy],
        "polygon": [[truth[0] * sx, truth[1] * sy], [truth[2] * sx, truth[3] * sy]],
    }]
    back = imageprep.rescale_items(detected, scale)[0]
    assert back["bbox"] == pytest.approx(truth)
    assert back["polygon"][0] == pytest.approx([truth[0], truth[1]])
    assert back["polygon"][1] == pytest.approx([truth[2], truth[3]])


def test_rescaled_bboxes_never_escape_the_caller_page():
    # the invariant the live probe checks: a box detected anywhere on the fitted
    # image must map back INSIDE the page the caller actually sent
    for size in [(960, 720), (1000, 333), (3, 1000), (800, 601)]:
        src = _img(*size)
        fitted, scale = imageprep.fit_for_detector(src, min_side=1440, max_side=2880)
        corner = [{"text": "t",
                   "bbox": [0.0, 0.0, float(fitted.width), float(fitted.height)],
                   "polygon": []}]
        b = imageprep.rescale_items(corner, scale)[0]["bbox"]
        assert b[2] <= src.width + 0.51, f"{size}: x escaped the page ({b[2]} > {src.width})"
        assert b[3] <= src.height + 0.51, f"{size}: y escaped the page ({b[3]} > {src.height})"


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
