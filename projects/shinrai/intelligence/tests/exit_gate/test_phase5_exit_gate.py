"""P5-M10 — Phase 5 exit gate disposition honesty."""

from __future__ import annotations

import json

from scripts.ci_phase5_exit_gate import build_disposition, run_phase5_exit_gate
from scripts.ci_phase5_live_smoke import _looks_like_null_probe


def test_hermetic_exit_gate_passes_with_deferred_c1() -> None:
    report = run_phase5_exit_gate(require_live=False)
    assert report["ok"] is True
    by_id = {r["id"]: r for r in report["disposition"]}
    assert by_id["P5-C1"]["status"] == "deferred"
    assert by_id["P5-C2"]["status"] == "deferred"
    assert by_id["P5-C3"]["status"] == "deferred"
    assert by_id["P5-C4"]["status"] == "pass"
    assert by_id["P5-C5"]["status"] == "pass"
    assert by_id["P5-C6"]["status"] == "partial"
    assert by_id["P5-C7"]["status"] == "partial"
    assert report["desktop"]["ok"] is True


def test_require_live_fails_without_evidence() -> None:
    report = run_phase5_exit_gate(require_live=True)
    assert report["ok"] is False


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
    report = run_phase5_exit_gate(require_live=False)
    raw = json.dumps(report)
    assert "disposition" in raw
    assert "P5-C1" in raw
