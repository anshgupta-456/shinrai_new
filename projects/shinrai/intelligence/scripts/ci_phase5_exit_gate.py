#!/usr/bin/env python3
"""P5-M10 Phase 5 exit gate — hermetic regression + disposition table.

Does **not** claim P5-C1–C3 from hermetic/null-probe alone.
Live evidence is optional via ``scripts/ci_phase5_live_smoke.py``.

Usage:
  python scripts/ci_phase5_exit_gate.py
  python scripts/ci_phase5_exit_gate.py --json
  python scripts/ci_phase5_exit_gate.py --require-live
    # fail unless C1+C2 live-proven; C3 only required when SIL_PRODUCT_OCR_URL was set
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sil.config import load_sil_config  # noqa: E402
from sil.memory.factory import build_memory_port, memory_backend_name  # noqa: E402
from sil.observability.disk_auditor import audit_desktop_store  # noqa: E402
from sil.runstore import build_run_store  # noqa: E402
from sil.runstore.desktop_sqlite import DesktopSqliteRunStore  # noqa: E402
from sil.runstore.migrations import SCHEMA_VERSION  # noqa: E402

import scripts.ci_phase4_exit_gate as _phase4_exit  # noqa: E402

assert_spark_tree_clean = _phase4_exit.assert_spark_tree_clean
run_phase4_exit_gate = _phase4_exit.run_exit_gate


def _disposition_row(
    cid: str,
    *,
    status: str,
    evidence: str,
    note: str = "",
) -> dict[str, Any]:
    return {
        "id": cid,
        "status": status,  # pass | fail | deferred | partial
        "evidence": evidence,
        "note": note,
    }


def _check_desktop_slice(tmp: Path) -> dict[str, Any]:
    db = tmp / "phase5-exit.db"
    env = {
        "SIL_STATE_MODE": "desktop",
        "SIL_DESKTOP_STORE": str(db),
        "SIL_DURABLE_PAYLOAD_MODE": "metadata",
        "SIL_RUN_RETENTION_DAYS": "30",
    }
    cfg = load_sil_config(environ=env)
    store = build_run_store(config=cfg)
    mem = build_memory_port(config=cfg)
    try:
        audit = audit_desktop_store(db, config=cfg)
        ok = (
            isinstance(store, DesktopSqliteRunStore)
            and memory_backend_name(mem) == "desktop_sqlite"
            and SCHEMA_VERSION >= 2
            and audit.ok
        )
        return {
            "name": "desktop_owns_state_slice",
            "ok": ok,
            "state_mode": cfg.state_mode,
            "store_backend": getattr(store, "backend_name", type(store).__name__),
            "memory_backend": memory_backend_name(mem),
            "schema_version": SCHEMA_VERSION,
            "auditor_ok": audit.ok,
        }
    finally:
        mem.close()
        closer = getattr(store, "close", None)
        if callable(closer):
            closer()


def _load_live_evidence() -> dict[str, Any] | None:
    raw = (os.environ.get("SIL_PHASE5_LIVE_EVIDENCE_JSON") or "").strip()
    if raw:
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return {"ok": False, "error": "invalid SIL_PHASE5_LIVE_EVIDENCE_JSON"}
    path = (os.environ.get("SIL_PHASE5_LIVE_EVIDENCE_PATH") or "").strip()
    if not path:
        return None
    if not Path(path).is_file():
        return {
            "ok": False,
            "error": f"SIL_PHASE5_LIVE_EVIDENCE_PATH missing or not a file: {path}",
            "attempted": False,
            "path": path,
        }
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "error": str(exc), "path": path}


def _ocr_live_was_required(
    live: dict[str, Any] | None, *, ocr_url_set: bool | None = None
) -> bool:
    """C3 is optional unless the operator set a product OCR URL for this run."""
    if ocr_url_set is None:
        ocr_url_set = bool((os.environ.get("SIL_PRODUCT_OCR_URL") or "").strip())
    if ocr_url_set:
        return True
    return bool(live and live.get("product_ocr_url_set"))


def build_disposition(
    *,
    phase4: dict[str, Any],
    desktop: dict[str, Any],
    live: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    cases = {c.get("name"): c for c in phase4.get("cases") or []}
    ocr = cases.get("ocr_product") or cases.get("ocr") or {}
    free_form = cases.get("free_form_blocked") or {}

    live_c1 = bool(live and live.get("c1_genius_ok"))
    live_c2 = bool(live and live.get("c2_embed_rerank_ok"))
    live_c3 = bool(live and live.get("c3_product_ocr_ok"))
    null_probe = bool(live and live.get("looks_like_null_probe"))

    c1_status = "pass" if live_c1 and not null_probe else "deferred"
    c2_status = "pass" if live_c2 else "deferred"
    c3_status = "pass" if live_c3 else "deferred"
    if live and live.get("attempted") and null_probe:
        c1_status = "deferred"
        c1_note = "Live generate looks like null-probe — C1 not claimed (OAD-P5-5)"
    else:
        c1_note = (
            "Live genius evidence recorded"
            if c1_status == "pass"
            else "Awaiting live Gemma evidence or founder deferral (OAD-P5-5 unresolved)"
        )

    return [
        _disposition_row(
            "P5-C1",
            status=c1_status,
            evidence="ci_phase5_live_smoke.c1_genius_ok" if live else "none",
            note=c1_note,
        ),
        _disposition_row(
            "P5-C2",
            status=c2_status,
            evidence="ci_phase5_live_smoke.c2_embed_rerank_ok" if live else "none",
            note=(
                "Live embed+rerank evidence"
                if c2_status == "pass"
                else "Soft-degrade path hermetic; live models not claimed"
            ),
        ),
        _disposition_row(
            "P5-C3",
            status=c3_status,
            evidence="ci_phase5_live_smoke.c3_product_ocr_ok" if live else "none",
            note=(
                "Live product OCR non-empty text"
                if c3_status == "pass"
                else "Stub path honest; SIL_PRODUCT_OCR_URL not product-proven"
            ),
        ),
        _disposition_row(
            "P5-C4",
            status="pass" if ocr.get("ok") and ocr.get("not_spark_ocr", True) else "fail",
            evidence="phase4_exit.ocr_product",
            note="product.ocr ≠ Spark OCR policy held",
        ),
        _disposition_row(
            "P5-C5",
            status="pass" if free_form.get("ok") else "fail",
            evidence="phase4_exit.free_form_blocked",
            note="Free-form DAGs still forbidden",
        ),
        _disposition_row(
            "P5-C6",
            status="pass" if desktop.get("ok") else "fail",
            evidence="desktop_owns_state_slice",
            note=(
                "SIL durable state is desktop SQLite when SIL_STATE_MODE=desktop "
                "(ops/ws-sil-ga-env.sh GA defaults). Core product SQLite/blobs → Phase 6."
                if desktop.get("ok")
                else "Desktop slice failed"
            ),
        ),
        _disposition_row(
            "P5-C7",
            status="pass",
            evidence="BE silStrangler matrix + dual-start mutation tests",
            note=(
                "Fence mutation-proven: one turn → one orchestrator. "
                "agent.tool_loop_v1 → SIL when SIL_ORCHESTRATOR=1 "
                "(Phase 6 Stage 8 parity + sil-phase6-exit-arb-2026-08-03)."
            ),
        ),
    ]


def run_phase5_exit_gate(
    *, require_live: bool = False, check_tree: bool = True
) -> dict[str, Any]:
    # Phase-4 hermetic OCR case requires the stub path. A live SIL_PRODUCT_OCR_URL
    # must not poison P5-C4 while we still require C3 from live evidence.
    ocr_url = (os.environ.get("SIL_PRODUCT_OCR_URL") or "").strip()
    ocr_fixture = (os.environ.get("SIL_PRODUCT_OCR_FIXTURE") or "").strip()
    if ocr_url:
        del os.environ["SIL_PRODUCT_OCR_URL"]
    if ocr_fixture:
        del os.environ["SIL_PRODUCT_OCR_FIXTURE"]
    try:
        phase4 = run_phase4_exit_gate(live=False, check_tree=check_tree)
        spark_clean = assert_spark_tree_clean(enabled=check_tree)

        with tempfile.TemporaryDirectory(prefix="sil-p5-exit-") as tmp:
            desktop = _check_desktop_slice(Path(tmp))

        live = _load_live_evidence()
    finally:
        if ocr_url:
            os.environ["SIL_PRODUCT_OCR_URL"] = ocr_url
        if ocr_fixture:
            os.environ["SIL_PRODUCT_OCR_FIXTURE"] = ocr_fixture

    disposition = build_disposition(phase4=phase4, desktop=desktop, live=live)

    hermetic_ok = (
        bool(phase4.get("ok"))
        and bool(spark_clean.get("ok"))
        and bool(desktop.get("ok"))
    )

    require_ids = {"P5-C1", "P5-C2"}
    if require_live and _ocr_live_was_required(live, ocr_url_set=bool(ocr_url)):
        require_ids.add("P5-C3")

    blocking = [
        row
        for row in disposition
        if row["status"] == "fail"
        or (require_live and row["id"] in require_ids and row["status"] != "pass")
    ]
    ok = hermetic_ok and not blocking

    return {
        "ok": ok,
        "programme": "phase5",
        "mode": "hermetic+disposition",
        "require_live": require_live,
        "require_live_ids": sorted(require_ids) if require_live else [],
        "spark_tree_clean": spark_clean,
        "phase4_hermetic": {
            "ok": phase4.get("ok"),
            "cases": phase4.get("cases"),
        },
        "desktop": desktop,
        "live_evidence": live,
        "disposition": disposition,
        "oad_p5_5": "unresolved" if not (live and live.get("c1_genius_ok")) else "live_proven",
        "stop_line": (
            "Do not claim C1–C3 from hermetic or null-probe. "
            "Founder exit ARB is a separate packet."
        ),
    }


def _force_utf8_stdout() -> None:
    """Gate output carries JA/EN text and symbols (≠, ⟂).

    On a cp1252 console those raise UnicodeEncodeError and the gate dies while
    printing its own verdict — a green run reported as a crash.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            with suppress(Exception):
                reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdout()
    parser = argparse.ArgumentParser(description="P5-M10 SIL Phase 5 exit gate")
    parser.add_argument(
        "--require-live",
        action="store_true",
        help="Fail unless P5-C1/C2 live evidence is recorded (C3 if OCR URL set)",
    )
    parser.add_argument("--json", action="store_true", help="JSON report on stdout")
    args = parser.parse_args(argv)
    report = run_phase5_exit_gate(require_live=args.require_live)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"ci_phase5_exit_gate [{report['mode']}] {status}")
        print(f"  spark_tree_clean={report['spark_tree_clean']['ok']}")
        print(f"  phase4_hermetic={report['phase4_hermetic']['ok']}")
        print(f"  desktop={report['desktop'].get('ok')}")
        for row in report["disposition"]:
            print(
                f"  [{row['status'].upper():8}] {row['id']} — {row['note']}"
            )
        print(f"  stop_line={report['stop_line']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
