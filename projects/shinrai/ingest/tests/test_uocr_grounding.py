"""Linear-8 Stage 0 — Unlimited-OCR grounding tags + overlay.

Engine-free: loads unlimited-ocr/grounding.py by path so the ingest suite
never imports server.py (eager CUDA load). The live model is a separate
gate (ops/unlimited-ocr-grounding-prove.sh).
"""
from __future__ import annotations

import importlib.util
import io
import os
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

_UOCR = Path(__file__).resolve().parents[1] / "unlimited-ocr"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"uocr_{name}", _UOCR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


g = _load("grounding")
ov = _load("overlay")


def test_ref_det_pair_becomes_an_item():
    raw = "<|ref|>text<|/ref|><|det|>[10, 20, 110, 44]<|/det|>3.2t"
    items = g.parse_items(raw, page_sizes=((999, 999),))
    assert len(items) == 1
    assert items[0]["label"] == "text"
    assert items[0]["text"] == "3.2t"
    assert items[0]["page"] == 1
    assert items[0]["bbox"] == [10.0, 20.0, 110.0, 44.0]


def test_bare_det_label_then_content():
    raw = "<|det|>title [37, 64, 464, 132]<|/det|>INVOICE #2026-0623"
    items = g.parse_items(raw, page_sizes=((999, 999),))
    assert len(items) == 1
    assert items[0]["label"] == "title"
    assert items[0]["text"] == "INVOICE #2026-0623"
    assert items[0]["bbox"] == [37.0, 64.0, 464.0, 132.0]


def test_malformed_box_contributes_nothing():
    raw = "<|det|>text [not-a-box]<|/det|>hello"
    assert g.parse_items(raw, page_sizes=((999, 999),)) == ()


def test_empty_markdown_is_an_empty_set():
    assert g.parse_items("", page_sizes=((100, 100),)) == ()


def test_page_index_follows_page_markers():
    raw = (
        "<PAGE>\n<|det|>text [1, 1, 2, 2]<|/det|>one\n"
        "<PAGE>\n<|det|>text [3, 3, 4, 4]<|/det|>two\n"
    )
    items = g.parse_items(raw, page_sizes=((999, 999), (999, 999)))
    assert [i["page"] for i in items] == [1, 2]
    assert [i["text"] for i in items] == ["one", "two"]


def test_norm_999_scales_to_the_page_the_caller_sent():
    """Upstream modeling_unlimitedocr.py: x / 999 * image_width.

    The page is the original raster (Stage 1 PNG), not the 1024 resize.
    """
    raw = "<|det|>text [0, 0, 999, 999]<|/det|>full"
    items = g.parse_items(raw, page_sizes=((2000, 1000),))
    assert items[0]["bbox"] == [0.0, 0.0, 2000.0, 1000.0]


def test_quad_polygon_becomes_axis_aligned_bbox():
    raw = "<|ref|>text<|/ref|><|det|>[[10, 20], [110, 18], [112, 44], [8, 46]]<|/det|>穴"
    items = g.parse_items(raw, page_sizes=((999, 999),))
    assert items[0]["bbox"] == [8.0, 18.0, 112.0, 46.0]
    assert items[0]["text"] == "穴"


def test_clean_markdown_still_strips_tags():
    raw = "<|det|>text [1, 2, 3, 4]<|/det|>3.2t kept"
    cleaned = g.clean_markdown(raw)
    assert "<|det|>" not in cleaned
    assert "3.2t kept" in cleaned


def test_default_response_has_no_items_key():
    raw = "<|det|>text [1, 2, 3, 4]<|/det|>hello"
    body = g.parse_response(raw, page_sizes=((999, 999),), grounding=False)
    assert "items" not in body
    assert "hello" in body["markdown"]
    assert "<|det|>" not in body["markdown"]


def test_grounding_response_keeps_items_and_clean_markdown():
    raw = "<|det|>text [10, 20, 110, 44]<|/det|>3.2t"
    body = g.parse_response(raw, page_sizes=((999, 999),), grounding=True)
    assert "<|det|>" not in body["markdown"]
    assert "3.2t" in body["markdown"]
    assert len(body["items"]) == 1
    assert body["items"][0]["coord_space"] == "norm_999"


def test_overlay_lands_on_known_ink():
    width, height = 400, 200
    ink = (80.0, 40.0, 180.0, 100.0)
    img = Image.new("RGB", (width, height), (255, 255, 255))
    ImageDraw.Draw(img).rectangle(ink, fill=(0, 0, 255))
    box_999 = g.page_px_to_norm_999(ink, width, height)
    page_box = g.norm_999_to_page_px(box_999, width, height)
    assert page_box == pytest.approx(ink, abs=0.05)
    ov.assert_overlay_lands(img, page_box, target_rgb=(0, 0, 255))


def test_y_flip_does_not_land():
    width, height = 400, 200
    ink = (80.0, 40.0, 180.0, 100.0)
    img = Image.new("RGB", (width, height), (255, 255, 255))
    ImageDraw.Draw(img).rectangle(ink, fill=(0, 0, 255))
    x0, y0, x1, y1 = ink
    flipped = (x0, height - y1, x1, height - y0)
    with pytest.raises(AssertionError):
        ov.assert_overlay_lands(img, flipped, target_rgb=(0, 0, 255))


def _png_bytes(size=(999, 999)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _client(monkeypatch):
    os.environ["UOCR_EAGER_LOAD"] = "0"
    sys.path.insert(0, str(_UOCR))
    import server as uocr_server

    monkeypatch.setattr(uocr_server, "_load", lambda: None)
    monkeypatch.setattr(
        uocr_server,
        "_infer",
        lambda files, prompt: "<|det|>text [10, 20, 110, 44]<|/det|>3.2t",
    )
    from fastapi.testclient import TestClient

    return TestClient(uocr_server.app)


def test_default_parse_omits_items(monkeypatch):
    client = _client(monkeypatch)
    response = client.post(
        "/v1/parse",
        files={"file": ("page.png", _png_bytes(), "image/png")},
    )
    assert response.status_code == 200
    body = response.json()
    assert "items" not in body
    assert "3.2t" in body["markdown"]
    assert "<|det|>" not in body["markdown"]


def test_grounding_query_returns_items(monkeypatch):
    client = _client(monkeypatch)
    response = client.post(
        "/v1/parse?grounding=true",
        files={"file": ("page.png", _png_bytes(), "image/png")},
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["items"]) == 1
    assert body["items"][0]["text"] == "3.2t"
    assert body["items"][0]["coord_space"] == "norm_999"
    assert body["items"][0]["bbox"] == [10.0, 20.0, 110.0, 44.0]


def test_health_advertises_grounding(monkeypatch):
    client = _client(monkeypatch)
    body = client.get("/health").json()
    assert body["status"] == "healthy"
    assert body["grounding"] is True
