"""Factory job runner — one drawing in, the §11.7 tree on disk."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from drawing_pipeline.job import run_file


def _blank(h=80, w=100):
    return np.full((h, w), 255, dtype=np.uint8)


def test_run_file_writes_the_factory_job_tree(tmp_path):
    import cv2

    source = tmp_path / "plate.png"
    page = _blank()
    cv2.rectangle(page, (20, 20), (80, 60), 0, 2)
    cv2.imwrite(str(source), page)
    ocr = (
        {"id": "ocr_w", "text": "80 mm", "normalized_text": "80 mm", "bbox": (30.0, 62.0, 70.0, 76.0)},
        {"id": "ocr_h", "text": "50 mm", "normalized_text": "50 mm", "bbox": (82.0, 30.0, 98.0, 50.0)},
        {"id": "ocr_t", "text": "t=10", "normalized_text": "t=10", "bbox": (4.0, 68.0, 28.0, 78.0)},
    )
    dest = tmp_path / "job"
    out = run_file(
        source,
        dest,
        pages=({"gray": page, "binary": page, "ocr": ocr, "dpi": 200.0},),
        readers={"read_page": lambda *_a: (), "read_sheet": lambda *_a: {}},
        plugin="cpu",
    )
    assert (dest / "job.json").exists()
    assert (dest / "ir.json").exists()
    assert (dest / "cam_records.json").exists()
    assert (dest / "drawing.svg").exists()
    assert out["cam_records"] is not None
    assert out.get("ir")


def test_run_file_reads_sku_ocr_and_vision_urls(tmp_path, monkeypatch):
    captured = {}

    def fake_run(document_id, **job):
        captured.update(job)
        captured["document_id"] = document_id
        return captured

    monkeypatch.setattr("drawing_pipeline.pipeline.run", fake_run)
    monkeypatch.setenv("FACTORY_DIRECT_OCR_URL", "http://host.docker.internal:8829")
    monkeypatch.setenv("SHINRAI_UNLIMITED_OCR_URL", "http://host.docker.internal:9011")
    monkeypatch.delenv("FACTORY_UNLIMITED_OCR_URL", raising=False)
    monkeypatch.delenv("FACTORY_INTERPRET_URL", raising=False)
    monkeypatch.setenv("SHINRAI_FACTORY_VISION_URL", "http://host.docker.internal:8009/v1")
    monkeypatch.delenv("FACTORY_INTERPRET_PLUGIN", raising=False)
    source = tmp_path / "x.png"
    source.write_bytes(b"\x89PNG\r\n\x1a\n")
    run_file(source, tmp_path / "out")
    assert captured["paddle_url"] == "http://127.0.0.1:8829"
    assert captured["uocr_url"] == "http://127.0.0.1:9011"
    assert captured["interpret_url"] == "http://127.0.0.1:8009/v1"
    assert captured["plugin"] == "qwen"
