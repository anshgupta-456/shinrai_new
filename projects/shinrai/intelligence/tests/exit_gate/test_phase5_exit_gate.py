"""P5-M10 — Phase 5 exit gate disposition honesty."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from scripts.ci_phase5_exit_gate import build_disposition, run_phase5_exit_gate
from scripts.ci_phase5_live_smoke import _looks_like_null_probe


def test_hermetic_exit_gate_passes_with_deferred_c1() -> None:
    report = run_phase5_exit_gate(require_live=False, check_tree=False)
    assert report["ok"] is True
    by_id = {r["id"]: r for r in report["disposition"]}
    assert by_id["P5-C1"]["status"] == "deferred"
    assert by_id["P5-C2"]["status"] == "deferred"
    assert by_id["P5-C3"]["status"] == "deferred"
    assert by_id["P5-C4"]["status"] == "pass"
    assert by_id["P5-C5"]["status"] == "pass"
    assert by_id["P5-C6"]["status"] == "pass"
    assert by_id["P5-C7"]["status"] == "pass"
    assert report["desktop"]["ok"] is True


def test_require_live_fails_without_evidence() -> None:
    report = run_phase5_exit_gate(require_live=True, check_tree=False)
    assert report["ok"] is False


def test_require_live_passes_with_c1_c2_when_ocr_optional(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Proper-close H200: C1+C2 live, C3 deferred without SIL_PRODUCT_OCR_URL → gate PASS."""
    monkeypatch.delenv("SIL_PRODUCT_OCR_URL", raising=False)
    evidence = {
        "attempted": True,
        "spark_base_url_set": True,
        "product_ocr_url_set": False,
        "c1_genius_ok": True,
        "c2_embed_rerank_ok": True,
        "c3_product_ocr_ok": False,
        "looks_like_null_probe": False,
        "ok": True,
    }
    path = tmp_path / "p5-live.json"
    path.write_text(json.dumps(evidence), encoding="utf-8")
    monkeypatch.setenv("SIL_PHASE5_LIVE_EVIDENCE_PATH", str(path))
    report = run_phase5_exit_gate(require_live=True, check_tree=False)
    assert report["ok"] is True
    assert report["require_live_ids"] == ["P5-C1", "P5-C2"]
    by_id = {r["id"]: r for r in report["disposition"]}
    assert by_id["P5-C1"]["status"] == "pass"
    assert by_id["P5-C2"]["status"] == "pass"
    assert by_id["P5-C3"]["status"] == "deferred"


def test_require_live_requires_c3_when_ocr_url_set(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("SIL_PRODUCT_OCR_URL", "http://127.0.0.1:9010/v1/parse")
    evidence = {
        "attempted": True,
        "product_ocr_url_set": True,
        "c1_genius_ok": True,
        "c2_embed_rerank_ok": True,
        "c3_product_ocr_ok": False,
        "looks_like_null_probe": False,
    }
    path = tmp_path / "p5-live.json"
    path.write_text(json.dumps(evidence), encoding="utf-8")
    monkeypatch.setenv("SIL_PHASE5_LIVE_EVIDENCE_PATH", str(path))
    report = run_phase5_exit_gate(require_live=True, check_tree=False)
    assert report["ok"] is False
    assert "P5-C3" in report["require_live_ids"]


def test_require_live_passes_when_c3_green(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Enterprise C3 close: URL set + non-empty product OCR evidence → C3 pass."""
    monkeypatch.setenv("SIL_PRODUCT_OCR_URL", "http://127.0.0.1:19010/v1/parse")
    evidence = {
        "attempted": True,
        "spark_base_url_set": True,
        "product_ocr_url_set": True,
        "c1_genius_ok": True,
        "c2_embed_rerank_ok": True,
        "c3_product_ocr_ok": True,
        "looks_like_null_probe": False,
        "ok": True,
        "probes": {
            "product_ocr": {
                "ok": True,
                "text_len": 97,
                "not_spark_ocr": True,
                "transport": "multipart",
            }
        },
    }
    path = tmp_path / "p5-live-c3.json"
    path.write_text(json.dumps(evidence), encoding="utf-8")
    monkeypatch.setenv("SIL_PHASE5_LIVE_EVIDENCE_PATH", str(path))
    report = run_phase5_exit_gate(require_live=True, check_tree=False)
    assert report["ok"] is True
    assert "P5-C3" in report["require_live_ids"]
    by_id = {r["id"]: r for r in report["disposition"]}
    assert by_id["P5-C3"]["status"] == "pass"


def test_null_probe_does_not_pass_c1() -> None:
    disposition = build_disposition(
        phase4={
            "ok": True,
            "cases": [
                {"name": "ocr_product", "ok": True, "not_spark_ocr": True},
                {"name": "free_form_blocked", "ok": True},
            ],
        },
        desktop={"ok": True},
        live={
            "attempted": True,
            "c1_genius_ok": True,
            "c2_embed_rerank_ok": True,
            "c3_product_ocr_ok": False,
            "looks_like_null_probe": True,
        },
    )
    by_id = {r["id"]: r for r in disposition}
    assert by_id["P5-C1"]["status"] == "deferred"
    assert "null-probe" in by_id["P5-C1"]["note"].lower() or "OAD-P5-5" in by_id["P5-C1"]["note"]


def test_null_probe_detector() -> None:
    assert _looks_like_null_probe("ok", min_chars=20) is True
    assert _looks_like_null_probe("null-probe filler response here", min_chars=10) is True
    assert _looks_like_null_probe("sparknullrunneroksparknullrunnerok", min_chars=10) is True
    assert (
        _looks_like_null_probe(
            "The product genius model confirms code abc12345 is received.",
            min_chars=20,
        )
        is False
    )


def test_transport_error_is_not_labeled_null_probe() -> None:
    from scripts.ci_phase5_live_smoke import run_live_smoke

    # No Spark URL → no probes; with URL unset, attempted false.
    report = run_live_smoke()
    assert report["looks_like_null_probe"] is False
    assert report["c1_genius_ok"] is False



def test_exit_gate_json_shape() -> None:
    report = run_phase5_exit_gate(require_live=False, check_tree=False)
    raw = json.dumps(report)
    assert "disposition" in raw
    assert "P5-C1" in raw
